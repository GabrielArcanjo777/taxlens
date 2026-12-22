"""Coletor por QR Code: aceita foto do cupom, o link do QR Code ou o HTML da página salvo.

Segurança:
  - só acessa sites do governo (*.gov.br), inclusive depois de redirecionamentos;
  - limita o tamanho da página baixada, do HTML lido e da imagem;
  - nunca envia dados do usuário: só faz GET no link que está no próprio cupom.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

from ..modelos import Nota, expandir, so_digitos
from ..parsers.nfce import ErroParse, parse_html
from .base import Coletor, ErroColeta, ErroDefinitivo

EXT_IMAGEM = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
EXT_HTML = {".html", ".htm"}
MAX_HTML = 5 * 1024 * 1024        # 5 MB
MAX_IMAGEM = 20 * 1024 * 1024     # 20 MB
MAX_PIXELS = 60_000_000           # ~60 megapixels
MAX_REDIRECTS = 3
TIMEOUT = 20
USER_AGENT = "TaxLens/0.1 (+https://github.com/GabrielArcanjo777/taxlens)"


def url_permitida(url: str) -> bool:
    """Aceita apenas http(s) em domínios do governo (*.gov.br). Bloqueia IP, porta estranha e credenciais."""
    try:
        u = urlparse(url)
        porta = u.port
    except ValueError:
        return False
    host = (u.hostname or "").lower().rstrip(".")
    return (
        u.scheme in ("http", "https")
        and not u.username and not u.password
        and porta in (None, 80, 443)
        and host.endswith(".gov.br")
        and re.fullmatch(r"[a-z0-9.-]+", host) is not None
    )


def chave_da_url(url: str) -> str:
    """O link do QR da NFC-e traz a chave no parâmetro p (p=CHAVE|2|1|1|HASH)."""
    p = parse_qs(urlparse(url).query).get("p", [""])[0]
    chave = so_digitos(p.split("|")[0])
    if len(chave) == 44:
        return chave
    m = re.search(r"\d{44}", url)
    return m.group(0) if m else ""


def decodificar(corpo: bytes) -> str:
    """Página em UTF-8 ou, nos sites mais antigos, em ISO-8859-1/Windows-1252."""
    try:
        return corpo.decode("utf-8-sig")
    except UnicodeDecodeError:
        diz_utf8 = re.search(rb"charset=[\"']?utf-?8", corpo[:4096], re.I)
        return corpo.decode("utf-8" if diz_utf8 else "cp1252", errors="replace")


def ler_qrcode(caminho: Path) -> str:
    """Lê o QR Code de uma foto usando o detector do OpenCV."""
    if caminho.stat().st_size > MAX_IMAGEM:
        raise ErroDefinitivo("imagem grande demais (máx. 20 MB)")
    # o OpenCV lê isto ao carregar: recusa a imagem gigante antes de abrir na memória
    os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(MAX_PIXELS))
    try:
        import cv2
        import numpy as np
    except ImportError as e:  # pragma: no cover
        raise ErroColeta("para ler fotos instale o OpenCV: pip install opencv-python-headless") from e

    # imdecode a partir dos bytes funciona com caminhos com acento no Windows (imread não)
    dados = np.frombuffer(caminho.read_bytes(), dtype=np.uint8)
    try:
        img = cv2.imdecode(dados, cv2.IMREAD_COLOR)
    except cv2.error:  # arquivo vazio ou resolução acima do limite
        img = None
    if img is None:
        raise ErroDefinitivo(f"não consegui abrir a imagem {caminho.name}")
    h, w = img.shape[:2]
    if h * w > MAX_PIXELS:
        raise ErroDefinitivo("imagem com resolução grande demais")

    detector = cv2.QRCodeDetector()
    # tenta a imagem original, em cinza e ampliada (fotos de celular costumam ser difíceis)
    tentativas = [img, cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)]
    if max(h, w) < 1600:
        tentativas.append(cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
    for t in tentativas:
        texto, _, _ = detector.detectAndDecode(t)
        if texto:
            return texto
    raise ErroDefinitivo("não achei um QR Code legível na foto (tente uma foto mais de perto e sem reflexo)")


def baixar_pagina(url: str) -> str:
    import requests

    if not url_permitida(url):
        raise ErroDefinitivo("por segurança, o TaxLens só acessa links de sites do governo (*.gov.br)")
    sessao = requests.Session()
    sessao.headers["User-Agent"] = USER_AGENT
    try:
        for _ in range(MAX_REDIRECTS + 1):
            with sessao.get(url, timeout=TIMEOUT, allow_redirects=False, stream=True) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("Location", ""))
                    if not url_permitida(url):
                        raise ErroColeta("a SEFAZ redirecionou para um site fora do governo; acesso bloqueado")
                    continue
                r.raise_for_status()
                corpo = b""
                for pedaco in r.iter_content(64 * 1024):
                    corpo += pedaco
                    if len(corpo) > MAX_HTML:
                        raise ErroColeta("a página da SEFAZ veio grande demais")
                return decodificar(corpo)
        raise ErroColeta("redirecionamentos demais ao acessar a SEFAZ")
    except (requests.RequestException, ValueError) as e:  # ValueError: redirecionamento com endereço quebrado
        raise ErroColeta(f"não consegui acessar a SEFAZ ({type(e).__name__})") from e


class ColetorQRCode(Coletor):
    nome = "qrcode"

    def coletar(self, entrada: str) -> list[Nota]:
        entrada = entrada.strip().strip('"').strip("'")
        caminho = expandir(entrada)

        try:
            eh_arquivo = caminho.is_file()
        except OSError:  # nomes inválidos no Windows (ex.: links com ? ou |)
            eh_arquivo = False

        try:
            if eh_arquivo and caminho.suffix.lower() in EXT_HTML:
                if caminho.stat().st_size > MAX_HTML:
                    raise ErroDefinitivo("arquivo HTML grande demais (máx. 5 MB)")
                return [self._parse(decodificar(caminho.read_bytes()))]

            if eh_arquivo and caminho.suffix.lower() in EXT_IMAGEM:
                entrada = ler_qrcode(caminho)
            elif eh_arquivo:
                caminho.open("rb").close()  # .txt preso em outro programa cai no erro abaixo
        except OSError as e:  # aberto em outro programa, sem permissão, nuvem fora do ar
            raise ErroColeta(f"não consegui ler o arquivo {caminho.name} ({type(e).__name__})") from e

        if entrada.lower().startswith(("http://", "https://")):
            return [self._parse(baixar_pagina(entrada), chave_da_url(entrada))]

        if len(so_digitos(entrada)) == 44:
            raise ErroDefinitivo(
                "só a chave não basta: a consulta por chave na SEFAZ pede CAPTCHA. "
                "Use a foto do QR Code ou o link dele (abra a câmera do celular no QR e copie o link)."
            )
        if not eh_arquivo and caminho.suffix.lower() in EXT_IMAGEM | EXT_HTML:
            raise ErroDefinitivo(f"não achei o arquivo {entrada}")
        raise ErroDefinitivo("não reconheci a entrada. Use: foto do cupom, link do QR Code ou arquivo .html salvo")

    def _parse(self, html: str, chave_hint: str = "") -> Nota:
        try:
            nota = parse_html(html, chave_hint)
        except ErroParse as e:
            raise ErroColeta(f"a página não está no formato esperado ({e})") from e
        nota.origem = self.nome
        return nota
