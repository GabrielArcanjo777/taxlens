import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from taxlens import ui
from taxlens.analise import ALIQUOTAS_PADRAO

RAIZ = Path(__file__).resolve().parents[1]


def carregar(caminho):
    spec = importlib.util.spec_from_file_location(Path(caminho).stem, RAIZ / caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class TestTerminalDaPagina(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.addCleanup(setattr, ui, "console", ui.console)
        self.pasta = Path(pasta.name)
        self.terminal = carregar("web/terminal/ponte.py").Terminal(pasta.name)
        self.addCleanup(self.terminal.app.repo.fechar)

    def rodar(self, linha):
        return json.loads(self.terminal.rodar(linha, 100))

    def test_resumo_mostra_os_dados_de_exemplo(self):
        self.assertIn("total pago em impostos", self.rodar("resumo")["html"])

    def test_texto_digitado_sai_escapado(self):
        html = self.rodar("<img src=x>")["html"]
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)

    def test_nada_que_dependa_de_rede_ou_dado_real_roda(self):
        with mock.patch("taxlens.cli.App.executar") as executar:
            for linha in ("banco conectar", "sincronizar", "importar nota.png", "https://exemplo.com/nfce"):
                self.assertIn("dados de exemplo", self.rodar(linha)["html"])
        executar.assert_not_called()

    def test_exportar_vira_download(self):
        destino = self.pasta / "minhas.csv"
        [arquivo] = self.rodar(f"exportar --arquivo '{destino}'")["arquivos"]
        self.assertEqual(arquivo["nome"], "minhas.csv")
        self.assertIn(";", arquivo["texto"])
        self.assertFalse(destino.exists())

    def test_sair_nao_fecha_a_pagina(self):
        self.assertIn("recarregue", self.rodar("sair")["html"])
        self.assertIn("raio-x", self.rodar("resumo")["html"])


class TestMontarSite(unittest.TestCase):
    def test_zip_abre_sozinho_e_sem_nada_alem_do_codigo(self):
        with tempfile.TemporaryDirectory() as pasta:
            site = carregar("scripts/montar_site.py").montar(Path(pasta) / "site")
            pagamento = ("pagamento/index.html", "pagamento/pagamento.js", "trabalho.js", "numeros.js")
            for nome in ("index.html", ".nojekyll", *pagamento):
                self.assertTrue((site / nome).exists(), nome)
            aliquotas = json.loads((site / "aliquotas.json").read_text(encoding="utf-8"))
            self.assertEqual(aliquotas["mercado"], float(ALIQUOTAS_PADRAO["mercado"]))
            with zipfile.ZipFile(site / "terminal" / "taxlens.zip") as pacote:
                nomes = pacote.namelist()
        self.assertIn("taxlens/cli.py", nomes)
        self.assertIn("rich/console.py", nomes)
        self.assertFalse([n for n in nomes if n.endswith((".db", ".csv", ".env")) or n.startswith("tests/")])
