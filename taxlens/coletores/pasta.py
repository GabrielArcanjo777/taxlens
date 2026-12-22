"""Coletor por pasta: acha sozinho os cupons novos que chegam numa pasta do computador.

No RJ não existe portal onde o consumidor veja as NFC-e do próprio CPF (a SEFAZ-RJ só consulta
pela chave, e a Plataforma da Reforma Tributária não mostra notas para pessoa física). Então o
jeito automático é: tirar a foto do cupom no celular e deixar o Google Drive / OneDrive
sincronizar a foto para uma pasta do PC. `taxlens sincronizar` lê essa pasta.

Aceita fotos (QR Code), páginas .html salvas e arquivos .txt com links do QR Code (um por linha).
Cada arquivo/link tem uma impressão digital (SHA-256) para não ser importado duas vezes,
mesmo que seja renomeado.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from .qrcode import EXT_HTML, EXT_IMAGEM, MAX_HTML, MAX_IMAGEM

EXT_TEXTO = {".txt"}
MAX_TEXTO = 1024 * 1024  # 1 MB
MAX_ARQUIVOS = 2000      # por sincronização
LINK = re.compile(r"https?://[^\s\"'<>]+", re.I)


@dataclass(frozen=True)
class Pendente:
    id: str       # impressão digital do arquivo ou do link
    nome: str     # o que aparece na tela
    entrada: str  # o que vai para o ColetorQRCode (caminho ou link)


def _digital(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def _id_arquivo(caminho: Path) -> str:
    tamanho = caminho.stat().st_size
    limite = MAX_IMAGEM if caminho.suffix.lower() in EXT_IMAGEM else MAX_HTML
    if tamanho > limite:  # não lê arquivo gigante; o coletor recusa e ele fica marcado
        return _digital(f"{caminho.name}|{tamanho}".encode())
    return _digital(caminho.read_bytes())


def _visivel(caminho: Path) -> bool:
    return not caminho.name.startswith((".", "~$"))


def _preso(caminho: Path) -> Pendente:
    """Arquivo que não abriu (em uso, sem permissão): o coletor avisa e a próxima sincronização tenta de novo."""
    return Pendente(_digital(str(caminho).encode(errors="replace")), caminho.name, str(caminho))


def pendentes(pasta: Path, ja_processados: set[str]) -> list[Pendente]:
    """O que ainda não foi importado da pasta, do arquivo mais antigo para o mais novo."""
    aceitos = EXT_IMAGEM | EXT_HTML | EXT_TEXTO
    arquivos = [p for p in pasta.iterdir() if p.is_file() and _visivel(p) and p.suffix.lower() in aceitos]
    arquivos.sort(key=lambda p: (p.stat().st_mtime, p.name))

    vistos = set(ja_processados)
    saida: list[Pendente] = []
    for arq in arquivos:
        if arq.suffix.lower() in EXT_TEXTO:
            if arq.stat().st_size > MAX_TEXTO:
                continue
            try:
                links = LINK.findall(arq.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                saida.append(_preso(arq))
                continue
            for i, link in enumerate(links, 1):
                ident = _digital(link.encode())
                if ident not in vistos:
                    vistos.add(ident)
                    saida.append(Pendente(ident, f"{arq.name} (link {i})", link))
            continue
        try:
            ident = _id_arquivo(arq)
        except OSError:
            saida.append(_preso(arq))
            continue
        if ident not in vistos:
            vistos.add(ident)
            saida.append(Pendente(ident, arq.name, str(arq)))
    return saida[:MAX_ARQUIVOS]
