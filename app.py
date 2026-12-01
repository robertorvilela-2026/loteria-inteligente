"""Aplicação web Streamlit para análise estatística, geração, fechamentos, conferência e bolões."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from dados import (
    LOTERIAS_CONFIG,
    TABELA_PRECOS_CAIXA,
    calcular_custo_total,
    carregar_dados,
    formatar_brl,
    obter_detalhes_ultimo_concurso,
    obter_info_cache,
)
from estatistica import (
    contar_primos,
    maior_sequencia_consecutiva,
    resumo_estatistico,
)
from gerador import (
    ESTRATEGIAS_DISPONIVEIS,
    GARANTIAS_FECHAMENTO,
    FiltrosCurvaNormal,
    conferir_jogo,
    conferir_no_concurso,
    gerar_fechamento,
    gerar_multiplos_jogos,
    interpretar_jogos_texto,
    obter_filtros_historicos,
)

BOLOES_FILE = Path(__file__).resolve().parent / "boloes.json"
LINK_OFICIAL_CAIXA = "https://caixa.gov.br"

st.set_page_config(
    page_title="Loteria Inteligente",
    page_icon="🍀",
    layout="wide",
)

st.markdown(
    """
    <style>
    .dezena-pill {
        display: inline-block;
        padding: 4px 10px;
        margin: 2px 3px;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.9rem;
        color: #ffffff;
    }
    .jogo-card {
        padding: 12px 16px;
        border-radius: 10px;
        border: 1px solid rgba(128, 128, 128, 0.25);
        margin-bottom: 10px;
    }
    .sorteio-banner {
        padding: 14px 18px;
        border-radius: 12px;
        border: 1px solid rgba(128, 128, 128, 0.28);
        background-color: rgba(128, 128, 128, 0.05);
        margin-bottom: 14px;
    }
    .volante-box {
        padding: 12px;
        border-radius: 10px;
        border: 1px solid rgba(128, 128, 128, 0.28);
        margin-bottom: 12px;
    }
    .volante-grid {
        display: grid;
        gap: 4px;
        margin-top: 8px;
    }
    .volante-cell {
        text-align: center;
        padding: 5px 2px;
        border-radius: 6px;
        font-size: 0.78rem;
        font-weight: 600;
        border: 1px solid rgba(128, 128, 128, 0.25);
        opacity: 0.55;
    }
    .volante-cell-active {
        color: #ffffff !important;
        opacity: 1 !important;
        border-color: transparent !important;
        box-shadow: 0 1px 4px rgba(0, 0, 0, 0.25);
        font-weight: 800;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def carregar_dados_com_cache(loteria: str, formato_cache: str = "json") -> pd.DataFrame:
    return carregar_dados(loteria=loteria, atualizar=False, formato_cache=formato_cache)


@st.cache_data(ttl=1800, show_spinner=False)
def carregar_detalhes_sorteio_cache(loteria: str, data_ultimo: str) -> dict:
    return obter_detalhes_ultimo_concurso(loteria, data_ultimo)


def carregar_boloes() -> list[dict]:
    if "boloes_lista" in st.session_state:
        return st.session_state["boloes_lista"]
    if BOLOES_FILE.exists():
        try:
            dados = json.loads(BOLOES_FILE.read_text(encoding="utf-8"))
            if isinstance(dados, list):
                st.session_state["boloes_lista"] = dados
                return dados
        except (ValueError, OSError):
            pass
    st.session_state["boloes_lista"] = []
    return []


def salvar_boloes(lista: list[dict]) -> None:
    st.session_state["boloes_lista"] = lista
    try:
        BOLOES_FILE.write_text(json.dumps(lista, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def formatar_dezenas(dezenas: list[int]) -> str:
    return " - ".join(f"{d:02d}" for d in dezenas)


def renderizar_bolinhas(dezenas: list[int], loteria: str) -> str:
    cor = LOTERIAS_CONFIG[loteria]["cor_primaria"]
    return "".join(
        f'<span class="dezena-pill" style="background-color:{cor};">{d:02d}</span>'
        for d in dezenas
    )


def renderizar_volante_html(
    dezenas: list[int],
    loteria: str,
    titulo: str,
    rodape: str = "",
) -> str:
    cfg = LOTERIAS_CONFIG[loteria]
    colunas = cfg["volante_colunas"]
    max_n = cfg["max_numero"]
    cor = cfg["cor_primaria"]
    selecionadas = set(dezenas)

    celulas = []
    for num in range(1, max_n + 1):
        if num in selecionadas:
            celulas.append(
                f'<div class="volante-cell volante-cell-active" style="background-color:{cor};">'
                f"{num:02d}</div>"
            )
        else:
            celulas.append(f'<div class="volante-cell">{num:02d}</div>')

    rodape_html = f'<div style="margin-top:8px;"><small>{rodape}</small></div>' if rodape else ""
    return (
        f'<div class="volante-box">'
        f"<strong>{titulo}</strong>"
        f'<div class="volante-grid" style="grid-template-columns: repeat({colunas}, minmax(26px, 1fr));">'
        f"{''.join(celulas)}"
        f"</div>"
        f"{rodape_html}"
        f"</div>"
    )


def gerar_csv_jogos(jogos: list[list[int]], loteria: str) -> str:
    linhas = []
    for idx, jogo in enumerate(jogos, start=1):
        pares = sum(1 for n in jogo if n % 2 == 0)
        linhas.append(
            {
                "jogo": idx,
                "loteria": LOTERIAS_CONFIG[loteria]["nome"],
                "dezenas": formatar_dezenas(jogo),
                "soma": sum(jogo),
                "pares": pares,
                "impares": len(jogo) - pares,
                "primos": contar_primos(jogo),
                "maior_sequencia": maior_sequencia_consecutiva(jogo),
            }
        )
    return pd.DataFrame(linhas).to_csv(index=False)


def gerar_txt_jogos(jogos: list[list[int]], loteria: str, prefixo: str = "Jogos gerados") -> str:
    nome = LOTERIAS_CONFIG[loteria]["nome"]
    cabecalho = f"# {prefixo} - {nome} ({len(jogos)} apostas)"
    linhas = [f"Jogo {idx:02d}: {formatar_dezenas(jogo)}" for idx, jogo in enumerate(jogos, start=1)]
    return "\n".join([cabecalho, *linhas]) + "\n"


def main() -> None:
    st.title("🍀 Loteria Inteligente")
    st.caption(
        "Análise estatística histórica, gerador com filtros da curva normal, fechamentos "
        "matemáticos, conferidor e gestão de bolões para Mega-Sena, Lotofácil e Quina."
    )

    with st.sidebar:
        st.header("⚙️ Configurações")
        loteria = st.selectbox(
            "Escolha a loteria",
            options=list(LOTERIAS_CONFIG.keys()),
            format_func=lambda k: LOTERIAS_CONFIG[k]["nome"],
        )
        cfg = LOTERIAS_CONFIG[loteria]

        if st.button("🔄 Atualizar dados da API", width="stretch"):
            with st.spinner(f"Consultando API da {cfg['nome']}..."):
                try:
                    carregar_dados(loteria=loteria, atualizar=True, formato_cache="json")
                    carregar_dados_com_cache.clear()
                    carregar_detalhes_sorteio_cache.clear()
                    st.success("Dados atualizados e salvos no cache local!")
                except Exception as exc:
                    st.error(f"Erro ao atualizar dados: {exc}")

        info_cache = obter_info_cache(loteria, formato="json")
        if info_cache["existe"]:
            st.caption(
                f"Cache local atualizado em {info_cache.get('modificado_em', '-')} "
                f"({info_cache.get('tamanho_kb', 0)} KB)."
            )

    try:
        with st.spinner(f"Carregando histórico da {cfg['nome']}..."):
            df_completo = carregar_dados_com_cache(loteria, formato_cache="json")
    except Exception as exc:
        st.error(f"Não foi possível carregar os dados: {exc}")
        st.stop()

    with st.sidebar:
        st.divider()
        total_disp = len(df_completo)
        usar_todos = st.checkbox("Usar todo o histórico", value=True)
        if usar_todos:
            df = df_completo
        else:
            ultimos_n = st.slider(
                "Analisar últimos N concursos",
                min_value=min(10, total_disp),
                max_value=total_disp,
                value=min(100, total_disp),
            )
            df = df_completo.tail(ultimos_n).reset_index(drop=True)

        st.divider()
        with st.expander(f"💰 Tabela Caixa — {cfg['nome']}"):
            tabela_df = pd.DataFrame(
                [
                    {"Dezenas": k, "Valor Oficial": formatar_brl(v)}
                    for k, v in TABELA_PRECOS_CAIXA[loteria].items()
                ]
            )
            st.dataframe(tabela_df, width="stretch", hide_index=True)

    resumo = resumo_estatistico(df, loteria)
    ultimo_oficial = df_completo.iloc[-1]
    detalhes_sorteio = carregar_detalhes_sorteio_cache(loteria, str(ultimo_oficial["data"]))

    # Indicadores principais
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Concursos analisados", f"{resumo['total_concursos']:,}".replace(",", "."))
    c2.metric("Último concurso oficial", f"#{int(ultimo_oficial['concurso'])}")
    c3.metric("Soma média histórica", f"{resumo['soma']['media']:.1f}")
    c4.metric(
        "Média repetição anterior",
        f"{resumo['repeticoes_anterior']['media']:.2f}",
    )

    # Painel completo do último sorteio, próximo concurso, prazo e link oficial
    num_prox = detalhes_sorteio.get("proximo_concurso") or (int(ultimo_oficial["concurso"]) + 1)
    data_prox = detalhes_sorteio.get("data_proximo_sorteio", "A definir")
    prazo_aposta = detalhes_sorteio.get("prazo_aposta", cfg["prazo_aposta"])
    acumulou = detalhes_sorteio.get("acumulou")
    ganhadores = detalhes_sorteio.get("ganhadores_principal")
    premio_princ = detalhes_sorteio.get("premio_principal")
    estimado_prox = detalhes_sorteio.get("valor_estimado_proximo")

    if acumulou is True or ganhadores == 0:
        status_resultado = "🔥 **ACUMULOU!** Nenhum acertador na faixa principal."
    elif ganhadores is not None and ganhadores > 0:
        val_txt = f" ({formatar_brl(float(premio_princ))} cada)" if premio_princ else ""
    # ------------------------------------------------------------------
    # ABA 1: GERADOR DE JOGOS + CUSTO + FILTROS + VOLANTE VISUAL + EXPORTAÇÃO
    # ------------------------------------------------------------------
    detalhes_sorteio = carregar_detalhes_sorteio_cache(loteria, str(ultimo_oficial["data"]))
    num_prox = detalhes_sorteio.get("proximo_concurso") or (int(ultimo_oficial["concurso"]) + 1)
    data_prox = detalhes_sorteio.get("data_proximo_sorteio", "A definir")
    prazo_aposta = detalhes_sorteio.get("prazo_aposta", cfg.get("prazo_aposta", "19h00 (horário de Brasília)"))
    acumulou = detalhes_sorteio.get("acumulou")
    ganhadores = detalhes_sorteio.get("ganhadores_principal")
    premio_princ = detalhes_sorteio.get("premio_principal")
    estimado_prox = detalhes_sorteio.get("valor_estimado_proximo")
    if acumulou is True or ganhadores == 0:
        status_resultado = "🔥 **ACUMULOU!** Nenhum acertador na faixa principal."
    elif ganhadores is not None and ganhadores > 0:
        val_txt = f" ({formatar_brl(float(premio_princ))} cada)" if premio_princ else ""
        status_resultado = f"🏆 **{ganhadores} ganhador(es)** na faixa principal{val_txt}."
    else:
        status_resultado = "ℹ️ Resultado oficial conferido. Veja detalhes completos no portal da Caixa."
    estimativa_txt = f" &bull; Prêmio estimado: **{formatar_brl(float(estimado_prox))}**" if estimado_prox and estimado_prox > 0 else ""
    st.markdown(
        f'<div class="sorteio-banner">'
        f"<strong>Último sorteio ({cfg['nome']} #{int(ultimo_oficial['concurso'])} — {ultimo_oficial['data']}):</strong><br/>"
        f"{renderizar_bolinhas(list(ultimo_oficial['dezenas']), loteria)}<br/><br/>"
        f"{status_resultado}<br/>"
        f"📅 <strong>Próximo sorteio (#{num_prox}):</strong> {data_prox}{estimativa_txt}<br/>"
        f"⏰ <strong>Prazo para apostar:</strong> até as <strong>{prazo_aposta}</strong> do dia do sorteio."
        f"</div>",
        unsafe_allow_html=True,
    )
    st.link_button("🌐 Apostar / Conferir no Site Oficial da Caixa", url=LINK_OFICIAL_CAIXA, type="secondary")
    st.write("")
    aba_gerador, aba_graficos, aba_fechamentos, aba_conferidor, aba_boloes = st.tabs([
        "🎯 Gerador de Jogos", "📊 Quentes & Atrasados", "🧮 Fechamentos", "✅ Conferidor", "🤝 Gestão de Bolões"
    ])

    with aba_gerador:
        st.subheader(f"Gerar Apostas — {cfg['nome']}")

        col_a, col_b, col_c = st.columns([2, 1, 1])
        estrategia = col_a.selectbox(
            "Estratégia de ponderação",
            options=list(ESTRATEGIAS_DISPONIVEIS.keys()),
            format_func=lambda k: ESTRATEGIAS_DISPONIVEIS[k],
            key=f"estrategia_{loteria}",
        )
        qtd_jogos = int(
            col_b.number_input(
                "Quantidade de jogos",
                min_value=1,
                max_value=30,
                value=5,
                key=f"qtd_jogos_{loteria}",
            )
        )
        qtd_dezenas = int(
            col_c.number_input(
                "Dezenas por jogo",
                min_value=cfg["dezenas_min"],
                max_value=cfg["dezenas_max"],
                value=cfg["dezenas_padrao"],
                key=f"qtd_dezenas_{loteria}",
            )
        )

        custo_prev = calcular_custo_total(loteria, qtd_jogos, qtd_dezenas)
        cp1, cp2, cp3 = st.columns(3)
        cp1.metric(
            f"Valor unitário ({qtd_dezenas} dezenas)",
            formatar_brl(custo_prev["valor_unitario"]),
        )
        cp2.metric(
            f"Custo total estimado ({qtd_jogos} jogos)",
            formatar_brl(custo_prev["custo_total"]),
        )
        cp3.metric(
            "Apostas simples equivalentes",
            f"{custo_prev['apostas_equivalentes']:,}".replace(",", "."),
        )

        filtros_padrao = obter_filtros_historicos(
            df=df,
            loteria=loteria,
            quantidade_dezenas=qtd_dezenas,
        )
        universo = list(range(cfg["min_numero"], cfg["max_numero"] + 1))
        soma_min_teorica = sum(universo[:qtd_dezenas])
        soma_max_teorica = sum(universo[-qtd_dezenas:])

        with st.expander(
            "🎛️ Ajustar Filtros Estatísticos (pré-carregados pela curva normal μ ± 1σ)",
            expanded=False,
        ):
            f1, f2 = st.columns(2)
            faixa_pares = f1.slider(
                "Quantidade de dezenas pares",
                min_value=0,
                max_value=qtd_dezenas,
                value=(filtros_padrao.pares_min, filtros_padrao.pares_max),
                key=f"pares_{loteria}_{qtd_dezenas}",
            )
            faixa_soma = f2.slider(
                "Faixa de soma das dezenas",
                min_value=soma_min_teorica,
                max_value=soma_max_teorica,
                value=(filtros_padrao.soma_min, filtros_padrao.soma_max),
                key=f"soma_{loteria}_{qtd_dezenas}",
            )

            f3, f4 = st.columns(2)
            faixa_primos = f3.slider(
                "Quantidade de números primos",
                min_value=0,
                max_value=qtd_dezenas,
                value=(filtros_padrao.primos_min, filtros_padrao.primos_max),
                key=f"primos_{loteria}_{qtd_dezenas}",
            )
            max_seq = f4.slider(
                "Sequência consecutiva máxima permitida",
                min_value=1,
                max_value=qtd_dezenas,
                value=filtros_padrao.max_sequencia_consecutiva,
                key=f"seq_{loteria}_{qtd_dezenas}",
            )

            f5, f6 = st.columns(2)
            dezenas_fixas = f5.multiselect(
                "Dezenas fixas (obrigatórias em todos os jogos)",
                options=universo,
                max_selections=qtd_dezenas,
                format_func=lambda n: f"{n:02d}",
                key=f"fixas_{loteria}",
            )
            opcoes_excluidas = [n for n in universo if n not in dezenas_fixas]
            dezenas_excluidas = f6.multiselect(
                "Dezenas excluídas (nunca sorteadas)",
                options=opcoes_excluidas,
                format_func=lambda n: f"{n:02d}",
                key=f"excluidas_{loteria}",
            )

            bloquear_sorteados = st.checkbox(
                "🔒 Impedir combinação exata já sorteada no histórico",
                value=True,
                key=f"trava_{loteria}",
            )

        filtros_custom = FiltrosCurvaNormal(
            pares_min=faixa_pares[0],
            pares_max=faixa_pares[1],
            soma_min=faixa_soma[0],
            soma_max=faixa_soma[1],
            primos_min=faixa_primos[0],
            primos_max=faixa_primos[1],
            max_sequencia_consecutiva=max_seq,
        )

        chave_sessao = f"jogos_gerados_{loteria}"
        if st.button("🎲 Gerar Jogos", type="primary"):
            try:
                jogos = gerar_multiplos_jogos(
                    loteria=loteria,
                    quantidade_jogos=qtd_jogos,
                    estrategia=estrategia,
                    df=df,
                    quantidade_dezenas=qtd_dezenas,
                    filtros=filtros_custom,
                    aplicar_filtros=True,
                    bloquear_sorteados=bloquear_sorteados,
                    dezenas_fixas=dezenas_fixas,
                    dezenas_excluidas=dezenas_excluidas,
                )
                st.session_state[chave_sessao] = jogos
            except (ValueError, RuntimeError) as exc:
                st.error(f"Não foi possível gerar os jogos com esses filtros: {exc}")

        jogos_salvos: list[list[int]] = st.session_state.get(chave_sessao, [])
        if jogos_salvos:
            st.divider()
            dezenas_salvas = len(jogos_salvos[0])
            custo_real = calcular_custo_total(loteria, len(jogos_salvos), dezenas_salvas)

            st.markdown(f"#### Apostas Geradas ({len(jogos_salvos)})")
            cr1, cr2, cr3 = st.columns([1, 1, 2])
            cr1.metric("Valor unitário", formatar_brl(custo_real["valor_unitario"]))
            cr2.metric("Custo total dos jogos", formatar_brl(custo_real["custo_total"]))
            modo_exibicao = cr3.radio(
                "Visualização dos bilhetes",
                options=["Cartões", f"Volante Visual ({cfg['volante_linhas']}x{cfg['volante_colunas']})"],
                horizontal=True,
                key=f"modo_view_{loteria}",
            )

            exp1, exp2, _ = st.columns([1, 1, 3])
            exp1.download_button(
                label="📥 Exportar .CSV",
                data=gerar_csv_jogos(jogos_salvos, loteria),
                file_name=f"jogos_{loteria}.csv",
                mime="text/csv",
                width="stretch",
            )
            exp2.download_button(
                label="📥 Exportar .TXT",
                data=gerar_txt_jogos(jogos_salvos, loteria),
                file_name=f"jogos_{loteria}.txt",
                mime="text/plain",
                width="stretch",
            )

            usar_volante = modo_exibicao.startswith("Volante")
            if usar_volante:
                cols_vol = st.columns(2)
                for idx, jogo in enumerate(jogos_salvos, start=1):
                    pares = sum(1 for n in jogo if n % 2 == 0)
                    rodape = (
                        f"Soma: <b>{sum(jogo)}</b> &bull; "
                        f"Pares/Ímpares: <b>{pares}P / {len(jogo) - pares}I</b> &bull; "
                        f"Primos: <b>{contar_primos(jogo)}</b> &bull; "
                        f"Seq. máx.: <b>{maior_sequencia_consecutiva(jogo)}</b>"
                    )
                    cols_vol[(idx - 1) % 2].markdown(
                        renderizar_volante_html(jogo, loteria, f"Jogo {idx:02d}", rodape),
                        unsafe_allow_html=True,
                    )
            else:
                for idx, jogo in enumerate(jogos_salvos, start=1):
                    pares = sum(1 for n in jogo if n % 2 == 0)
                    impares = len(jogo) - pares
                    st.markdown(
                        f'<div class="jogo-card">'
                        f"<strong>Jogo {idx:02d}:</strong> {renderizar_bolinhas(jogo, loteria)}<br/>"
                        f"<small>Soma: <b>{sum(jogo)}</b> &bull; "
                        f"Pares/Ímpares: <b>{pares}P / {impares}I</b> &bull; "
                        f"Primos: <b>{contar_primos(jogo)}</b> &bull; "
                        f"Seq. máx.: <b>{maior_sequencia_consecutiva(jogo)}</b></small>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )

    # ------------------------------------------------------------------
    # ABA 2: GRÁFICOS (QUENTES & ATRASADOS)
    # ------------------------------------------------------------------
    with aba_graficos:
        st.subheader(f"Números Mais Quentes e Mais Atrasados — {cfg['nome']}")

        freq_df = resumo["frequencia"]
        atraso_df = resumo["atraso"]

        g_quentes, g_atrasados = st.columns(2)
        with g_quentes:
            st.markdown("#### 🔥 Top 15 Mais Quentes (Frequência)")
            top_quentes = freq_df.head(15).copy()
            top_quentes["Dezena"] = top_quentes["dezena"].apply(lambda d: f"{int(d):02d}")
            st.bar_chart(
                top_quentes.set_index("Dezena")["frequencia"],
                color=cfg["cor_primaria"],
            )
            st.dataframe(
                top_quentes[["Dezena", "frequencia", "percentual"]].rename(
                    columns={"frequencia": "Aparições", "percentual": "% dos concursos"}
                ),
                width="stretch",
                hide_index=True,
            )

        with g_atrasados:
            st.markdown("#### ⏳ Top 15 Mais Atrasados (Concursos sem sair)")
            top_atrasados = atraso_df.head(15).copy()
            top_atrasados["Dezena"] = top_atrasados["dezena"].apply(lambda d: f"{int(d):02d}")
            st.bar_chart(
                top_atrasados.set_index("Dezena")["atraso"],
                color="#ea580c",
            )
            st.dataframe(
                top_atrasados[["Dezena", "atraso", "ultimo_concurso"]].rename(
                    columns={"atraso": "Concursos em atraso", "ultimo_concurso": "Último concurso"}
                ),
                width="stretch",
                hide_index=True,
            )

        st.divider()
        p_col1, p_col2 = st.columns(2)
        with p_col1:
            st.markdown("#### Distribuição de Pares e Ímpares")
            par_df = resumo["pares_impares"]
            st.bar_chart(par_df.set_index("padrao")["ocorrencias"])
        with p_col2:
            st.markdown("#### Repetições do Concurso Anterior")
            rep_dist = resumo["repeticoes_anterior"]["distribuicao"]
            if not rep_dist.empty:
                st.bar_chart(rep_dist.set_index("repeticoes")["ocorrencias"])

    # ------------------------------------------------------------------
    # ABA 3: FECHAMENTOS MATEMÁTICOS (DESDOBRAMENTOS)
    # ------------------------------------------------------------------
    with aba_fechamentos:
        st.subheader(f"Fechamentos Matemáticos (Desdobramentos) — {cfg['nome']}")
        st.caption(
            "Escolha um conjunto maior de dezenas e a garantia mínima desejada. "
            "O algoritmo guloso (greedy covering) encontra a menor quantidade de bilhetes "
            "simples necessária para cobrir 100% das combinações da garantia escolhida."
        )

        qtd_sugerida = 17 if loteria == "lotofacil" else 9
        top_quentes_sug = sorted(int(d) for d in resumo["frequencia"].head(qtd_sugerida)["dezena"])
        chave_pool = f"pool_fechamento_{loteria}"
        if chave_pool not in st.session_state:
            st.session_state[chave_pool] = top_quentes_sug

        universo_fech = list(range(cfg["min_numero"], cfg["max_numero"] + 1))
        garantias_disp = GARANTIAS_FECHAMENTO[loteria]
        opcoes_garantia = list(garantias_disp.keys())
        garantia_padrao_idx = len(opcoes_garantia) - 1 if loteria == "lotofacil" else 1

        fc1, fc2 = st.columns([3, 1])
        dezenas_fech = fc1.multiselect(
            f"Dezenas do fechamento (escolha mais que {cfg['dezenas_padrao']})",
            options=universo_fech,
            format_func=lambda n: f"{n:02d}",
            key=chave_pool,
        )
        garantia_escolhida = fc2.selectbox(
            "Garantia mínima",
            options=opcoes_garantia,
            index=min(garantia_padrao_idx, len(opcoes_garantia) - 1),
            format_func=lambda g: garantias_disp[g],
            key=f"garantia_{loteria}",
        )

        chave_res_fech = f"resultado_fechamento_{loteria}"
        if st.button("🧮 Gerar Fechamento", type="primary"):
            try:
                with st.spinner("Calculando cobertura mínima via algoritmo guloso..."):
                    res_fech = gerar_fechamento(
                        dezenas_escolhidas=dezenas_fech,
                        loteria=loteria,
                        garantia=int(garantia_escolhida),
                    )
                st.session_state[chave_res_fech] = res_fech
            except ValueError as exc:
                st.error(str(exc))

        res_fech_salvo = st.session_state.get(chave_res_fech)
        if res_fech_salvo:
            st.divider()
            jogos_fech = res_fech_salvo["jogos"]
            fm1, fm2, fm3, fm4 = st.columns(4)
            fm1.metric("Bilhetes necessários", res_fech_salvo["total_jogos"])
            fm2.metric("Custo do fechamento", formatar_brl(res_fech_salvo["custo_fechamento"]))
            if res_fech_salvo["custo_aposta_multipla"] is not None:
                fm3.metric(
                    f"Aposta múltipla ({len(res_fech_salvo['dezenas_escolhidas'])} dez.)",
                    formatar_brl(res_fech_salvo["custo_aposta_multipla"]),
                )
                fm4.metric(
                    "Economia",
                    formatar_brl(res_fech_salvo["economia"]),
                    delta=f"{res_fech_salvo['economia_percentual']}%",
                )
            else:
                fm3.metric("Combinações cobertas", res_fech_salvo["total_combinacoes_cobertas"])
                fm4.metric("Cobertura", "100%")

            fe1, fe2, fe3 = st.columns([1, 1, 2])
            fe1.download_button(
                label="📥 Exportar Fechamento .CSV",
                data=gerar_csv_jogos(jogos_fech, loteria),
                file_name=f"fechamento_{loteria}.csv",
                mime="text/csv",
                width="stretch",
            )
            fe2.download_button(
                label="📥 Exportar Fechamento .TXT",
                data=gerar_txt_jogos(jogos_fech, loteria, prefixo="Fechamento matemático"),
                file_name=f"fechamento_{loteria}.txt",
                mime="text/plain",
                width="stretch",
            )
            modo_fech = fe3.radio(
                "Exibição do fechamento",
                options=["Lista", f"Volante Visual ({cfg['volante_linhas']}x{cfg['volante_colunas']})"],
                horizontal=True,
                key=f"modo_fech_{loteria}",
            )

            if modo_fech.startswith("Volante"):
                cols_fv = st.columns(2)
                for idx, jogo in enumerate(jogos_fech, start=1):
                    cols_fv[(idx - 1) % 2].markdown(
                        renderizar_volante_html(jogo, loteria, f"Bilhete {idx:02d}"),
                        unsafe_allow_html=True,
                    )
            else:
                df_fech = pd.DataFrame(
                    [
                        {
                            "Bilhete": f"Bilhete {idx:02d}",
                            "Dezenas": formatar_dezenas(j),
                            "Soma": sum(j),
                        }
                        for idx, j in enumerate(jogos_fech, start=1)
                    ]
                )
                st.dataframe(df_fech, width="stretch", hide_index=True)

    # ------------------------------------------------------------------
    # ABA 4: CONFERIDOR DE JOGOS
    # ------------------------------------------------------------------
    with aba_conferidor:
        st.subheader(f"Conferidor Automático — {cfg['nome']}")

        dezenas_ultimo = list(ultimo_oficial["dezenas"])
        num_ultimo = int(ultimo_oficial["concurso"])
        data_ultimo = str(ultimo_oficial["data"])

        st.info(
            f"**Último Concurso Oficial ({cfg['nome']} #{num_ultimo} — {data_ultimo}):** "
            f"`{formatar_dezenas(dezenas_ultimo)}`"
        )

        chave_texto_conf = f"texto_conferidor_{loteria}"
        jogos_gerados_atual = st.session_state.get(chave_sessao, [])
        if jogos_gerados_atual:
            if st.button("📋 Preencher com os jogos gerados agora"):
                st.session_state[chave_texto_conf] = "\n".join(
                    formatar_dezenas(j) for j in jogos_gerados_atual
                )

        texto_jogos = st.text_area(
            "Cole seus jogos abaixo (um jogo por linha, separados por espaço, traço ou vírgula):",
            height=150,
            key=chave_texto_conf,
            placeholder="Ex:\n04 12 23 35 48 59\n02 - 11 - 19 - 28 - 41 - 55",
        )

        if st.button("✅ Conferir Jogos", type="primary"):
            jogos_para_conferir = interpretar_jogos_texto(texto_jogos, loteria)
            if not jogos_para_conferir:
                st.warning("Nenhum jogo válido identificado. Verifique a quantidade de dezenas.")
            else:
                resultados_conf = conferir_no_concurso(
                    jogos=jogos_para_conferir,
                    dezenas_sorteadas=dezenas_ultimo,
                    loteria=loteria,
                )
                linhas_res = []
                for item in resultados_conf:
                    linhas_res.append(
                        {
                            "Jogo": f"Jogo {item['jogo_numero']:02d}",
                            "Dezenas": formatar_dezenas(item["dezenas"]),
                            "Acertos": item["quantidade_acertos"],
                            "Números Acertados": formatar_dezenas(item["acertos"]) or "-",
                            "Status": f"🏆 {item['faixa']}" if item["premiado"] else "Não premiado",
                        }
                    )
                st.dataframe(pd.DataFrame(linhas_res), width="stretch", hide_index=True)

    # ------------------------------------------------------------------
    # ABA 5: GESTÃO DE BOLÕES (HISTÓRICO, RATEIO E ESTATÍSTICAS)
    # ------------------------------------------------------------------
    with aba_boloes:
        st.subheader("🤝 Gestão de Bolões, Rateio e Estatísticas")
        st.caption(
            "Cadastre seus bolões, acompanhe pagamentos por cota, confira os resultados "
            "automaticamente e exporte o backup em JSON para não perder seus registros na nuvem."
        )

        boloes = carregar_boloes()

        bk1, bk2 = st.columns([1, 2])
        bk1.download_button(
            label="📥 Exportar Backup (.JSON)",
            data=json.dumps(boloes, ensure_ascii=False, indent=2),
            file_name=f"backup_boloes_{datetime.now().strftime('%Y%m%d')}.json",
            mime="application/json",
            width="stretch",
        )
        arquivo_backup = bk2.file_uploader(
            "Restaurar Backup (.JSON)",
            type=["json"],
            label_visibility="collapsed",
        )
        if arquivo_backup is not None:
            try:
                importados = json.loads(arquivo_backup.read().decode("utf-8"))
                if isinstance(importados, list):
                    salvar_boloes(importados)
                    st.success(f"{len(importados)} bolão(ões) restaurado(s) com sucesso!")
                    st.rerun()
            except Exception as exc:
                st.error(f"Arquivo de backup inválido: {exc}")

        st.divider()

        if boloes:
            total_investido = sum(
                b["valor_cota"] * len([p for p in b["participantes"] if p.get("pago")])
                for b in boloes
            )
            total_ganho = sum(float(b.get("premio_ganho", 0.0)) for b in boloes)
            lucro_liquido = round(total_ganho - total_investido, 2)
            roi = round((lucro_liquido / total_investido) * 100, 1) if total_investido > 0 else 0.0

            sb1, sb2, sb3, sb4 = st.columns(4)
            sb1.metric("Bolões registrados", len(boloes))
            sb2.metric("Total arrecadado (cotas pagas)", formatar_brl(total_investido))
            sb3.metric("Total ganho em prêmios", formatar_brl(total_ganho))
            sb4.metric("Lucro / Prejuízo líquido", formatar_brl(lucro_liquido), delta=f"{roi}% ROI")
            st.divider()

        with st.expander("➕ Cadastrar Novo Bolão", expanded=not bool(boloes)):
            bc1, bc2, bc3, bc4 = st.columns([2, 1, 1, 1])
            nome_bolao = bc1.text_input("Nome do Bolão", placeholder="Ex: Bolão da Firma")
            lot_bolao = bc2.selectbox(
                "Modalidade",
                options=list(LOTERIAS_CONFIG.keys()),
                format_func=lambda k: LOTERIAS_CONFIG[k]["nome"],
                key="bolao_lot_select",
            )
            concurso_bolao = int(
                bc3.number_input(
                    "Concurso alvo",
                    min_value=1,
                    value=int(ultimo_oficial["concurso"]) + 1,
                    step=1,
                )
            )
            valor_cota = float(
                bc4.number_input("Valor da cota (R$)", min_value=1.0, value=25.0, step=5.0)
            )

            col_p, col_j = st.columns(2)
            participantes_txt = col_p.text_area(
                "Participantes (um por linha — use * no final para marcar como PAGO):",
                height=130,
                placeholder="Roberto *\nAdriana *\nJoão (pendente)\nMaria *",
            )

            chave_jogos_bolao = "jogos_novo_bolao_txt"
            if st.session_state.get(f"jogos_gerados_{lot_bolao}"):
                if col_j.button("📋 Importar jogos do Gerador"):
                    st.session_state[chave_jogos_bolao] = "\n".join(
                        formatar_dezenas(j) for j in st.session_state[f"jogos_gerados_{lot_bolao}"]
                    )

            jogos_bolao_txt = col_j.text_area(
                "Jogos apostados no bolão (um por linha):",
                height=130,
                key=chave_jogos_bolao,
                placeholder="03 14 22 38 45 59\n05 11 27 33 49 60",
            )

            if st.button("💾 Salvar Bolão", type="primary"):
                jogos_validos = interpretar_jogos_texto(jogos_bolao_txt, lot_bolao)
                linhas_part = [p.strip() for p in participantes_txt.splitlines() if p.strip()]
                if not nome_bolao.strip():
                    st.error("Informe um nome para o bolão.")
                elif not linhas_part:
                    st.error("Adicione pelo menos um participante.")
                elif not jogos_validos:
                    st.error("Adicione pelo menos um jogo válido para a modalidade escolhida.")
                else:
                    participantes_obj = []
                    for linha in linhas_part:
                        pago = linha.endswith("*") or "(pago)" in linha.lower()
                        nome_limpo = linha.rstrip("*").replace("(pago)", "").replace("(pendente)", "").strip()
                        participantes_obj.append({"nome": nome_limpo, "pago": pago})

                    novo_bolao = {
                        "id": datetime.now().strftime("%Y%m%d%H%M%S"),
                        "nome": nome_bolao.strip(),
                        "loteria": lot_bolao,
                        "concurso": concurso_bolao,
                        "valor_cota": valor_cota,
                        "participantes": participantes_obj,
                        "jogos": jogos_validos,
                        "premio_ganho": 0.0,
                        "criado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
                    }
                    boloes.insert(0, novo_bolao)
                    salvar_boloes(boloes)
                    st.success(f"Bolão '{nome_bolao}' cadastrado com {len(jogos_validos)} jogo(s)!")
                    st.rerun()

        if boloes:
            st.markdown("### 📋 Histórico e Rateio dos Bolões")
            for idx_b, bolao in enumerate(boloes):
                lot_b = bolao["loteria"]
                cfg_b = LOTERIAS_CONFIG[lot_b]
                pagantes = [p for p in bolao["participantes"] if p.get("pago")]
                arrecadado = round(bolao["valor_cota"] * len(pagantes), 2)
                premio_b = float(bolao.get("premio_ganho", 0.0))
                rateio_cota = round(premio_b / len(pagantes), 2) if pagantes else 0.0

                titulo_exp = (
                    f"{cfg_b['nome']} — {bolao['nome']} (Concurso #{bolao['concurso']}) | "
                    f"{len(pagantes)}/{len(bolao['participantes'])} pagos | "
                    f"Prêmio: {formatar_brl(premio_b)}"
                )
                with st.expander(titulo_exp, expanded=(idx_b == 0)):
                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Arrecadado", formatar_brl(arrecadado))
                    m2.metric("Prêmio total", formatar_brl(premio_b))
                    m3.metric("Rateio por cota paga", formatar_brl(rateio_cota))
                    m4.metric("Qtd. de volantes", len(bolao["jogos"]))

                    up1, up2 = st.columns([2, 1])
                    novo_premio = up1.number_input(
                        "Atualizar prêmio total ganho (R$)",
                        min_value=0.0,
                        value=premio_b,
                        step=10.0,
                        key=f"premio_input_{bolao['id']}",
                    )
                    if up2.button("💾 Atualizar Prêmio", key=f"btn_premio_{bolao['id']}"):
                        boloes[idx_b]["premio_ganho"] = float(novo_premio)
                        salvar_boloes(boloes)
                        st.rerun()

                    st.markdown("**Participantes e Status das Cotas:**")
                    df_part = pd.DataFrame(
                        [
                            {
                                "Participante": p["nome"],
                                "Status": "✅ Pago" if p.get("pago") else "⏳ Pendente",
                                "Cota": formatar_brl(bolao["valor_cota"]),
                                "A Receber (Rateio)": formatar_brl(rateio_cota) if p.get("pago") else "R$ 0,00",
                            }
                            for p in bolao["participantes"]
                        ]
                    )
                    st.dataframe(df_part, width="stretch", hide_index=True)

                    try:
                        df_lot_b = carregar_dados_com_cache(lot_b, formato_cache="json")
                        linha_conc = df_lot_b[df_lot_b["concurso"] == int(bolao["concurso"])]
                    except Exception:
                        linha_conc = pd.DataFrame()

                    if not linha_conc.empty:
                        dezenas_sort_b = list(linha_conc.iloc[0]["dezenas"])
                        st.success(
                            f"Resultado Oficial #{bolao['concurso']}: `{formatar_dezenas(dezenas_sort_b)}`"
                        )
                        res_b = conferir_no_concurso(
                            jogos=bolao["jogos"],
                            dezenas_sorteadas=dezenas_sort_b,
                            loteria=lot_b,
                        )
                        df_res_b = pd.DataFrame(
                            [
                                {
                                    "Volante": f"Jogo {r['jogo_numero']:02d}",
                                    "Dezenas": formatar_dezenas(r["dezenas"]),
                                    "Acertos": r["quantidade_acertos"],
                                    "Status": f"🏆 {r['faixa']}" if r["premiado"] else "Não premiado",
                                }
                                for r in res_b
                            ]
                        )
                        st.dataframe(df_res_b, width="stretch", hide_index=True)
                    else:
                        st.info(
                            f"Concurso #{bolao['concurso']} ainda não foi sorteado ou não está no cache. "
                            f"Clique em 'Atualizar dados da API' no menu lateral após o sorteio."
                        )

                    if st.button("🗑️ Excluir este bolão", key=f"del_bolao_{bolao['id']}"):
                        boloes.pop(idx_b)
                        salvar_boloes(boloes)
                        st.rerun()


if __name__ == "__main__":
    main()
