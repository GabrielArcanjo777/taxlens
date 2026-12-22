import io
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import requests

from taxlens.coletores import ColetorQRCode, ErroColeta
from taxlens.coletores import qrcode as mod
from taxlens.coletores.qrcode import baixar_pagina, chave_da_url, url_permitida

from .test_modelos_parser import CHAVE, FIXTURE, html_exemplo

URL_RJ = f"https://consultadfe.fazenda.rj.gov.br/consultaNFCe/QRCode?p={CHAVE}|2|1|1|ABCDEF"


class RespostaFalsa:
    def __init__(self, status=200, corpo=b"", location=None):
        self.status_code = status
        self.headers = {"Location": location} if location else {}
        self.is_redirect = location is not None
        self._corpo = corpo
        self.encoding = "utf-8"
        self.apparent_encoding = "utf-8"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, tamanho):
        for i in range(0, len(self._corpo), tamanho):
            yield self._corpo[i:i + tamanho]


class TestUrlPermitida(unittest.TestCase):
    def test_sefaz_ok(self):
        self.assertTrue(url_permitida(URL_RJ))
        self.assertTrue(url_permitida("http://www4.fazenda.rj.gov.br/consultaNFCe/QRCode?p=1"))

    def test_bloqueios(self):
        for url in (
            "https://evil.com/?p=1",
            "https://gov.br.evil.com/",
            "https://evil.com/fazenda.rj.gov.br",
            "https://127.0.0.1/",
            "https://169.254.169.254/latest/meta-data/",
            "file:///etc/passwd",
            "ftp://fazenda.rj.gov.br/",
            "https://user:senha@fazenda.rj.gov.br/",
            "https://fazenda.rj.gov.br:8080/",
            "https://fazenda.rj.gov.br\\@evil.com/",
            "javascript:alert(1)",
            "https://fazenda.rj.gov.br:99999/",
        ):
            self.assertFalse(url_permitida(url), url)


class TestBaixarPagina(unittest.TestCase):
    def _sessao(self, *respostas):
        sessao = mock.MagicMock()
        sessao.headers = {}
        sessao.get.side_effect = list(respostas)
        return mock.patch("requests.Session", return_value=sessao)

    def test_baixa_e_decodifica(self):
        with self._sessao(RespostaFalsa(corpo="olá".encode())):
            self.assertEqual(baixar_pagina(URL_RJ), "olá")

    def test_recusa_url_fora_do_governo_sem_acessar(self):
        with self._sessao() as sessao_cls:
            with self.assertRaises(ErroColeta):
                baixar_pagina("https://evil.com/")
            sessao_cls.assert_not_called()

    def test_bloqueia_redirect_para_fora(self):
        with self._sessao(RespostaFalsa(302, location="https://evil.com/x")):
            with self.assertRaises(ErroColeta) as ctx:
                baixar_pagina(URL_RJ)
            self.assertIn("redirecionou", str(ctx.exception))

    def test_segue_redirect_dentro_do_governo(self):
        with self._sessao(RespostaFalsa(302, location="/outra"), RespostaFalsa(corpo=b"ok")):
            self.assertEqual(baixar_pagina(URL_RJ), "ok")

    def test_limite_de_tamanho(self):
        grande = b"a" * (mod.MAX_HTML + 10)
        with self._sessao(RespostaFalsa(corpo=grande)), self.assertRaises(ErroColeta):
            baixar_pagina(URL_RJ)

    def test_erro_http(self):
        with self._sessao(RespostaFalsa(500)), self.assertRaises(ErroColeta):
            baixar_pagina(URL_RJ)

    def _resposta_real(self, corpo, **cabecalhos):
        r = requests.Response()
        r.status_code = 200
        r.headers.update(cabecalhos)
        r.encoding = requests.utils.get_encoding_from_headers(r.headers)
        r.raw = io.BytesIO(corpo)
        return r

    def test_acentos_quando_o_servidor_nao_diz_o_charset(self):
        # sem charset no cabeçalho o requests supõe ISO-8859-1, mas a página costuma ser UTF-8
        for cabecalhos in ({"Content-Type": "text/html"}, {}):
            for charset in ("utf-8", "latin-1"):
                resposta = self._resposta_real("Emissão".encode(charset), **cabecalhos)
                with self._sessao(resposta), self.subTest(cabecalhos=cabecalhos, charset=charset):
                    self.assertEqual(baixar_pagina(URL_RJ), "Emissão")

    def test_redirect_com_endereco_quebrado(self):
        with self._sessao(RespostaFalsa(302, location="http://[")), self.assertRaises(ErroColeta):
            baixar_pagina(URL_RJ)


class TestColetor(unittest.TestCase):
    def test_arquivo_html(self):
        [n] = ColetorQRCode().coletar(str(FIXTURE))
        self.assertEqual(n.origem, "qrcode")
        self.assertEqual(n.chave, CHAVE)

    def test_link_usa_sefaz(self):
        with mock.patch.object(mod, "baixar_pagina", return_value=html_exemplo()) as baixar:
            [n] = ColetorQRCode().coletar(f'"{URL_RJ}"')
        baixar.assert_called_once_with(URL_RJ)
        self.assertEqual(n.chave, CHAVE)

    def test_so_chave_explica(self):
        with self.assertRaises(ErroColeta) as ctx:
            ColetorQRCode().coletar(CHAVE)
        self.assertIn("QR Code", str(ctx.exception))

    def test_entrada_desconhecida(self):
        with self.assertRaises(ErroColeta):
            ColetorQRCode().coletar("bla bla")

    def test_chave_da_url(self):
        self.assertEqual(chave_da_url(URL_RJ), CHAVE)

    def test_foto_do_qrcode(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("OpenCV não instalado")
        img = cv2.QRCodeEncoder.create().encode(URL_RJ)
        img = cv2.resize(img, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
        img = cv2.copyMakeBorder(img, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
        with tempfile.TemporaryDirectory() as d:
            foto = Path(d) / "cupom ção.png"  # acento no nome de propósito (Windows)
            ok, buf = cv2.imencode(".png", img)
            foto.write_bytes(buf.tobytes())
            with mock.patch.object(mod, "baixar_pagina", return_value=html_exemplo()) as baixar:
                [n] = ColetorQRCode().coletar(str(foto))
        baixar.assert_called_once_with(URL_RJ)
        self.assertEqual(n.chave, CHAVE)

    def test_imagem_que_nao_e_imagem(self):
        with tempfile.TemporaryDirectory() as d:
            falsa = Path(d) / "x.jpg"
            falsa.write_bytes(b"isso nao e imagem")
            with self.assertRaises(ErroColeta):
                ColetorQRCode().coletar(str(falsa))

    def test_imagem_vazia(self):  # arquivo de 0 byte: o Drive ainda não terminou de baixar
        with tempfile.TemporaryDirectory() as d:
            vazia = Path(d) / "x.jpg"
            vazia.touch()
            with self.assertRaises(ErroColeta):
                ColetorQRCode().coletar(str(vazia))

    @unittest.skipUnless(sys.platform == "linux", "mede memória pelo resource")
    def test_imagem_enorme_e_recusada_sem_abrir_na_memoria(self):
        def bloco(tipo, dados):
            return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))

        lado = 20_000  # 400 megapixels em poucos KB
        png = (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 1, 0, 0, 0, 0))
               + bloco(b"IDAT", zlib.compress(bytes(lado // 8 + 1) * lado)) + bloco(b"IEND", b""))
        codigo = ("import resource, sys\n"
                  "from taxlens.coletores import ColetorQRCode, ErroDefinitivo\n"
                  "try:\n    ColetorQRCode().coletar(sys.argv[1])\n"
                  "except ErroDefinitivo:\n"
                  "    print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)\n")
        with tempfile.TemporaryDirectory() as d:
            foto = Path(d) / "bomba.png"
            foto.write_bytes(png)
            saida = subprocess.run([sys.executable, "-c", codigo, str(foto)], capture_output=True, text=True,
                                   cwd=Path(__file__).parent.parent)
        self.assertLess(int(saida.stdout), 700, saida.stderr)  # em MB

    def test_pagina_salva_em_latin1(self):
        with tempfile.TemporaryDirectory() as d:
            pagina = Path(d) / "nota.html"
            pagina.write_bytes(html_exemplo().replace("utf-8", "iso-8859-1").replace("EXEMPLO", "SÃO JOÃO")
                               .encode("latin-1"))
            [n] = ColetorQRCode().coletar(str(pagina))
        self.assertEqual(n.nome_loja, "SUPERMERCADO SÃO JOÃO LTDA")

    def test_link_em_maiusculas(self):
        with mock.patch.object(mod, "baixar_pagina", return_value=html_exemplo()):
            [n] = ColetorQRCode().coletar(URL_RJ.replace("https", "HTTPS"))
        self.assertEqual(n.chave, CHAVE)

    def test_til_de_usuario_que_nao_existe(self):
        with mock.patch.object(Path, "expanduser", side_effect=RuntimeError("sem pasta pessoal")), \
             self.assertRaises(ErroColeta):
            ColetorQRCode().coletar("~ninguem/cupom.jpg")

    def test_arquivo_que_nao_da_para_ler(self):
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(13, "em uso")), \
             self.assertRaises(ErroColeta) as ctx:
            ColetorQRCode().coletar(str(FIXTURE))
        self.assertIn("não consegui ler", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
