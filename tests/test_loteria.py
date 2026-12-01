"""Testes unitários para estatistica.py e gerador.py com dados reais em cache."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import pandas as pd

from dados import (
    LOTERIAS_CONFIG,
    calcular_custo_total,
    carregar_dados,
    formatar_brl,
    obter_preco_aposta,
)
from estatistica import (
    calcular_atraso,
    calcular_frequencia,
    calcular_limites_curva_normal,
    calcular_repeticoes_anterior,
    contar_primos,
    eh_primo,
    maior_sequencia_consecutiva,
)
from gerador import (
    ESTRATEGIAS_DISPONIVEIS,
    FiltrosCurvaNormal,
    conferir_no_concurso,
    extrair_combinacoes_sorteadas,
    gerar_fechamento,
    gerar_jogo,
    gerar_multiplos_jogos,
    interpretar_jogos_texto,
    obter_filtros_historicos,
    validar_jogo_filtros,
    verificar_cobertura_fechamento,
)


class TestEstatisticaDadosReais(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df_mega = carregar_dados("megasena")
        cls.df_loto = carregar_dados("lotofacil")

    def test_frequencia_historica_completa(self) -> None:
        for loteria, df in [("megasena", self.df_mega), ("lotofacil", self.df_loto)]:
            cfg = LOTERIAS_CONFIG[loteria]
            freq = calcular_frequencia(df, loteria)
            self.assertEqual(len(freq), cfg["max_numero"])
            self.assertEqual(
                int(freq["frequencia"].sum()),
                len(df) * cfg["dezenas_padrao"],
            )
            self.assertTrue((freq["frequencia"] > 0).all())

    def test_atraso_ultimo_sorteio_eh_zero(self) -> None:
        for loteria, df in [("megasena", self.df_mega), ("lotofacil", self.df_loto)]:
            atraso = calcular_atraso(df, loteria)
            ultimas_dezenas = set(df.iloc[-1]["dezenas"])
            atraso_ultimas = atraso[atraso["dezena"].isin(ultimas_dezenas)]["atraso"]
            self.assertTrue((atraso_ultimas == 0).all())
            self.assertTrue((atraso["atraso"] >= 0).all())

    def test_repeticoes_concurso_anterior_sintetico(self) -> None:
        df_sint = pd.DataFrame(
            [
                {"concurso": 1, "data": "01/01/2025", "dezenas": [1, 2, 3, 4, 5, 6]},
                {"concurso": 2, "data": "04/01/2025", "dezenas": [1, 2, 10, 20, 30, 40]},  # 2 rep
                {"concurso": 3, "data": "08/01/2025", "dezenas": [1, 10, 20, 30, 50, 60]},  # 4 rep
            ]
        )
        rep = calcular_repeticoes_anterior(df_sint)
        self.assertAlmostEqual(rep["media"], 3.0)
        self.assertEqual(rep["minimo"], 2)
        self.assertEqual(rep["maximo"], 4)

    def test_repeticoes_concurso_anterior_dados_reais(self) -> None:
        rep_mega = calcular_repeticoes_anterior(self.df_mega)
        rep_loto = calcular_repeticoes_anterior(self.df_loto)
        # Na Mega-Sena a média teórica é ~0.6; na Lotofácil é ~9.0
        self.assertGreater(rep_mega["media"], 0.3)
        self.assertLess(rep_mega["media"], 1.2)
        self.assertGreater(rep_loto["media"], 8.0)
        self.assertLess(rep_loto["media"], 10.0)

    def test_auxiliares_primos_e_sequencias(self) -> None:
        self.assertTrue(eh_primo(2))
        self.assertTrue(eh_primo(59))
        self.assertFalse(eh_primo(1))
        self.assertFalse(eh_primo(49))
        self.assertEqual(contar_primos([1, 2, 3, 4, 5, 6]), 3)
        self.assertEqual(maior_sequencia_consecutiva([2, 3, 4, 10, 20, 21]), 3)
        self.assertEqual(maior_sequencia_consecutiva([5, 12, 25, 38, 44, 59]), 1)

    def test_limites_curva_normal_consistentes(self) -> None:
        for loteria, df in [("megasena", self.df_mega), ("lotofacil", self.df_loto)]:
            lim = calcular_limites_curva_normal(df, loteria)
            self.assertLessEqual(lim["pares_min"], lim["pares_max"])
            self.assertLessEqual(lim["soma_min"], lim["soma_max"])
            self.assertLessEqual(lim["primos_min"], lim["primos_max"])
            self.assertGreaterEqual(lim["max_sequencia_consecutiva"], 2)


class TestGeradorFiltrosETrava(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df_mega = carregar_dados("megasena")
        cls.df_loto = carregar_dados("lotofacil")
        cls.sorteadas_mega = extrair_combinacoes_sorteadas(cls.df_mega)
        cls.sorteadas_loto = extrair_combinacoes_sorteadas(cls.df_loto)

    def _assert_jogo_respeita_filtros(
        self,
        jogo: list[int],
        loteria: str,
        qtd_esperada: int,
        filtros: FiltrosCurvaNormal,
        sorteadas: set[tuple[int, ...]],
    ) -> None:
        cfg = LOTERIAS_CONFIG[loteria]
        self.assertEqual(len(jogo), qtd_esperada)
        self.assertEqual(jogo, sorted(set(jogo)))
        self.assertGreaterEqual(jogo[0], cfg["min_numero"])
        self.assertLessEqual(jogo[-1], cfg["max_numero"])

        # Valida individualmente cada filtro exigido
        pares = sum(1 for n in jogo if n % 2 == 0)
        self.assertGreaterEqual(pares, filtros.pares_min)
        self.assertLessEqual(pares, filtros.pares_max)

        soma = sum(jogo)
        self.assertGreaterEqual(soma, filtros.soma_min)
        self.assertLessEqual(soma, filtros.soma_max)

        primos = contar_primos(jogo)
        self.assertGreaterEqual(primos, filtros.primos_min)
        self.assertLessEqual(primos, filtros.primos_max)

        seq = maior_sequencia_consecutiva(jogo)
        self.assertLessEqual(seq, filtros.max_sequencia_consecutiva)

        # Trava contra combinação já sorteada no passado
        self.assertNotIn(tuple(jogo), sorteadas)

        valido, motivos = validar_jogo_filtros(jogo, filtros, sorteadas)
        self.assertTrue(valido, msg=f"Jogo inválido {jogo}: {motivos}")

    def test_megasena_todos_jogos_respeitam_filtros_em_todas_estrategias(self) -> None:
        filtros = obter_filtros_historicos(self.df_mega, "megasena")
        for estrategia in ESTRATEGIAS_DISPONIVEIS:
            jogos = gerar_multiplos_jogos(
                loteria="megasena",
                quantidade_jogos=20,
                estrategia=estrategia,
                df=self.df_mega,
                filtros=filtros,
                seed=123,
            )
            self.assertEqual(len(jogos), 20)
            self.assertEqual(len({tuple(j) for j in jogos}), 20)
            for jogo in jogos:
                self._assert_jogo_respeita_filtros(
                    jogo, "megasena", 6, filtros, self.sorteadas_mega
                )

    def test_lotofacil_todos_jogos_respeitam_filtros_em_todas_estrategias(self) -> None:
        filtros = obter_filtros_historicos(self.df_loto, "lotofacil")
        for estrategia in ESTRATEGIAS_DISPONIVEIS:
            jogos = gerar_multiplos_jogos(
                loteria="lotofacil",
                quantidade_jogos=20,
                estrategia=estrategia,
                df=self.df_loto,
                filtros=filtros,
                seed=456,
            )
            self.assertEqual(len(jogos), 20)
            self.assertEqual(len({tuple(j) for j in jogos}), 20)
            for jogo in jogos:
                self._assert_jogo_respeita_filtros(
                    jogo, "lotofacil", 15, filtros, self.sorteadas_loto
                )

    def test_jogos_com_mais_dezenas_respeitam_filtros_escalados(self) -> None:
        for loteria, df, qtd, sorteadas in [
            ("megasena", self.df_mega, 7, self.sorteadas_mega),
            ("lotofacil", self.df_loto, 16, self.sorteadas_loto),
        ]:
            filtros = obter_filtros_historicos(df, loteria, quantidade_dezenas=qtd)
            jogos = gerar_multiplos_jogos(
                loteria=loteria,
                quantidade_jogos=10,
                estrategia="equilibrado",
                df=df,
                quantidade_dezenas=qtd,
                filtros=filtros,
                seed=789,
            )
            for jogo in jogos:
                self._assert_jogo_respeita_filtros(jogo, loteria, qtd, filtros, sorteadas)

    def test_validar_jogo_rejeita_cada_violacao(self) -> None:
        filtros = FiltrosCurvaNormal(
            pares_min=2,
            pares_max=4,
            soma_min=140,
            soma_max=220,
            primos_min=1,
            primos_max=3,
            max_sequencia_consecutiva=2,
        )
        jogo_ja_sorteado = [10, 17, 24, 31, 46, 52]  # 4P, soma=180, 2 primos (17,31), seq=1
        sorteadas = {tuple(jogo_ja_sorteado)}

        # 1. Trava histórica rejeita combinação já sorteada
        ok, motivos = validar_jogo_filtros(jogo_ja_sorteado, filtros, sorteadas)
        self.assertFalse(ok)
        self.assertTrue(any("já sorteada" in m for m in motivos))

        # 2. Desequilíbrio pares/ímpares (6 pares)
        ok, motivos = validar_jogo_filtros([10, 20, 30, 36, 40, 44], filtros, set())
        self.assertFalse(ok)
        self.assertTrue(any("Pares" in m for m in motivos))

        # 3. Soma fora da faixa (muito baixa)
        ok, motivos = validar_jogo_filtros([1, 2, 4, 7, 10, 13], filtros, set())
        self.assertFalse(ok)
        self.assertTrue(any("Soma" in m for m in motivos))

        # 4. Primos fora da faixa (0 primos)
        ok, motivos = validar_jogo_filtros([10, 15, 24, 33, 46, 52], filtros, set())
        self.assertFalse(ok)
        self.assertTrue(any("Primos" in m for m in motivos))

        # 5. Sequência consecutiva longa (29, 30, 31 -> tamanho 3 > 2)
        ok, motivos = validar_jogo_filtros([10, 29, 30, 31, 36, 44], filtros, set())
        self.assertFalse(ok)
        self.assertTrue(any("Sequência" in m for m in motivos))

    def test_trava_impede_gerador_de_retornar_combinacao_ja_sorteada(self) -> None:
        # Simula sorteio em que a 1ª candidatura é exatamente uma combinação já sorteada
        combinacao_passada = list(self.df_mega.iloc[0]["dezenas"])
        combinacao_inedita = [10, 17, 24, 31, 46, 52]
        self.assertNotIn(tuple(combinacao_inedita), self.sorteadas_mega)

        filtros_amplos = FiltrosCurvaNormal(
            pares_min=0,
            pares_max=6,
            soma_min=21,
            soma_max=345,
            primos_min=0,
            primos_max=6,
            max_sequencia_consecutiva=6,
        )

        with patch("gerador.random.Random.sample", side_effect=[combinacao_passada, combinacao_inedita]):
            jogo = gerar_jogo(
                loteria="megasena",
                estrategia="aleatorio",
                df=self.df_mega,
                filtros=filtros_amplos,
                aplicar_filtros=True,
                bloquear_sorteados=True,
            )

        self.assertEqual(jogo, combinacao_inedita)
        self.assertNotEqual(jogo, combinacao_passada)

    def test_dezenas_fixas_e_excluidas(self) -> None:
        fixas = [10, 23]
        excluidas = [1, 2, 3, 60]
        filtros = obter_filtros_historicos(self.df_mega, "megasena")
        jogos = gerar_multiplos_jogos(
            loteria="megasena",
            quantidade_jogos=10,
            estrategia="equilibrado",
            df=self.df_mega,
            filtros=filtros,
            dezenas_fixas=fixas,
            dezenas_excluidas=excluidas,
            seed=99,
        )
        for jogo in jogos:
            self._assert_jogo_respeita_filtros(jogo, "megasena", 6, filtros, self.sorteadas_mega)
            for f in fixas:
                self.assertIn(f, jogo)
            for e in excluidas:
                self.assertNotIn(e, jogo)

        with self.assertRaises(ValueError):
            gerar_jogo("megasena", df=self.df_mega, dezenas_fixas=[10], dezenas_excluidas=[10])

    def test_interpretar_jogos_texto_e_conferir_no_concurso(self) -> None:
        texto = (
            "# Jogos gerados - Mega-Sena\n"
            "Jogo 01: 03 - 29 - 30 - 39 - 44 - 51\n"
            "1, 03 - 10 - 29 - 30 - 39 - 60\n"
            "01 02 04 05 06 07\n"
        )
        jogos = interpretar_jogos_texto(texto, "megasena")
        self.assertEqual(len(jogos), 3)
        self.assertEqual(jogos[0], [3, 29, 30, 39, 44, 51])

        sorteio = [3, 29, 30, 39, 44, 51]
        c_sena = conferir_no_concurso(jogos[0], sorteio, "megasena")
        self.assertEqual(c_sena["acertos"], 6)
        self.assertTrue(c_sena["premiado"])
        self.assertEqual(c_sena["status"], "Sena")

        c_quadra = conferir_no_concurso(jogos[1], sorteio, "megasena")
        self.assertEqual(c_quadra["acertos"], 4)
        self.assertTrue(c_quadra["premiado"])
        self.assertEqual(c_quadra["status"], "Quadra")

    def test_quina_estatistica_e_gerador(self) -> None:
        df_quina = carregar_dados("quina")
        sorteadas_quina = extrair_combinacoes_sorteadas(df_quina)
        freq = calcular_frequencia(df_quina, "quina")
        self.assertEqual(len(freq), 80)

        filtros = obter_filtros_historicos(df_quina, "quina")
        jogos = gerar_multiplos_jogos(
            loteria="quina",
            quantidade_jogos=15,
            estrategia="equilibrado",
            df=df_quina,
            filtros=filtros,
            seed=2026,
        )
        for jogo in jogos:
            self._assert_jogo_respeita_filtros(jogo, "quina", 5, filtros, sorteadas_quina)

        ultimo = list(df_quina.iloc[-1]["dezenas"])
        conf_quina = conferir_no_concurso(ultimo, ultimo, "quina")
        self.assertEqual(conf_quina["acertos"], 5)
        self.assertEqual(conf_quina["status"], "Quina")

    def test_tabela_custos_oficiais(self) -> None:
        self.assertEqual(obter_preco_aposta("megasena", 6), 6.00)
        self.assertEqual(obter_preco_aposta("megasena", 7), 42.00)
        self.assertEqual(obter_preco_aposta("lotofacil", 15), 3.50)
        self.assertEqual(obter_preco_aposta("lotofacil", 16), 56.00)
        self.assertEqual(obter_preco_aposta("quina", 5), 3.00)
        self.assertEqual(obter_preco_aposta("quina", 6), 18.00)

        custo = calcular_custo_total("megasena", 5, 6)
        self.assertEqual(custo["custo_total"], 30.00)
        self.assertEqual(formatar_brl(1234.5), "R$ 1.234,50")

    def test_fechamentos_greedy_covering_100_porcento_cobertura(self) -> None:
        # Mega-Sena: 9 dezenas garantindo Quadra (4 acertos)
        pool_mega = [5, 10, 15, 22, 29, 34, 41, 50, 58]
        res_mega = gerar_fechamento(pool_mega, "megasena", garantia=4)
        self.assertTrue(verificar_cobertura_fechamento(res_mega["jogos"], pool_mega, 4))
        self.assertLess(res_mega["total_jogos"], 84)  # C(9,6) = 84
        self.assertGreater(res_mega["economia"], 0)

        # Lotofácil: 17 dezenas garantindo 14 pontos
        pool_loto = list(range(1, 18))
        res_loto = gerar_fechamento(pool_loto, "lotofacil", garantia=14)
        self.assertTrue(verificar_cobertura_fechamento(res_loto["jogos"], pool_loto, 14))
        self.assertLess(res_loto["total_jogos"], 136)  # C(17,15) = 136
        self.assertGreater(res_loto["economia"], 0)

        # Quina: 9 dezenas garantindo Terno (3 acertos)
        pool_quina = [2, 11, 19, 27, 35, 44, 58, 66, 79]
        res_quina = gerar_fechamento(pool_quina, "quina", garantia=3)
        self.assertTrue(verificar_cobertura_fechamento(res_quina["jogos"], pool_quina, 3))
        self.assertLess(res_quina["total_jogos"], 126)  # C(9,5) = 126
        self.assertGreater(res_quina["economia"], 0)


if __name__ == "__main__":
    unittest.main()
