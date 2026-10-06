import csv
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from rich.console import Console

from taxlens import cli, segredos, ui
from taxlens.banco import Repositorio

from .test_modelos_parser import FIXTURE


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "t.db"
        self.saida = io.StringIO()
        self.console_original = ui.console
        ui.console = Console(file=self.saida, width=120, color_system=None, force_terminal=False)
        # cofre de credenciais falso: os testes nunca tocam no cofre real do sistema
        self.cofre = {}
        for nome, func in (("obter", lambda: self.cofre.get("pluggy")),
                           ("salvar", lambda i, sec: self.cofre.__setitem__("pluggy", (i, sec))),
                           ("apagar", lambda: self.cofre.pop("pluggy", None))):
            patch = mock.patch.object(segredos, nome, func)
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        ui.console = self.console_original
        self.tmp.cleanup()

    def rodar(self, *args) -> int:
        return cli.main(["--db", str(self.db), *args])

    @property
    def texto(self) -> str:
        return self.saida.getvalue()


class TestComandos(Base):
    def test_importar_e_resumo(self):
        self.assertEqual(self.rodar("importar", str(FIXTURE)), 0)
        self.assertIn("SUPERMERCADO EXEMPLO LTDA", self.texto)
        self.assertEqual(self.rodar("importar", str(FIXTURE)), 0)
        self.assertIn("já estava importada", self.texto)
        self.assertEqual(self.rodar("contracheque", "2026-09", "--bruto", "2.800", "--inss", "229,41"), 0)
        self.assertIn("R$ 2.800,00", self.texto)
        self.assertEqual(self.rodar("resumo", "2026"), 0)
        self.assertIn("R$ 242,83", self.texto)  # 13,42 + 229,41

    def test_contracheque_invalido(self):
        self.assertEqual(self.rodar("contracheque", "setembro", "--bruto", "1"), 2)
        self.assertEqual(self.rodar("contracheque", "2026-09", "--bruto", "0"), 2)
        self.assertEqual(self.rodar("contracheque", "2026-09", "--bruto", "100", "--inss", "-5"), 2)
        self.assertEqual(self.rodar("contracheque", "2026-09", "--bruto", "100", "--inss", "200"), 2)
        self.assertEqual(self.rodar("contracheque", "1800-01", "--bruto", "100"), 2)

    def test_exportar_csv(self):
        self.rodar("importar", str(FIXTURE))
        destino = self.dir / "saida.csv"
        self.assertEqual(self.rodar("exportar", "2026", "--arquivo", str(destino)), 0)
        with destino.open(encoding="utf-8-sig") as f:
            linhas = list(csv.reader(f, delimiter=";"))
        self.assertEqual(linhas[0][0], "data")
        self.assertEqual(linhas[1][4:6], ["55,87", "13,42"])
        # não sobrescreve sem --forcar
        self.assertEqual(self.rodar("exportar", "2026", "--arquivo", str(destino)), 2)
        self.assertEqual(self.rodar("exportar", "2026", "--arquivo", str(destino), "--forcar"), 0)
        self.assertEqual(self.rodar("exportar", "2026", "--arquivo", str(self.dir / "x.exe")), 2)

    def test_csv_sem_injecao_de_formula(self):
        self.assertEqual(cli._celula_csv("=HYPERLINK(\"x\")"), "'=HYPERLINK(\"x\")")
        self.assertEqual(cli._celula_csv("+1"), "'+1")
        self.assertEqual(cli._celula_csv("LOJA"), "LOJA")

    def test_categoria_e_remover(self):
        self.rodar("importar", str(FIXTURE))
        self.assertEqual(self.rodar("categoria", "12.345.678/0001-90", "casa"), 0)
        self.assertEqual(self.rodar("categoria", "123", "casa"), 2)
        self.assertEqual(self.rodar("categoria", "12345678000190", "lazer"), 2)
        self.assertIn("categoria inválida", self.texto)
        repo = Repositorio(self.db)
        self.assertEqual(repo.categorias_manuais(), {"12345678000190": "casa"})
        chave = repo.notas_do_ano(2026)[0].chave
        repo.fechar()
        self.assertEqual(self.rodar("remover", chave), 0)
        self.assertIn("nota removida", self.texto)

    def test_versao(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(self.rodar("--version"), 0)
        self.assertIn("taxlens 0.", out.getvalue() + self.texto)
        self.assertNotIn("✘", self.texto)

    def test_comando_desconhecido(self):
        self.assertEqual(self.rodar("foo"), 2)
        self.assertIn("comando desconhecido: foo", self.texto)


class TestShell(Base):
    def test_sessao_interativa(self):
        entradas = iter(["﻿ajuda", f'importar "{FIXTURE}"', "notas 2026", "foo", 'importar "aberto',
                         "resumo 2026", "sair"])
        with mock.patch("builtins.input", lambda *a: next(entradas)), \
             mock.patch.object(cli, "_configurar_readline", return_value=False), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(self.rodar(), 0)
        t = self.texto
        self.assertIn("contracheque", t)               # ajuda
        self.assertIn("exportar [ano] [--arquivo x.csv]", t)
        self.assertIn("nota importada", t)
        self.assertIn("notas de 2026", t)
        self.assertIn("comando desconhecido", t)
        self.assertIn("não entendi o comando", t)
        self.assertIn("raio-x 2026", t)

    def test_colar_link_ou_arrastar_arquivo_importa(self):
        entradas = iter([f'"{FIXTURE}"', "sair"])  # arrastar o arquivo cola o caminho entre aspas
        with mock.patch("builtins.input", lambda *a: next(entradas)), \
             mock.patch.object(cli, "_configurar_readline", return_value=False), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(self.rodar(), 0)
        self.assertIn("nota importada", self.texto)
        self.assertIn("SUPERMERCADO EXEMPLO LTDA", self.texto)

    def test_entrada_direta(self):
        url = "https://consultadfe.fazenda.rj.gov.br/consultaNFCe/QRCode?p=3326|2|1|1|ABC"
        self.assertEqual(cli.entrada_direta(url), url)
        self.assertEqual(cli.entrada_direta(f"'{FIXTURE}'"), str(FIXTURE))
        self.assertIsNone(cli.entrada_direta("resumo 2026"))
        self.assertIsNone(cli.entrada_direta("arquivo_que_nao_existe.jpg"))

    def test_ctrl_d_sai(self):
        with mock.patch("builtins.input", side_effect=EOFError), \
             mock.patch.object(cli, "_configurar_readline", return_value=False), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(self.rodar(), 0)

    def test_demo(self):
        with mock.patch.dict(os.environ, {"TAXLENS_DB": str(self.dir / "x" / "real.db")}):
            self.assertEqual(cli.main(["--demo", "resumo"]), 0)
        self.assertTrue((self.dir / "x" / "demo.db").exists())
        self.assertFalse((self.dir / "x" / "real.db").exists())  # demo nunca mexe no banco real


class TestDividirLinha(unittest.TestCase):
    def test_caminho_windows(self):
        with mock.patch.object(cli, "WINDOWS", True):
            self.assertEqual(cli.dividir_linha(r'importar C:\Users\fulano\cupom.jpg'),
                             ["importar", r"C:\Users\fulano\cupom.jpg"])
            self.assertEqual(cli.dividir_linha(r'importar "C:\Meus Docs\a b.jpg"'),
                             ["importar", r"C:\Meus Docs\a b.jpg"])

    def test_posix(self):
        with mock.patch.object(cli, "WINDOWS", False):
            self.assertEqual(cli.dividir_linha("importar 'a b.jpg'"), ["importar", "a b.jpg"])


class TestUISegura(Base):
    def test_markup_no_nome_da_loja_nao_e_interpretado(self):
        from datetime import datetime
        from decimal import Decimal

        from taxlens.modelos import Nota
        n = Nota("1" * 44, "1" * 14, "[bold red]LOJA[/] [link=http://x]y", datetime(2026, 1, 1),
                 Decimal("10"), Decimal("1"))
        ui.mostrar_nota(n, "outros")
        ui.erro("[red]falso[/]")
        self.assertIn("[bold red]LOJA[/]", self.texto)
        self.assertIn("[red]falso[/]", self.texto)

    def test_banner_compacto_em_terminal_estreito(self):
        ui.banner()
        self.assertIn("████", self.texto)
        ui.console = Console(file=self.saida, width=40, color_system=None, force_terminal=False)
        self.saida.truncate(0)
        ui.banner()
        self.assertNotIn("████", self.texto)
        self.assertIn("T A X L E N S", self.texto)

    def test_formatos(self):
        from decimal import Decimal
        self.assertEqual(ui.brl(Decimal("1234567.891")), "R$ 1.234.567,89")
        self.assertEqual(ui.brl(Decimal("-5")), "-R$ 5,00")
        self.assertEqual(ui.pct(Decimal("25.04")), "25,0%")


if __name__ == "__main__":
    unittest.main()
