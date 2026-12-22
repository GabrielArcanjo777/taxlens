"""Coletor por QR Code: aceita foto do cupom, o link do QR Code ou o HTML da página salvo.

Segurança:
  - só acessa sites do governo (*.gov.br), inclusive depois de redirecionamentos;
  - limita o tamanho da página baixada, do HTML lido e da imagem;
  - nunca envia dados do usuário: só faz GET no link que está no próprio cupom.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

from ..modelos import Nota, so_digitos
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
    except ValueError:
        return False
    host = (u.hostname or "").lower().rstrip(".")
    return (
        u.scheme in ("http", "https")
        and not u.username and not u.password
        and u.port in (None, 80, 443)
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


def ler_qrcode(caminho: Path) -> str:
    """Lê o QR Code de uma foto usando o detector do OpenCV."""
    if caminho.stat().st_size > MAX_IMAGEM:
        raise ErroDefinitivo("imagem grande demais (máx. 20 MB)")
    try:
        import cv2
        import numpy as np
    except ImportError as e:  # pragma: no cover
        raise ErroColeta("para ler fotos instale o OpenCV: pip install opencv-python-headless") from e

    # imdecode a partir dos bytes funciona com caminhos com acento no Windows (imread não)
    img = cv2.imdecode(np.frombuffer(caminho.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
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
                encoding = r.encoding or r.apparent_encoding or "utf-8"
                return corpo.decode(encoding, errors="replace")
        raise ErroColeta("redirecionamentos demais ao acessar a SEFAZ")
    except requests.RequestException as e:
        raise ErroColeta(f"não consegui acessar a SEFAZ ({type(e).__name__})") from e


class ColetorQRCode(Coletor):
    nome = "qrcode"

    def coletar(self, entrada: str) -> list[Nota]:
        entrada = entrada.strip().strip('"').strip("'")
        caminho = Path(entrada).expanduser()

        try:
            eh_arquivo = caminho.is_file()
        except OSError:  # nomes inválidos no Windows (ex.: links com ? ou |)
            eh_arquivo = False

        if eh_arquivo and caminho.suffix.lower() in EXT_HTML:
            if caminho.stat().st_size > MAX_HTML:
                raise ErroDefinitivo("arquivo HTML grande demais (máx. 5 MB)")
            return [self._parse(caminho.read_text(encoding="utf-8", errors="replace"))]

        if eh_arquivo and caminho.suffix.lower() in EXT_IMAGEM:
            entrada = ler_qrcode(caminho)

        if entrada.startswith(("http://", "https://")):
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
