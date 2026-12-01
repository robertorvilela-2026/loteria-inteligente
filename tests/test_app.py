"""Testes automatizados da interface Streamlit com AppTest."""

from __future__ import annotations

import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


class TestStreamlitApp(unittest.TestCase):
    def test_carregamento_inicial_e_geracao_com_volante_e_fechamento(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self.assertFalse(at.exception, msg=f"Erro no carregamento inicial: {at.exception}")

        # Verifica abas principais
        labels_abas = [t.label for t in at.tabs]
        self.assertIn("🎯 Gerador de Jogos", labels_abas)
        self.assertIn("📊 Quentes & Atrasados", labels_abas)
        self.assertIn("🧮 Fechamentos", labels_abas)
        self.assertIn("✅ Conferidor", labels_abas)

        # Verifica cálculo de custo dinâmico antes da geração (5 jogos x R$ 6,00 = R$ 30,00)
        valores_metricas = [m.value for m in at.metric]
        self.assertIn("R$ 6,00", valores_metricas)
        self.assertIn("R$ 30,00", valores_metricas)

        # Gera jogos na Mega-Sena
        btn_gerar = [b for b in at.button if "Gerar Jogos" in b.label][0]
        at = btn_gerar.click().run()
        self.assertFalse(at.exception, msg=f"Erro ao gerar jogos: {at.exception}")

        # Alterna para o Volante Visual (6x10)
        radio_vol = [r for r in at.radio if r.key == "modo_view_megasena"][0]
        at = radio_vol.set_value("Volante Visual (6x10)").run()
        self.assertFalse(at.exception, msg=f"Erro ao exibir volante visual: {at.exception}")
        self.assertTrue(
            any("volante-grid" in md.value for md in at.markdown),
            msg="Volante visual HTML não foi renderizado.",
        )

        # Gera Fechamento Matemático na Mega-Sena
        btn_fech = [b for b in at.button if "Gerar Fechamento" in b.label][0]
        at = btn_fech.click().run()
        self.assertFalse(at.exception, msg=f"Erro ao gerar fechamento: {at.exception}")

    def test_quina_completa_gerador_volante_fechamento_conferidor(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self.assertFalse(at.exception)

        # Seleciona Quina na barra lateral
        sel_loteria = at.sidebar.selectbox[0]
        at = sel_loteria.set_value("quina").run()
        self.assertFalse(at.exception, msg=f"Erro ao selecionar Quina: {at.exception}")

        # Custo oficial da Quina (5 jogos x R$ 3,00 = R$ 15,00)
        valores_metricas = [m.value for m in at.metric]
        self.assertIn("R$ 3,00", valores_metricas)
        self.assertIn("R$ 15,00", valores_metricas)

        # Gera jogos na Quina e ativa Volante Visual (8x10)
        btn_gerar = [b for b in at.button if "Gerar Jogos" in b.label][0]
        at = btn_gerar.click().run()
        self.assertFalse(at.exception, msg=f"Erro ao gerar jogos da Quina: {at.exception}")

        radio_vol = [r for r in at.radio if r.key == "modo_view_quina"][0]
        at = radio_vol.set_value("Volante Visual (8x10)").run()
        self.assertFalse(at.exception, msg=f"Erro no volante 8x10 da Quina: {at.exception}")
        self.assertTrue(any("repeat(10," in md.value for md in at.markdown))

        # Gera Fechamento na Quina
        btn_fech = [b for b in at.button if "Gerar Fechamento" in b.label][0]
        at = btn_fech.click().run()
        self.assertFalse(at.exception, msg=f"Erro ao gerar fechamento da Quina: {at.exception}")

        # Testa o Conferidor da Quina
        at.text_area[0].set_value("02 - 31 - 33 - 35 - 76").run()
        btn_conf = [b for b in at.button if "Conferir no Último Concurso" in b.label][0]
        at = btn_conf.click().run()
        self.assertFalse(at.exception, msg=f"Erro no conferidor da Quina: {at.exception}")

    def test_lotofacil_fechamento_e_volante_5x5(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=30).run()
        sel_loteria = at.sidebar.selectbox[0]
        at = sel_loteria.set_value("lotofacil").run()
        self.assertFalse(at.exception, msg=f"Erro ao selecionar Lotofácil: {at.exception}")

        # Custo oficial da Lotofácil (5 jogos x R$ 3,50 = R$ 17,50)
        valores_metricas = [m.value for m in at.metric]
        self.assertIn("R$ 3,50", valores_metricas)
        self.assertIn("R$ 17,50", valores_metricas)

        btn_gerar = [b for b in at.button if "Gerar Jogos" in b.label][0]
        at = btn_gerar.click().run()
        self.assertFalse(at.exception)

        radio_vol = [r for r in at.radio if r.key == "modo_view_lotofacil"][0]
        at = radio_vol.set_value("Volante Visual (5x5)").run()
        self.assertFalse(at.exception)
        self.assertTrue(any("repeat(5," in md.value for md in at.markdown))

        btn_fech = [b for b in at.button if "Gerar Fechamento" in b.label][0]
        at = btn_fech.click().run()
        self.assertFalse(at.exception, msg=f"Erro no fechamento da Lotofácil: {at.exception}")


if __name__ == "__main__":
    unittest.main()
