"""Módulo de análise estatística dos resultados históricos das loterias."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

import pandas as pd

from dados import LOTERIAS_CONFIG, validar_loteria


def eh_primo(numero: int) -> bool:
    """Retorna True se o número inteiro for primo."""
    if numero < 2:
        return False
    if numero == 2:
        return True
    if numero % 2 == 0:
        return False
    limite = int(math.isqrt(numero))
    for divisor in range(3, limite + 1, 2):
        if numero % divisor == 0:
            return False
    return True


def contar_primos(dezenas: list[int]) -> int:
    """Conta quantos números primos existem em uma lista de dezenas."""
    return sum(1 for d in dezenas if eh_primo(int(d)))


def maior_sequencia_consecutiva(dezenas: list[int]) -> int:
    """Retorna o comprimento da maior sequência de números consecutivos nas dezenas."""
    if not dezenas:
        return 0
    ordenadas = sorted(int(d) for d in dezenas)
    maior = 1
    atual = 1
    for i in range(1, len(ordenadas)):
        if ordenadas[i] == ordenadas[i - 1] + 1:
            atual += 1
            if atual > maior:
                maior = atual
        elif ordenadas[i] != ordenadas[i - 1]:
            atual = 1
    return maior


def _todos_numeros(loteria: str) -> list[int]:
    """Retorna a lista completa de números possíveis para a loteria."""
    cfg = LOTERIAS_CONFIG[validar_loteria(loteria)]
    return list(range(cfg["min_numero"], cfg["max_numero"] + 1))


def calcular_frequencia(df: pd.DataFrame, loteria: str) -> pd.DataFrame:
    """Calcula a frequência histórica absoluta e relativa (%) de cada dezena."""
    loteria = validar_loteria(loteria)
    total_concursos = len(df)
    contagem: Counter[int] = Counter()

    for dezenas in df["dezenas"]:
        contagem.update(dezenas)

    linhas = []
    for numero in _todos_numeros(loteria):
        freq = contagem.get(numero, 0)
        percentual = (freq / total_concursos * 100) if total_concursos > 0 else 0.0
        linhas.append(
            {
                "dezena": numero,
                "frequencia": freq,
                "percentual": round(percentual, 2),
            }
        )

    return (
        pd.DataFrame(linhas)
        .sort_values(["frequencia", "dezena"], ascending=[False, True])
        .reset_index(drop=True)
    )


def numeros_quentes_e_frios(
    df: pd.DataFrame,
    loteria: str,
    quantidade: int = 10,
) -> dict[str, pd.DataFrame]:
    """Retorna os N números mais sorteados (quentes) e menos sorteados (frios)."""
    freq_df = calcular_frequencia(df, loteria)
    quentes = freq_df.head(quantidade).reset_index(drop=True)
    frios = (
        freq_df.sort_values(["frequencia", "dezena"], ascending=[True, True])
        .head(quantidade)
        .reset_index(drop=True)
    )
    return {"quentes": quentes, "frios": frios}


def calcular_atraso(df: pd.DataFrame, loteria: str) -> pd.DataFrame:
    """Calcula há quantos concursos cada dezena não é sorteada."""
    loteria = validar_loteria(loteria)
    if df.empty:
        return pd.DataFrame(columns=["dezena", "ultimo_concurso", "atraso"])

    df_ord = df.sort_values("concurso", ascending=True).reset_index(drop=True)
    ultimo_indice = len(df_ord) - 1
    ultima_aparicao_idx: dict[int, int] = {}
    ultimo_concurso_num: dict[int, int | None] = {}

    for idx, row in df_ord.iterrows():
        for num in row["dezenas"]:
            ultima_aparicao_idx[num] = idx
            ultimo_concurso_num[num] = int(row["concurso"])

    linhas = []
    for numero in _todos_numeros(loteria):
        if numero in ultima_aparicao_idx:
            atraso = ultimo_indice - ultima_aparicao_idx[numero]
            ult_conc = ultimo_concurso_num[numero]
        else:
            atraso = len(df_ord)
            ult_conc = None

        linhas.append(
            {
                "dezena": numero,
                "ultimo_concurso": ult_conc,
                "atraso": atraso,
            }
        )

    return (
        pd.DataFrame(linhas)
        .sort_values(["atraso", "dezena"], ascending=[False, True])
        .reset_index(drop=True)
    )


def calcular_repeticoes_anterior(df: pd.DataFrame) -> dict[str, Any]:
    """Calcula estatísticas de repetição de dezenas em relação ao concurso anterior."""
    if len(df) < 2:
        return {
            "media": 0.0,
            "mediana": 0.0,
            "desvio_padrao": 0.0,
            "minimo": 0,
            "maximo": 0,
            "distribuicao": pd.DataFrame(columns=["repeticoes", "ocorrencias", "percentual"]),
        }

    df_ord = df.sort_values("concurso", ascending=True).reset_index(drop=True)
    lista_dezenas = [set(d) for d in df_ord["dezenas"]]
    repeticoes = [
        len(lista_dezenas[i].intersection(lista_dezenas[i - 1]))
        for i in range(1, len(lista_dezenas))
    ]

    serie = pd.Series(repeticoes, dtype=float)
    contagem = Counter(repeticoes)
    total = len(repeticoes)
    distribuicao = (
        pd.DataFrame(
            [
                {
                    "repeticoes": qtd,
                    "ocorrencias": oc,
                    "percentual": round(oc / total * 100, 2),
                }
                for qtd, oc in sorted(contagem.items())
            ]
        )
        .sort_values("repeticoes")
        .reset_index(drop=True)
    )

    return {
        "media": round(float(serie.mean()), 2),
        "mediana": round(float(serie.median()), 2),
        "desvio_padrao": round(float(serie.std(ddof=0)), 2),
        "minimo": int(serie.min()),
        "maximo": int(serie.max()),
        "distribuicao": distribuicao,
    }


def analisar_pares_impares(df: pd.DataFrame) -> pd.DataFrame:
    """Analisa a distribuição da quantidade de dezenas pares e ímpares por concurso."""
    if df.empty:
        return pd.DataFrame(columns=["padrao", "pares", "impares", "ocorrencias", "percentual"])

    contagem: Counter[tuple[int, int]] = Counter()
    for dezenas in df["dezenas"]:
        pares = sum(1 for d in dezenas if d % 2 == 0)
        impares = len(dezenas) - pares
        contagem[(pares, impares)] += 1

    total = len(df)
    linhas = [
        {
            "padrao": f"{pares}P / {impares}I",
            "pares": pares,
            "impares": impares,
            "ocorrencias": qtd,
            "percentual": round(qtd / total * 100, 2),
        }
        for (pares, impares), qtd in contagem.items()
    ]

    return (
        pd.DataFrame(linhas)
        .sort_values("ocorrencias", ascending=False)
        .reset_index(drop=True)
    )


def analisar_soma_dezenas(df: pd.DataFrame) -> dict[str, float]:
    """Calcula estatísticas descritivas da soma das dezenas sorteadas."""
    if df.empty:
        return {"media": 0.0, "mediana": 0.0, "desvio_padrao": 0.0, "minimo": 0.0, "maximo": 0.0}

    somas = df["dezenas"].apply(sum)
    return {
        "media": round(float(somas.mean()), 2),
        "mediana": round(float(somas.median()), 2),
        "desvio_padrao": round(float(somas.std(ddof=0)), 2),
        "minimo": float(somas.min()),
        "maximo": float(somas.max()),
    }


def analisar_primos(df: pd.DataFrame) -> dict[str, Any]:
    """Calcula estatísticas descritivas da quantidade de números primos por concurso."""
    if df.empty:
        return {
            "media": 0.0,
            "mediana": 0.0,
            "desvio_padrao": 0.0,
            "minimo": 0,
            "maximo": 0,
        }

    primos = df["dezenas"].apply(contar_primos)
    return {
        "media": round(float(primos.mean()), 2),
        "mediana": round(float(primos.median()), 2),
        "desvio_padrao": round(float(primos.std(ddof=0)), 2),
        "minimo": int(primos.min()),
        "maximo": int(primos.max()),
    }


def analisar_sequencias(df: pd.DataFrame) -> dict[str, Any]:
    """Calcula estatísticas da maior sequência de dezenas consecutivas por concurso."""
    if df.empty:
        return {
            "media": 0.0,
            "mediana": 0.0,
            "desvio_padrao": 0.0,
            "minimo": 0,
            "maximo": 0,
        }

    seqs = df["dezenas"].apply(maior_sequencia_consecutiva)
    return {
        "media": round(float(seqs.mean()), 2),
        "mediana": round(float(seqs.median()), 2),
        "desvio_padrao": round(float(seqs.std(ddof=0)), 2),
        "minimo": int(seqs.min()),
        "maximo": int(seqs.max()),
    }


def calcular_limites_curva_normal(
    df: pd.DataFrame,
    loteria: str,
    quantidade_dezenas: int | None = None,
    fator_desvio: float = 1.0,
) -> dict[str, Any]:
    """Calcula faixas ideais de filtros com base na curva normal (μ ± z·σ) do histórico real.

    Para quantidades de dezenas maiores que a padrão da loteria, ajusta os limites
    proporcionalmente respeitando os limites matemáticos do universo de números.
    """
    loteria = validar_loteria(loteria)
    cfg = LOTERIAS_CONFIG[loteria]
    k = quantidade_dezenas if quantidade_dezenas is not None else cfg["dezenas_padrao"]
    fator_escala = k / cfg["dezenas_padrao"]

    universo = _todos_numeros(loteria)
    total_pares_universo = sum(1 for n in universo if n % 2 == 0)
    total_impares_universo = len(universo) - total_pares_universo
    total_primos_universo = sum(1 for n in universo if eh_primo(n))

    soma_stats = analisar_soma_dezenas(df)
    primos_stats = analisar_primos(df)
    seq_stats = analisar_sequencias(df)
    rep_stats = calcular_repeticoes_anterior(df)

    pares_serie = df["dezenas"].apply(lambda d: sum(1 for x in d if x % 2 == 0))
    pares_media = float(pares_serie.mean()) if not df.empty else k / 2.0
    pares_std = float(pares_serie.std(ddof=0)) if not df.empty else 1.0

    # Faixa de pares baseada em μ ± z·σ (escalada por k / dezenas_padrao)
    pares_min_teorico = max(0, k - total_impares_universo)
    pares_max_teorico = min(k, total_pares_universo)
    pares_min = max(
        pares_min_teorico,
        int(round((pares_media - fator_desvio * pares_std) * fator_escala)),
    )
    pares_max = min(
        pares_max_teorico,
        int(round((pares_media + fator_desvio * pares_std) * fator_escala)),
    )
    if pares_min > pares_max:
        pares_min, pares_max = pares_min_teorico, pares_max_teorico

    # Faixa de soma baseada em μ ± z·σ (escalada por k / dezenas_padrao)
    soma_min_teorica = sum(universo[:k])
    soma_max_teorica = sum(universo[-k:])
    soma_min = max(
        soma_min_teorica,
        int(round((soma_stats["media"] - fator_desvio * soma_stats["desvio_padrao"]) * fator_escala)),
    )
    soma_max = min(
        soma_max_teorica,
        int(round((soma_stats["media"] + fator_desvio * soma_stats["desvio_padrao"]) * fator_escala)),
    )
    if soma_min > soma_max:
        soma_min, soma_max = soma_min_teorica, soma_max_teorica

    # Faixa de primos baseada em μ ± z·σ
    primos_min_teorico = max(0, k - (len(universo) - total_primos_universo))
    primos_max_teorico = min(k, total_primos_universo)
    primos_min = max(
        primos_min_teorico,
        int(round((primos_stats["media"] - fator_desvio * primos_stats["desvio_padrao"]) * fator_escala)),
    )
    primos_max = min(
        primos_max_teorico,
        int(round((primos_stats["media"] + fator_desvio * primos_stats["desvio_padrao"]) * fator_escala)),
    )
    if primos_min > primos_max:
        primos_min, primos_max = primos_min_teorico, primos_max_teorico

    # Limite superior para sequência consecutiva (evita sequências longas acima de μ + z·σ)
    max_seq_base = int(round((seq_stats["media"] + fator_desvio * seq_stats["desvio_padrao"]) * fator_escala))
    # Garante limite mínimo factível pelo Princípio da Casa dos Pombos
    lacunas_disponiveis = len(universo) - k + 1
    min_seq_factivel = max(2, math.ceil(k / lacunas_disponiveis))
    max_sequencia = min(k, max(min_seq_factivel, max_seq_base))

    return {
        "pares_min": pares_min,
        "pares_max": pares_max,
        "soma_min": soma_min,
        "soma_max": soma_max,
        "primos_min": primos_min,
        "primos_max": primos_max,
        "max_sequencia_consecutiva": max_sequencia,
        "repeticoes_anterior_media": rep_stats["media"],
        "fator_desvio": fator_desvio,
    }


def resumo_estatistico(df: pd.DataFrame, loteria: str) -> dict[str, Any]:
    """Consolida os principais indicadores estatísticos da loteria."""
    loteria = validar_loteria(loteria)
    ultimo = df.iloc[-1] if not df.empty else None
    return {
        "loteria": loteria,
        "total_concursos": len(df),
        "ultimo_concurso": int(ultimo["concurso"]) if ultimo is not None else None,
        "ultima_data": str(ultimo["data"]) if ultimo is not None else None,
        "ultimas_dezenas": list(ultimo["dezenas"]) if ultimo is not None else [],
        "soma": analisar_soma_dezenas(df),
        "frequencia": calcular_frequencia(df, loteria),
        "atraso": calcular_atraso(df, loteria),
        "pares_impares": analisar_pares_impares(df),
        "repeticoes_anterior": calcular_repeticoes_anterior(df),
        "primos": analisar_primos(df),
        "sequencias": analisar_sequencias(df),
        "limites_curva_normal": calcular_limites_curva_normal(df, loteria),
    }
