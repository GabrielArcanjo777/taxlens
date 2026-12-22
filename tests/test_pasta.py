import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from taxlens import cli
from taxlens.coletores import ErroColeta, ErroDefinitivo
from taxlens.coletores import pasta as mod_pasta
from taxlens.coletores import qrcode as mod
from taxlens.coletores.pasta import pendentes
from taxlens.coletores.qrcode import ColetorQRCode

from .test_cli import Base
from .test_coletor import URL_RJ
from .test_modelos_parser import FIXTURE, html_exemplo


class TestPendentes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_acha_fotos_html_e_links(self):
        (self.pasta / "cupom.jpg").write_bytes(b"foto")
        shutil.copy(FIXTURE, self.pasta / "nota.html")
        (self.pasta / "links.txt").write_text(f"mercado: {URL_RJ}\n\n{URL_RJ}\nhttps://outro.gov.br/x\n",
                                               encoding="utf-8")
        (self.pasta / ".escondido.jpg").write_bytes(b"x")
        (self.pasta / "planilha.xlsx").write_bytes(b"x")
        (self.pasta / "sub").mkdir()
        nomes = [p.nome for p in pendentes(self.pasta, set())]
        self.assertCountEqual(nomes, ["cupom.jpg", "nota.html", "links.txt (link 1)", "links.txt (link 3)"])

    def test_nao_repete_o_que_ja_foi_processado_mesmo_renomeado(self):
        foto = self.pasta / "cupom.jpg"
        foto.write_bytes(b"foto")
        [p] = pendentes(self.pasta, set())
        foto.rename(self.pasta / "outro nome.jpg")
        self.assertEqual(pendentes(self.pasta, {p.id}), [])

    def test_mesmo_link_em_dois_arquivos_conta_uma_vez(self):
        (self.pasta / "a.txt").write_text(URL_RJ, encoding="utf-8")
        (self.pasta / "b.txt").write_text(URL_RJ, encoding="utf-8")
        self.assertEqual(len(pendentes(self.pasta, set())), 1)

    def test_limite_por_vez_nao_esconde_os_novos(self):
        for i in range(3):
            foto = self.pasta / f"{i}.jpg"
            foto.write_bytes(str(i).encode())
            os.utime(foto, (i, i))
        with mock.patch.object(mod_pasta, "MAX_ARQUIVOS", 2):
            primeira = pendentes(self.pasta, set())
            self.assertEqual([p.nome for p in primeira], ["0.jpg", "1.jpg"])
            segunda = pendentes(self.pasta, {p.id for p in primeira})
            self.assertEqual([p.nome for p in segunda], ["2.jpg"])


class TestErroDefinitivo(unittest.TestCase):
    def test_foto_sem_qr_e_link_fora_do_governo_sao_definitivos(self):
        with tempfile.TemporaryDirectory() as d:
            falsa = Path(d) / "x.jpg"
            falsa.write_bytes(b"isso nao e imagem")
            with self.assertRaises(ErroDefinitivo):
                ColetorQRCode().coletar(str(falsa))
        with self.assertRaises(ErroDefinitivo):
            ColetorQRCode().coletar("https://exemplo.com/nota")


class TestSincronizar(Base):
    def setUp(self):
        super().setUp()
        self.pasta = self.dir / "cupons"
        self.pasta.mkdir()

    def test_importa_marca_e_nao_repete(self):
        shutil.copy(FIXTURE, self.pasta / "nota.html")
        (self.pasta / "foto ruim.jpg").write_bytes(b"isso nao e imagem")
        self.assertEqual(self.rodar("sincronizar", str(self.pasta)), 0)
        self.assertIn("SUPERMERCADO EXEMPLO LTDA", self.texto)
        self.assertIn("1 nota nova de 2 arquivos", self.texto)
        self.assertIn("foto ruim.jpg", self.texto)  # avisa da foto sem QR

        self.saida.truncate(0)
        self.saida.seek(0)
        self.assertEqual(self.rodar("sincronizar"), 0)  # lembra da pasta
        self.assertIn("nada novo", self.texto)

    def test_erro_de_rede_tenta_de_novo(self):
        (self.pasta / "links.txt").write_text(URL_RJ, encoding="utf-8")
        with mock.patch.object(mod, "baixar_pagina", side_effect=ErroColeta("SEFAZ fora do ar")):
            self.rodar("sincronizar", str(self.pasta))
        self.assertIn("tento de novo na próxima", self.texto)
        with mock.patch.object(mod, "baixar_pagina", return_value=html_exemplo()):
            self.rodar("sincronizar")
        self.assertIn("1 nota nova de 1 arquivo", self.texto)

    def test_arquivo_preso_nao_derruba_os_outros(self):
        (self.pasta / "preso.jpg").write_bytes(b"foto")
        (self.pasta / "preso.txt").write_text(URL_RJ, encoding="utf-8")
        shutil.copy(FIXTURE, self.pasta / "nota.html")
        original = Path.open

        def abrir(caminho, *a, **kw):
            if "preso" in str(caminho):
                raise PermissionError(13, "em uso")
            return original(caminho, *a, **kw)

        with mock.patch.object(Path, "open", abrir):
            self.assertEqual(self.rodar("sincronizar", str(self.pasta)), 0)
        self.assertIn("1 nota nova", self.texto)
        for nome in ("preso.jpg", "preso.txt"):
            self.assertRegex(self.texto, rf"{nome}: não consegui ler .*(\n.*)?tento de novo")

    def test_sem_nada_configurado_explica(self):
        padrao = self.dir / "home" / "TaxLens" / "cupons"
        with mock.patch.object(cli, "PASTA_PADRAO", padrao):
            self.assertEqual(self.rodar("sincronizar"), 0)
        self.assertFalse(padrao.exists())  # não cria pasta sem você pedir
        self.assertIn("banco conectar", self.texto)

    def test_usa_pasta_padrao_se_existir(self):
        padrao = self.dir / "home" / "TaxLens" / "cupons"
        padrao.mkdir(parents=True)
        shutil.copy(FIXTURE, padrao / "nota.html")
        with mock.patch.object(cli, "PASTA_PADRAO", padrao):
            self.assertEqual(self.rodar("sincronizar"), 0)
        self.assertIn("1 nota nova", self.texto)

    def test_pasta_inexistente(self):
        self.assertEqual(self.rodar("sincronizar", str(self.dir / "nao existe")), 2)
        self.assertIn("não existe", self.texto)

    def test_nome_de_arquivo_com_markup(self):
        (self.pasta / "[bold red]x.jpg").write_bytes(b"nao e imagem")
        self.rodar("sincronizar", str(self.pasta))
        self.assertIn("[bold red]x.jpg", self.texto)


if __name__ == "__main__":
    unittest.main()
