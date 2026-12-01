"""Módulo gerador de apostas inteligentes com filtros baseados na curva normal histórica."""

from __future__ import annotations

import itertools
import math
import random
import re
from dataclasses import dataclass
from typing import Any

import pandas as pd

from dados import LOTERIAS_CONFIG, calcular_custo_total, carregar_dados, obter_preco_aposta, validar_loteria
from estatistica import (
    calcular_atraso,
    calcular_frequencia,
    calcular_limites_curva_normal,
    contar_primos,
    maior_sequencia_consecutiva,
)

ESTRATEGIAS_DISPONIVEIS = {
    "equilibrado": "Curva Normal Equilibrada (frequência + atraso + filtros estatísticos)",
    "ponderado_frequencia": "Ponderado por Frequência (favorece quentes + filtros da curva normal)",
    "ponderado_atraso": "Ponderado por Atraso (favorece atrasados + filtros da curva normal)",
    "aleatorio": "Aleatório Filtrado (distribuição uniforme + filtros da curva normal)",
}


@dataclass(frozen=True)
class FiltrosCurvaNormal:
    """Limites estatísticos derivados da curva normal (μ ± z·σ) dos resultados históricos."""

    pares_min: int
    pares_max: int
    soma_min: int
    soma_max: int
    primos_min: int
    primos_max: int
    max_sequencia_consecutiva: int


def obter_filtros_historicos(
    df: pd.DataFrame,
    loteria: str,
    quantidade_dezenas: int | None = None,
    fator_desvio: float = 1.0,
) -> FiltrosCurvaNormal:
    """Constrói os filtros da curva normal a partir dos resultados históricos reais."""
    limites = calcular_limites_curva_normal(
        df=df,
        loteria=loteria,
        quantidade_dezenas=quantidade_dezenas,
        fator_desvio=fator_desvio,
    )
    return FiltrosCurvaNormal(
        pares_min=limites["pares_min"],
        pares_max=limites["pares_max"],
        soma_min=limites["soma_min"],
        soma_max=limites["soma_max"],
        primos_min=limites["primos_min"],
        primos_max=limites["primos_max"],
        max_sequencia_consecutiva=limites["max_sequencia_consecutiva"],
    )


def extrair_combinacoes_sorteadas(df: pd.DataFrame) -> set[tuple[int, ...]]:
    """Extrai o conjunto de combinações exatas já sorteadas no histórico."""
    if df is None or df.empty:
        return set()
    return {tuple(sorted(int(d) for d in dezenas)) for dezenas in df["dezenas"]}


def validar_jogo_filtros(
    jogo: list[int],
    filtros: FiltrosCurvaNormal | None = None,
    combinacoes_sorteadas: set[tuple[int, ...]] | None = None,
) -> tuple[bool, list[str]]:
    """Valida se um jogo respeita todos os filtros estatísticos e a trava histórica.

    Returns:
        Tupla (eh_valido, motivos_rejeicao).
    """
    motivos: list[str] = []
    jogo_ord = sorted(int(d) for d in jogo)

    if combinacoes_sorteadas is not None and tuple(jogo_ord) in combinacoes_sorteadas:
        motivos.append("Combinação exata já sorteada no histórico.")

    if filtros is not None:
        qtd_pares = sum(1 for n in jogo_ord if n % 2 == 0)
        if not (filtros.pares_min <= qtd_pares <= filtros.pares_max):
            motivos.append(
                f"Pares fora da faixa ideal ({qtd_pares} fora de [{filtros.pares_min}, {filtros.pares_max}])."
            )

        soma = sum(jogo_ord)
        if not (filtros.soma_min <= soma <= filtros.soma_max):
            motivos.append(
                f"Soma fora da faixa ideal ({soma} fora de [{filtros.soma_min}, {filtros.soma_max}])."
            )

        qtd_primos = contar_primos(jogo_ord)
        if not (filtros.primos_min <= qtd_primos <= filtros.primos_max):
            motivos.append(
                f"Primos fora da faixa ideal ({qtd_primos} fora de [{filtros.primos_min}, {filtros.primos_max}])."
            )

        maior_seq = maior_sequencia_consecutiva(jogo_ord)
        if maior_seq > filtros.max_sequencia_consecutiva:
            motivos.append(
                f"Sequência consecutiva longa ({maior_seq} > máximo {filtros.max_sequencia_consecutiva})."
            )

    return len(motivos) == 0, motivos


def _amostragem_ponderada_sem_reposicao(
    numeros: list[int],
    pesos: list[float],
    k: int,
    rng: random.Random,
) -> list[int]:
    """Realiza amostragem ponderada sem reposição pelo algoritmo de Efraimidis-Spirakis."""
    chaves = []
    for num, peso in zip(numeros, pesos):
        w = max(float(peso), 1e-6)
        u = max(rng.random(), 1e-12)
        chaves.append((u ** (1.0 / w), num))
    chaves.sort(reverse=True)
    return sorted(num for _, num in chaves[:k])


def _validar_quantidade_dezenas(loteria: str, quantidade_dezenas: int | None) -> int:
    cfg = LOTERIAS_CONFIG[loteria]
    qtd = quantidade_dezenas if quantidade_dezenas is not None else cfg["dezenas_padrao"]
    if not (cfg["dezenas_min"] <= qtd <= cfg["dezenas_max"]):
        raise ValueError(
            f"Para {cfg['nome']}, a quantidade de dezenas deve estar entre "
            f"{cfg['dezenas_min']} e {cfg['dezenas_max']}."
        )
    return qtd


def _calcular_pesos_estrategia(
    loteria: str,
    estrategia: str,
    df: pd.DataFrame,
) -> list[float] | None:
    """Calcula o vetor de pesos por dezena conforme a estratégia escolhida."""
    if estrategia == "aleatorio" or df.empty:
        return None

    if estrategia == "ponderado_frequencia":
        freq_df = calcular_frequencia(df, loteria).sort_values("dezena")
        return (freq_df["frequencia"] + 1.0).tolist()

    if estrategia == "ponderado_atraso":
        atraso_df = calcular_atraso(df, loteria).sort_values("dezena")
        return (atraso_df["atraso"] + 1.0).tolist()

    # Estratégia "equilibrado": combina frequência histórica (70%) e atraso (30%)
    freq_df = calcular_frequencia(df, loteria).sort_values("dezena")
    atraso_df = calcular_atraso(df, loteria).sort_values("dezena")

    freq_norm = (freq_df["frequencia"] + 1.0) / (freq_df["frequencia"].max() + 1.0)
    atraso_norm = (atraso_df["atraso"] + 1.0) / (atraso_df["atraso"].max() + 1.0)
    return (0.7 * freq_norm + 0.3 * atraso_norm).tolist()


def _preparar_universo_e_fixas(
    loteria: str,
    k: int,
    dezenas_fixas: list[int] | None,
    dezenas_excluidas: list[int] | None,
) -> tuple[list[int], list[int]]:
    """Valida dezenas fixas e excluídas e retorna (fixas_ordenadas, universo_restante)."""
    cfg = LOTERIAS_CONFIG[loteria]
    min_n, max_n = cfg["min_numero"], cfg["max_numero"]

    fixas = sorted({int(d) for d in (dezenas_fixas or [])})
    excluidas = sorted({int(d) for d in (dezenas_excluidas or [])})

    for d in fixas + excluidas:
        if not (min_n <= d <= max_n):
            raise ValueError(
                f"Dezena {d} fora do intervalo permitido para {cfg['nome']} ({min_n} a {max_n})."
            )

    conflito = set(fixas).intersection(excluidas)
    if conflito:
        raise ValueError(
            f"As dezenas {sorted(conflito)} não podem estar como fixas e excluídas ao mesmo tempo."
        )

    if len(fixas) > k:
        raise ValueError(
            f"Quantidade de dezenas fixas ({len(fixas)}) maior que o total do jogo ({k})."
        )

    universo_restante = [
        n for n in range(min_n, max_n + 1) if n not in fixas and n not in excluidas
    ]
    faltantes = k - len(fixas)
    if len(universo_restante) < faltantes:
        raise ValueError(
            f"Dezenas disponíveis insuficientes ({len(universo_restante)}) para completar "
            f"as {faltantes} posições restantes do jogo."
        )

    return fixas, universo_restante


def _amostrar_candidato(
    universo_restante: list[int],
    fixas: list[int],
    k: int,
    pesos_mapa: dict[int, float] | None,
    rng: random.Random,
) -> list[int]:
    """Amostra as dezenas restantes (respeitando fixas e excluídas) e retorna ordenadas."""
    faltantes = k - len(fixas)
    if faltantes == 0:
        return list(fixas)

    if pesos_mapa is None:
        escolhidas = rng.sample(universo_restante, faltantes)
    else:
        pesos_restantes = [pesos_mapa[n] for n in universo_restante]
        escolhidas = _amostragem_ponderada_sem_reposicao(
            universo_restante, pesos_restantes, faltantes, rng
        )

    return sorted(fixas + escolhidas)


def gerar_jogo(
    loteria: str,
    estrategia: str = "equilibrado",
    df: pd.DataFrame | None = None,
    quantidade_dezenas: int | None = None,
    filtros: FiltrosCurvaNormal | None = None,
    aplicar_filtros: bool = True,
    bloquear_sorteados: bool = True,
    fator_desvio: float = 1.0,
    dezenas_fixas: list[int] | None = None,
    dezenas_excluidas: list[int] | None = None,
    max_tentativas: int = 10_000,
    seed: int | None = None,
) -> list[int]:
    """Gera uma aposta que respeita os filtros da curva normal e a trava contra combinações já sorteadas."""
    loteria = validar_loteria(loteria)
    if estrategia not in ESTRATEGIAS_DISPONIVEIS:
        opcoes = ", ".join(ESTRATEGIAS_DISPONIVEIS.keys())
        raise ValueError(f"Estratégia '{estrategia}' inválida. Opções: {opcoes}.")

    if df is None:
        df = carregar_dados(loteria)

    cfg = LOTERIAS_CONFIG[loteria]
    k = _validar_quantidade_dezenas(loteria, quantidade_dezenas)
    fixas, universo_restante = _preparar_universo_e_fixas(
        loteria, k, dezenas_fixas, dezenas_excluidas
    )
    rng = random.Random(seed)
    universo = list(range(cfg["min_numero"], cfg["max_numero"] + 1))

    filtros_ativos: FiltrosCurvaNormal | None = None
    if aplicar_filtros:
        filtros_ativos = filtros or obter_filtros_historicos(
            df=df,
            loteria=loteria,
            quantidade_dezenas=k,
            fator_desvio=fator_desvio,
        )

    combinacoes_sorteadas = extrair_combinacoes_sorteadas(df) if bloquear_sorteados else None
    pesos = _calcular_pesos_estrategia(loteria, estrategia, df)
    pesos_mapa = dict(zip(universo, pesos)) if pesos is not None else None

    for _ in range(max_tentativas):
        candidato = _amostrar_candidato(universo_restante, fixas, k, pesos_mapa, rng)
        valido, _ = validar_jogo_filtros(
            jogo=candidato,
            filtros=filtros_ativos,
            combinacoes_sorteadas=combinacoes_sorteadas,
        )
        if valido:
            return candidato

    raise RuntimeError(
        f"Não foi possível gerar um jogo válido para '{loteria}' após {max_tentativas} tentativas "
        "com os filtros configurados."
    )


def gerar_multiplos_jogos(
    loteria: str,
    quantidade_jogos: int = 5,
    estrategia: str = "equilibrado",
    df: pd.DataFrame | None = None,
    quantidade_dezenas: int | None = None,
    filtros: FiltrosCurvaNormal | None = None,
    aplicar_filtros: bool = True,
    bloquear_sorteados: bool = True,
    fator_desvio: float = 1.0,
    dezenas_fixas: list[int] | None = None,
    dezenas_excluidas: list[int] | None = None,
    max_tentativas_por_jogo: int = 10_000,
    seed: int | None = None,
) -> list[list[int]]:
    """Gera múltiplos jogos distintos que respeitam todos os filtros e nunca repetem concursos passados."""
    if quantidade_jogos < 1:
        raise ValueError("A quantidade de jogos deve ser pelo menos 1.")

    loteria = validar_loteria(loteria)
    if estrategia not in ESTRATEGIAS_DISPONIVEIS:
        opcoes = ", ".join(ESTRATEGIAS_DISPONIVEIS.keys())
        raise ValueError(f"Estratégia '{estrategia}' inválida. Opções: {opcoes}.")

    if df is None:
        df = carregar_dados(loteria)

    cfg = LOTERIAS_CONFIG[loteria]
    k = _validar_quantidade_dezenas(loteria, quantidade_dezenas)
    fixas, universo_restante = _preparar_universo_e_fixas(
        loteria, k, dezenas_fixas, dezenas_excluidas
    )
    rng = random.Random(seed)
    universo = list(range(cfg["min_numero"], cfg["max_numero"] + 1))

    filtros_ativos: FiltrosCurvaNormal | None = None
    if aplicar_filtros:
        filtros_ativos = filtros or obter_filtros_historicos(
            df=df,
            loteria=loteria,
            quantidade_dezenas=k,
            fator_desvio=fator_desvio,
        )

    combinacoes_sorteadas = extrair_combinacoes_sorteadas(df) if bloquear_sorteados else None
    pesos = _calcular_pesos_estrategia(loteria, estrategia, df)
    pesos_mapa = dict(zip(universo, pesos)) if pesos is not None else None

    jogos: list[list[int]] = []
    vistos: set[tuple[int, ...]] = set()
    max_tentativas_total = quantidade_jogos * max_tentativas_por_jogo

    for _ in range(max_tentativas_total):
        if len(jogos) >= quantidade_jogos:
            break

        candidato = _amostrar_candidato(universo_restante, fixas, k, pesos_mapa, rng)
        chave = tuple(candidato)
        if chave in vistos:
            continue

        valido, _ = validar_jogo_filtros(
            jogo=candidato,
            filtros=filtros_ativos,
            combinacoes_sorteadas=combinacoes_sorteadas,
        )
        if valido:
            vistos.add(chave)
            jogos.append(candidato)

    if len(jogos) < quantidade_jogos:
        raise RuntimeError(
            f"Apenas {len(jogos)} de {quantidade_jogos} jogos válidos puderam ser gerados "
            f"para '{loteria}' com os filtros configurados."
        )

    return jogos


def interpretar_jogos_texto(texto: str, loteria: str) -> list[list[int]]:
    """Extrai listas de dezenas válidas a partir de texto colado (uma aposta por linha)."""
    loteria = validar_loteria(loteria)
    cfg = LOTERIAS_CONFIG[loteria]
    min_n, max_n = cfg["min_numero"], cfg["max_numero"]
    dezenas_min = cfg["dezenas_min"]

    jogos: list[list[int]] = []
    for linha in texto.splitlines():
        linha_limpa = linha.strip()
        if not linha_limpa:
            continue
        # Remove prefixos como "Jogo 01:" ou "Aposta 1 -"
        linha_limpa = re.sub(r"^(jogo|aposta)\s*\d+\s*[:\-]\s*", "", linha_limpa, flags=re.IGNORECASE)
        # Se for linha CSV com índice inicial e aspas/separador (ex: "1,03 - 12 - ..."), mantém a parte das dezenas
        if "," in linha_limpa and "-" in linha_limpa:
            partes = linha_limpa.split(",", 1)
            if partes[0].strip().isdigit():
                linha_limpa = partes[1]

        numeros = [int(n) for n in re.findall(r"\d+", linha_limpa)]
        validos = sorted({n for n in numeros if min_n <= n <= max_n})
        if len(validos) >= dezenas_min:
            jogos.append(validos)

    return jogos


def conferir_no_concurso(
    jogo: list[int],
    dezenas_sorteadas: list[int],
    loteria: str,
) -> dict[str, Any]:
    """Confere um jogo específico contra um único concurso oficial."""
    loteria = validar_loteria(loteria)
    faixas = LOTERIAS_CONFIG[loteria]["faixas_premiacao"]
    acertadas = sorted(set(jogo).intersection(dezenas_sorteadas))
    qtd = len(acertadas)

    if loteria == "megasena":
        nomes_faixa = {4: "Quadra", 5: "Quina", 6: "Sena"}
        status = nomes_faixa.get(qtd, "Não premiado")
    elif loteria == "quina":
        nomes_faixa = {2: "Duque", 3: "Terno", 4: "Quadra", 5: "Quina"}
        status = nomes_faixa.get(qtd, "Não premiado")
    else:
        status = f"{qtd} pontos (Premiado)" if qtd in faixas else "Não premiado"

    return {
        "acertos": qtd,
        "dezenas_acertadas": acertadas,
        "premiado": qtd in faixas,
        "status": status,
    }


GARANTIAS_FECHAMENTO: dict[str, dict[int, str]] = {
    "megasena": {
        3: "Terno (3 acertos)",
        4: "Quadra (4 acertos)",
        5: "Quina (5 acertos)",
    },
    "lotofacil": {
        11: "11 pontos",
        12: "12 pontos",
        13: "13 pontos",
        14: "14 pontos",
    },
    "quina": {
        2: "Duque (2 acertos)",
        3: "Terno (3 acertos)",
        4: "Quadra (4 acertos)",
    },
}


def gerar_fechamento(
    dezenas_escolhidas: list[int],
    loteria: str,
    garantia: int,
) -> dict[str, Any]:
    """Gera um fechamento matemático (desdobramento) via algoritmo guloso (greedy covering).

    Encontra o menor conjunto possível de apostas simples (tamanho `dezenas_padrao`)
    que cobre 100% de todas as combinações de tamanho `garantia` formadas a partir
    das `dezenas_escolhidas`.
    """
    loteria = validar_loteria(loteria)
    cfg = LOTERIAS_CONFIG[loteria]
    k = cfg["dezenas_padrao"]
    min_n, max_n = cfg["min_numero"], cfg["max_numero"]

    dezenas = sorted({int(d) for d in dezenas_escolhidas})
    for d in dezenas:
        if not (min_n <= d <= max_n):
            raise ValueError(
                f"Dezena {d} fora do intervalo permitido para {cfg['nome']} ({min_n} a {max_n})."
            )

    v = len(dezenas)
    if v < k:
        raise ValueError(
            f"Escolha ao menos {k} dezenas para gerar um fechamento na {cfg['nome']}."
        )
    if not (2 <= garantia <= k):
        raise ValueError(
            f"Garantia inválida ({garantia}). Deve estar entre 2 e {k} para {cfg['nome']}."
        )

    total_subconjuntos = math.comb(v, garantia)
    total_candidatos = math.comb(v, k)
    if total_candidatos * math.comb(k, garantia) > 2_000_000:
        raise ValueError(
            f"Combinação muito grande para fechamento exato em tempo real "
            f"({v} dezenas com garantia {garantia}). Reduza a quantidade de dezenas "
            f"ou escolha uma garantia maior."
        )

    if v == k:
        jogos_escolhidos = [dezenas]
    else:
        # Constrói índice invertido com bitmasks para execução gulosa em tempo linear
        candidatos_idx = list(itertools.combinations(range(v), k))
        subconjuntos_por_cand: list[list[int]] = []
        cands_por_subconjunto: dict[int, list[int]] = {}
        nao_cobertos: set[int] = set()

        for c_idx, comb in enumerate(candidatos_idx):
            cobertos_c: list[int] = []
            for sub in itertools.combinations(comb, garantia):
                mask = 0
                for bit in sub:
                    mask |= 1 << bit
                cobertos_c.append(mask)
                nao_cobertos.add(mask)
                cands_por_subconjunto.setdefault(mask, []).append(c_idx)
            subconjuntos_por_cand.append(cobertos_c)

        ganhos = [len(s) for s in subconjuntos_por_cand]
        usados: set[int] = set()
        jogos_escolhidos = []

        while nao_cobertos:
            melhor_c = -1
            melhor_ganho = 0
            for c_idx, g in enumerate(ganhos):
                if c_idx not in usados and g > melhor_ganho:
                    melhor_ganho = g
                    melhor_c = c_idx

            if melhor_c == -1:
                break

            usados.add(melhor_c)
            jogos_escolhidos.append([dezenas[i] for i in candidatos_idx[melhor_c]])

            for mask in subconjuntos_por_cand[melhor_c]:
                if mask in nao_cobertos:
                    nao_cobertos.remove(mask)
                    for outro_c in cands_por_subconjunto[mask]:
                        ganhos[outro_c] -= 1

    custo_info = calcular_custo_total(loteria, len(jogos_escolhidos), k)
    custo_fechamento = custo_info["custo_total"]

    custo_multipla: float | None = None
    economia: float | None = None
    economia_pct: float | None = None
    if v <= cfg["dezenas_max"]:
        custo_multipla = obter_preco_aposta(loteria, v)
        economia = round(custo_multipla - custo_fechamento, 2)
        economia_pct = round((economia / custo_multipla) * 100, 1) if custo_multipla > 0 else 0.0

    return {
        "loteria": loteria,
        "dezenas_escolhidas": dezenas,
        "garantia": garantia,
        "jogos": jogos_escolhidos,
        "total_jogos": len(jogos_escolhidos),
        "total_combinacoes_cobertas": total_subconjuntos,
        "custo_unitario": custo_info["valor_unitario"],
        "custo_fechamento": custo_fechamento,
        "custo_aposta_multipla": custo_multipla,
        "economia": economia,
        "economia_percentual": economia_pct,
    }


def verificar_cobertura_fechamento(
    jogos: list[list[int]],
    dezenas_escolhidas: list[int],
    garantia: int,
) -> bool:
    """Verifica matematicamente se os bilhetes cobrem 100% dos subconjuntos de tamanho `garantia`."""
    dezenas = sorted({int(d) for d in dezenas_escolhidas})
    conjuntos_jogos = [set(j) for j in jogos]
    for sub in itertools.combinations(dezenas, garantia):
        sub_set = set(sub)
        if not any(sub_set.issubset(j) for j in conjuntos_jogos):
            return False
    return True


def conferir_jogo(jogo: list[int], df: pd.DataFrame, loteria: str) -> dict[str, Any]:
    """Verifica o desempenho histórico de um jogo contra todos os concursos passados."""
    loteria = validar_loteria(loteria)
    faixas = LOTERIAS_CONFIG[loteria]["faixas_premiacao"]
    conjunto_jogo = set(jogo)

    contagem_faixas = {faixa: 0 for faixa in faixas}
    melhor_acerto = 0

    for dezenas in df["dezenas"]:
        acertos = len(conjunto_jogo.intersection(dezenas))
        if acertos > melhor_acerto:
            melhor_acerto = acertos
        if acertos in contagem_faixas:
            contagem_faixas[acertos] += 1

    return {
        "melhor_acerto": melhor_acerto,
        "premiacoes_historicas": contagem_faixas,
    }
