"""Módulo responsável pela coleta, normalização e cache local dos resultados das Loterias Caixa."""

from __future__ import annotations

import ast
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import requests

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"

API_HISTORICO_URL = "https://herokuapp.com{loteria}"
API_CAIXA_OFICIAL_URL = "https://caixa.gov.br{loteria}"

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
        "dias_sorteio": [1, 3, 5],  # Terça, Quinta, Sábado
        "prazo_aposta": "19h00 (horário de Brasília)",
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
        "dias_sorteio": [0, 1, 2, 3, 4, 5],  # Segunda a Sábado
        "prazo_aposta": "19h00 (horário de Brasília)",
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
        "dias_sorteio": [0, 1, 2, 3, 4, 5],  # Segunda a Sábado
        "prazo_aposta": "19h00 (horário de Brasília)",
    },
}

TABELA_PRECOS_CAIXA: dict[str, dict[int, float]] = {
    lot: {
        k: round(math.comb(k, cfg["dezenas_padrao"]) * cfg["preco_aposta_simples"], 2)
        for k in range(cfg["dezenas_min"], cfg["dezenas_max"] + 1)
    }
    for lot, cfg in LOTERIAS_CONFIG.items()
}


def obter_preco_aposta(loteria: str, quantidade_dezenas: int) -> float:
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
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def validar_loteria(loteria: str) -> str:
    chave = loteria.strip().lower().replace("-", "").replace(" ", "")
    if chave not in LOTERIAS_CONFIG:
        opcoes = ", ".join(LOTERIAS_CONFIG.keys())
        raise ValueError(f"Loteria '{loteria}' não suportada. Use uma das opções: {opcoes}.")
    return chave


def _calcular_proxima_data_sorteio(data_ultimo_str: str, dias_sorteio: list[int]) -> str:
    """Calcula a próxima data provável de sorteio com base no calendário semanal da Caixa."""
    dias_semana = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
    try:
        dt_base = datetime.strptime(data_ultimo_str.strip(), "%d/%m/%Y")
    except ValueError:
        dt_base = datetime.now()

    for deslocamento in range(1, 8):
        candidato = dt_base + timedelta(days=deslocamento)
        if candidato.weekday() in dias_sorteio:
            nome_dia = dias_semana[candidato.weekday()]
            return f"{candidato.strftime('%d/%m/%Y')} ({nome_dia}-feira)"
    return "A definir pela Caixa"


def obter_detalhes_ultimo_concurso(loteria: str, data_ultimo_str: str = "") -> dict[str, Any]:
    """Consulta os detalhes completos do último concurso (acumulação, ganhadores e próximo sorteio)."""
    loteria = validar_loteria(loteria)
    cfg = LOTERIAS_CONFIG[loteria]
    headers = {"User-Agent": "loteria-inteligente/1.0"}

    detalhes: dict[str, Any] = {
        "acumulou": None,
        "ganhadores_principal": None,
        "premio_principal": None,
        "proximo_concurso": None,
        "data_proximo_sorteio": _calcular_proxima_data_sorteio(data_ultimo_str, cfg["dias_sorteio"]),
        "valor_estimado_proximo": None,
        "prazo_aposta": cfg["prazo_aposta"],
    }

    # 1. Tenta API pública /latest
    try:
        resp = requests.get(f"{API_HISTORICO_URL.format(loteria=loteria)}/latest", headers=headers, timeout=10)
        if resp.status_code == 200:
            payload = resp.json()
            if isinstance(payload, dict) and payload.get("concurso"):
                detalhes["acumulou"] = bool(payload.get("acumulou", False))
                premiacoes = payload.get("premiacoes") or []
                if premiacoes and isinstance(premiacoes, list):
                    faixa1 = premiacoes[0]
                    detalhes["ganhadores_principal"] = faixa1.get("ganhadores", 0)
                    detalhes["premio_principal"] = faixa1.get("valorPremio", 0.0)
                if payload.get("proximoConcurso"):
                    detalhes["proximo_concurso"] = payload.get("proximoConcurso")
                if payload.get("dataProximoConcurso"):
                    detalhes["data_proximo_sorteio"] = payload.get("dataProximoConcurso")
                if payload.get("valorEstimadoProximoConcurso"):
                    detalhes["valor_estimado_proximo"] = float(payload["valorEstimadoProximoConcurso"])
                return detalhes
    except (requests.RequestException, ValueError, TypeError):
        pass

    # 2. Fallback: API oficial da Caixa
    try:
        resp = requests.get(API_CAIXA_OFICIAL_URL.format(loteria=loteria), headers=headers, timeout=10)
        if resp.status_code == 200:
            payload = resp.json()
            if isinstance(payload, dict) and payload.get("numero"):
                detalhes["acumulou"] = bool(payload.get("acumulado", False))
                rateio = payload.get("listaRateioPremio") or []
                if rateio and isinstance(rateio, list):
                    faixa1 = rateio[0]
                    detalhes["ganhadores_principal"] = faixa1.get("numeroDeGanhadores", 0)
                    detalhes["premio_principal"] = faixa1.get("valorPremio", 0.0)
                if payload.get("numeroConcursoProximo"):
                    detalhes["proximo_concurso"] = payload.get("numeroConcursoProximo")
                if payload.get("dataProximoConcurso"):
                    detalhes["data_proximo_sorteio"] = payload.get("dataProximoConcurso")
                if payload.get("valorEstimadoProximoConcurso"):
                    detalhes["valor_estimado_proximo"] = float(payload["valorEstimadoProximoConcurso"])
    except (requests.RequestException, ValueError, TypeError):
        pass

    return detalhes


def _normalizar_registro(item: dict[str, Any]) -> dict[str, Any] | None:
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
    timeout: int = 25,
    fallback_ultimos: int = 120,
) -> list[dict[str, Any]]:
    import urllib3
    from concurrent.futures import ThreadPoolExecutor
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    loteria = validar_loteria(loteria)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, text/plain, */*",
    }

    url_gh = "https://" + "://githubusercontent.com" + f"{loteria}.json"
    try:
        resp = requests.get(url_gh, headers=headers, timeout=timeout, verify=False)
        if resp.status_code == 200:
            payload = resp.json()
            if isinstance(payload, dict):
                registros = [
                    {"concurso": int(k), "data": "", "dezenas": sorted(int(d) for d in v)}
                    for k, v in payload.items()
                    if str(k).isdigit() and isinstance(v, list)
                ]
                if registros:
                    registros.sort(key=lambda r: r["concurso"])
                    return registros
    except Exception:
        pass

    url_base = "https://" + "servicebus2.caixa.gov.br/portaldeloterias/api/" + loteria
    resp = requests.get(url_base, headers=headers, timeout=timeout, verify=False)
    resp.raise_for_status()
    ultimo = _normalizar_registro(resp.json())
    if not ultimo:
        raise RuntimeError(f"Resposta vazia da Caixa para {loteria}.")

    registros = [ultimo]
    atual = ultimo["concurso"]
    inicio = max(1, atual - fallback_ultimos + 1)
    numeros = list(range(atual - 1, inicio - 1, -1))

    def baixar_um(num: int) -> dict[str, Any] | None:
        try:
            r = requests.get(f"{url_base}/{num}", headers=headers, timeout=12, verify=False)
            if r.status_code == 200:
                return _normalizar_registro(r.json())
        except Exception:
            return None
        return None

    with ThreadPoolExecutor(max_workers=10) as pool:
        for res in pool.map(baixar_um, numeros):
            if res:
                registros.append(res)

    registros.sort(key=lambda r: r["concurso"])
    return registros


def caminho_cache(loteria: str, formato: str = "json", cache_dir: Path | None = None) -> Path:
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
    loteria = validar_loteria(loteria)
    registros = None if atualizar else ler_cache(loteria, formato=formato_cache, cache_dir=cache_dir)
    if not registros:
        registros = buscar_resultados_api(loteria)
        salvar_cache(registros, loteria, formato=formato_cache, cache_dir=cache_dir)
    df = pd.DataFrame(registros)
    df = df.sort_values("concurso", ascending=True).reset_index(drop=True)
    return df
