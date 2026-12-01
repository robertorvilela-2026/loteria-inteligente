"""Módulo responsável pela coleta, normalização e cache local dos resultados das Loterias Caixa."""

from __future__ import annotations

import ast
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import requests

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"

API_HISTORICO_URL = "https://loteriascaixa-api.herokuapp.com/api/{loteria}"
API_CAIXA_OFICIAL_URL = "https://servicebus2.caixa.gov.br/portaldeloterias/api/{loteria}"

LOTERIAS_CONFIG: dict[str, dict[str, Any]] = {
    "megasena": {
        "nome": "Mega-Sena",
        "min_numero": 1,
        "max_numero": 60,
        "dezenas_padrao": 6,
        "dezenas_min": 6,
        "dezenas_max": 20,
        "faixas_premiacao": [4, 5, 6],
        "preco_aposta_simples": 6.00,
        "volante_linhas": 6,
        "volante_colunas": 10,
        "cor_primaria": "#16a34a",
    },
    "lotofacil": {
        "nome": "Lotofácil",
        "min_numero": 1,
        "max_numero": 25,
        "dezenas_padrao": 15,
        "dezenas_min": 15,
        "dezenas_max": 20,
        "faixas_premiacao": [11, 12, 13, 14, 15],
        "preco_aposta_simples": 3.50,
        "volante_linhas": 5,
        "volante_colunas": 5,
        "cor_primaria": "#9333ea",
    },
    "quina": {
        "nome": "Quina",
        "min_numero": 1,
        "max_numero": 80,
        "dezenas_padrao": 5,
        "dezenas_min": 5,
        "dezenas_max": 15,
        "faixas_premiacao": [2, 3, 4, 5],
        "preco_aposta_simples": 3.00,
        "volante_linhas": 8,
        "volante_colunas": 10,
        "cor_primaria": "#2563eb",
    },
}

# Tabela oficial de valores de apostas simples e múltiplas da Caixa (reajuste vigente)
TABELA_PRECOS_CAIXA: dict[str, dict[int, float]] = {
    lot: {
        k: round(math.comb(k, cfg["dezenas_padrao"]) * cfg["preco_aposta_simples"], 2)
        for k in range(cfg["dezenas_min"], cfg["dezenas_max"] + 1)
    }
    for lot, cfg in LOTERIAS_CONFIG.items()
}


def obter_preco_aposta(loteria: str, quantidade_dezenas: int) -> float:
    """Retorna o valor oficial da Caixa (em R$) para uma aposta com N dezenas."""
    loteria = validar_loteria(loteria)
    tabela = TABELA_PRECOS_CAIXA[loteria]
    if quantidade_dezenas not in tabela:
        cfg = LOTERIAS_CONFIG[loteria]
        raise ValueError(
            f"Quantidade de dezenas inválida ({quantidade_dezenas}) para {cfg['nome']}. "
            f"Permitido: {cfg['dezenas_min']} a {cfg['dezenas_max']}."
        )
    return tabela[quantidade_dezenas]


def calcular_custo_total(
    loteria: str,
    quantidade_jogos: int,
    quantidade_dezenas: int | None = None,
) -> dict[str, float]:
    """Calcula valor unitário e custo total (R$) para um conjunto de apostas."""
    loteria = validar_loteria(loteria)
    cfg = LOTERIAS_CONFIG[loteria]
    k = quantidade_dezenas if quantidade_dezenas is not None else cfg["dezenas_padrao"]
    valor_unitario = obter_preco_aposta(loteria, k)
    custo_total = round(valor_unitario * quantidade_jogos, 2)
    return {
        "valor_unitario": valor_unitario,
        "custo_total": custo_total,
        "apostas_equivalentes": int(math.comb(k, cfg["dezenas_padrao"]) * quantidade_jogos),
    }


def formatar_brl(valor: float) -> str:
    """Formata um valor numérico no padrão monetário brasileiro (R$ 1.234,50)."""
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def validar_loteria(loteria: str) -> str:
    """Valida e normaliza o identificador da loteria."""
    chave = loteria.strip().lower().replace("-", "").replace(" ", "")
    if chave not in LOTERIAS_CONFIG:
        opcoes = ", ".join(LOTERIAS_CONFIG.keys())
        raise ValueError(f"Loteria '{loteria}' não suportada. Use uma das opções: {opcoes}.")
    return chave


def _normalizar_registro(item: dict[str, Any]) -> dict[str, Any] | None:
    """Converte um registro bruto da API para o formato padrão interno."""
    concurso = item.get("concurso") or item.get("numero")
    data = item.get("data") or item.get("dataApuracao") or ""
    dezenas_raw = item.get("dezenas") or item.get("listaDezenas") or []

    if concurso is None or not dezenas_raw:
        return None

    dezenas = sorted(int(d) for d in dezenas_raw)
    return {
        "concurso": int(concurso),
        "data": str(data),
        "dezenas": dezenas,
    }


def buscar_resultados_api(
    loteria: str,
    timeout: int = 30,
    fallback_ultimos: int = 30,
) -> list[dict[str, Any]]:
    """Consulta a API pública de resultados históricos das Loterias Caixa.

    Tenta primeiro a API pública com histórico completo (loteriascaixa-api).
    Em caso de indisponibilidade, recorre à API oficial da Caixa para os
    últimos concursos.
    """
    loteria = validar_loteria(loteria)
    headers = {"User-Agent": "loteria-inteligente/1.0"}

    # 1. Tentativa principal: API pública com histórico completo
    try:
        url = API_HISTORICO_URL.format(loteria=loteria)
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()

        if isinstance(payload, list) and payload:
            registros = []
            for item in payload:
                normalizado = _normalizar_registro(item)
                if normalizado:
                    registros.append(normalizado)
            if registros:
                registros.sort(key=lambda r: r["concurso"])
                return registros
    except (requests.RequestException, ValueError):
        pass

    # 2. Fallback: API oficial da Caixa (últimos N concursos)
    try:
        url_ultimo = API_CAIXA_OFICIAL_URL.format(loteria=loteria)
        resp = requests.get(url_ultimo, headers=headers, timeout=timeout)
        resp.raise_for_status()
        ultimo = _normalizar_registro(resp.json())
        if not ultimo:
            raise RuntimeError("Resposta inválida da API oficial da Caixa.")

        registros = [ultimo]
        concurso_atual = ultimo["concurso"]
        inicio = max(1, concurso_atual - fallback_ultimos + 1)

        for num in range(concurso_atual - 1, inicio - 1, -1):
            r = requests.get(f"{url_ultimo}/{num}", headers=headers, timeout=timeout)
            if r.status_code == 200:
                norm = _normalizar_registro(r.json())
                if norm:
                    registros.append(norm)

        registros.sort(key=lambda r: r["concurso"])
        return registros
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(
            f"Não foi possível obter os resultados da loteria '{loteria}' nas APIs públicas."
        ) from exc


def caminho_cache(loteria: str, formato: str = "json", cache_dir: Path | None = None) -> Path:
    """Retorna o caminho do arquivo de cache local para a loteria especificada."""
    loteria = validar_loteria(loteria)
    formato = formato.lower().lstrip(".")
    if formato not in {"json", "csv"}:
        raise ValueError("Formato de cache deve ser 'json' ou 'csv'.")
    diretorio = cache_dir or CACHE_DIR
    return diretorio / f"{loteria}.{formato}"


def salvar_cache(
    registros: list[dict[str, Any]],
    loteria: str,
    formato: str = "json",
    cache_dir: Path | None = None,
) -> Path:
    """Salva os resultados históricos em cache local (.json ou .csv)."""
    caminho = caminho_cache(loteria, formato=formato, cache_dir=cache_dir)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    if formato == "json":
        conteudo = {
            "loteria": validar_loteria(loteria),
            "atualizado_em": datetime.now().isoformat(timespec="seconds"),
            "total_concursos": len(registros),
            "resultados": registros,
        }
        caminho.write_text(json.dumps(conteudo, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        df = pd.DataFrame(registros)
        df.to_csv(caminho, index=False, encoding="utf-8")

    return caminho


def ler_cache(
    loteria: str,
    formato: str = "json",
    cache_dir: Path | None = None,
) -> list[dict[str, Any]] | None:
    """Lê os resultados do cache local, retornando None se o arquivo não existir."""
    caminho = caminho_cache(loteria, formato=formato, cache_dir=cache_dir)
    if not caminho.exists():
        return None

    if formato == "json":
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))
        if isinstance(conteudo, dict) and "resultados" in conteudo:
            return conteudo["resultados"]
        if isinstance(conteudo, list):
            return conteudo
        return None

    df = pd.read_csv(caminho)
    registros: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        dezenas = row["dezenas"]
        if isinstance(dezenas, str):
            dezenas = ast.literal_eval(dezenas)
        registros.append(
            {
                "concurso": int(row["concurso"]),
                "data": str(row["data"]),
                "dezenas": [int(d) for d in dezenas],
            }
        )
    return registros


def obter_info_cache(
    loteria: str,
    formato: str = "json",
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Retorna metadados sobre o cache local de uma loteria."""
    caminho = caminho_cache(loteria, formato=formato, cache_dir=cache_dir)
    if not caminho.exists():
        return {"existe": False, "caminho": str(caminho)}

    modificado_em = datetime.fromtimestamp(caminho.stat().st_mtime).strftime("%d/%m/%Y %H:%M:%S")
    info: dict[str, Any] = {
        "existe": True,
        "caminho": str(caminho),
        "modificado_em": modificado_em,
        "tamanho_kb": round(caminho.stat().st_size / 1024, 2),
    }

    if formato == "json":
        try:
            conteudo = json.loads(caminho.read_text(encoding="utf-8"))
            if isinstance(conteudo, dict):
                info["atualizado_em"] = conteudo.get("atualizado_em", modificado_em)
                info["total_concursos"] = conteudo.get("total_concursos")
        except (ValueError, OSError):
            pass

    return info


def carregar_dados(
    loteria: str,
    atualizar: bool = False,
    formato_cache: str = "json",
    cache_dir: Path | None = None,
) -> pd.DataFrame:
    """Carrega os resultados históricos da loteria, usando cache local ou consultando a API.

    Args:
        loteria: Nome da loteria ('megasena' ou 'lotofacil').
        atualizar: Se True, força nova consulta à API e sobrescreve o cache local.
        formato_cache: Formato do arquivo de cache ('json' ou 'csv').
        cache_dir: Diretório opcional para armazenar o cache.

    Returns:
        DataFrame com colunas ['concurso', 'data', 'dezenas'] ordenado por concurso.
    """
    loteria = validar_loteria(loteria)
    registros = None if atualizar else ler_cache(loteria, formato=formato_cache, cache_dir=cache_dir)

    if not registros:
        registros = buscar_resultados_api(loteria)
        salvar_cache(registros, loteria, formato=formato_cache, cache_dir=cache_dir)

    df = pd.DataFrame(registros)
    df = df.sort_values("concurso", ascending=True).reset_index(drop=True)
    return df
