#!/usr/bin/env python
"""Monta a versão web em dist/site: os arquivos de web/ e um zip com o taxlens e o que ele importa.

Uso: python scripts/montar_site.py
Para publicar, o conteúdo de dist/site vai para a raiz da branch gh-pages.
"""
from __future__ import annotations

import json
import shutil
import zipfile
from importlib.metadata import files
from pathlib import Path

from taxlens.analise import ALIQUOTAS_PADRAO

RAIZ = Path(__file__).resolve().parents[1]
SAIDA = RAIZ / "dist" / "site"
# Só Python puro. O resto das dependências é importado apenas na hora de ler foto, link ou senha.
PACOTES = ("rich", "beautifulsoup4", "soupsieve", "typing_extensions")


def arquivos_do_zip() -> dict[str, bytes]:
    conteudo = {"ponte.py": (RAIZ / "web" / "terminal" / "ponte.py").read_bytes()}
    for arquivo in (RAIZ / "taxlens").rglob("*.py"):
        conteudo[arquivo.relative_to(RAIZ).as_posix()] = arquivo.read_bytes()
    for pacote in PACOTES:
        for arquivo in files(pacote) or []:
            if ".." not in arquivo.parts and (arquivo.suffix == ".py" or "licenses" in arquivo.parts):
                conteudo[arquivo.as_posix()] = arquivo.locate().read_bytes()
    return dict(sorted(conteudo.items()))


def montar(saida: Path = SAIDA) -> Path:
    if saida.exists():
        shutil.rmtree(saida)
    shutil.copytree(RAIZ / "web", saida, ignore=shutil.ignore_patterns("*.py", "*.test.mjs", "__pycache__"))
    # A calculadora usa os mesmos percentuais do programa.
    aliquotas = {categoria: float(valor) for categoria, valor in ALIQUOTAS_PADRAO.items()}
    (saida / "aliquotas.json").write_text(json.dumps(aliquotas), encoding="utf-8")
    (saida / ".nojekyll").touch()
    with zipfile.ZipFile(saida / "terminal" / "taxlens.zip", "w", zipfile.ZIP_DEFLATED) as pacote:
        for nome, dados in arquivos_do_zip().items():
            entrada = zipfile.ZipInfo(nome, date_time=(1980, 1, 1, 0, 0, 0))
            entrada.compress_type = zipfile.ZIP_DEFLATED
            pacote.writestr(entrada, dados)
    return saida


if __name__ == "__main__":
    pasta = montar()
    zip_kb = (pasta / "terminal" / "taxlens.zip").stat().st_size // 1024
    print(f"Site em {pasta.relative_to(RAIZ)}, {zip_kb} KB de Python")
