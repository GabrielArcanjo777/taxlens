"""Desenha a Cupom, a fonte de títulos e do cupom no site do TaxLens.

A ideia: o imposto aparece no rodapé da nota fiscal, impresso por agulha. Cada
letra é uma grade de pontos, como a da impressora, e todas têm a mesma largura.

Uso:
    pip install fonttools brotli shapely
    python scripts/gerar_fonte.py
"""
from __future__ import annotations

import unicodedata
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

PASTA = Path(__file__).resolve().parents[1] / "web" / "fontes"
PASSO = 100  # distância entre as agulhas
AVANCO = 600  # 5 colunas e uma de folga
# Peso: raio do ponto e passadas da cabeça (o negrito da impressora bate duas vezes, deslocado).
PESOS = [("Regular", "", 400, 57, (0,)), ("Bold", "-negrito", 700, 57, (-13, 13))]

# Linhas de cima para baixo; a sétima fica na linha de base, e as duas de sobra são a perna de g, j, p, q, y.
LETRAS = """
A .###. #...# #...# ##### #...# #...# #...#
B ####. #...# #...# ####. #...# #...# ####.
C .###. #...# #.... #.... #.... #...# .###.
D ####. #...# #...# #...# #...# #...# ####.
E ##### #.... #.... ####. #.... #.... #####
F ##### #.... #.... ####. #.... #.... #....
G .###. #...# #.... #.### #...# #...# .###.
H #...# #...# #...# ##### #...# #...# #...#
I .###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.
J ..### ...#. ...#. ...#. ...#. #..#. .##..
K #...# #..#. #.#.. ##... #.#.. #..#. #...#
L #.... #.... #.... #.... #.... #.... #####
M #...# ##.## #.#.# #.#.# #...# #...# #...#
N #...# ##..# ##..# #.#.# #..## #..## #...#
O .###. #...# #...# #...# #...# #...# .###.
P ####. #...# #...# ####. #.... #.... #....
Q .###. #...# #...# #...# #.#.# #..#. .##.#
R ####. #...# #...# ####. #.#.. #..#. #...#
S .#### #.... #.... .###. ....# ....# ####.
T ##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..
U #...# #...# #...# #...# #...# #...# .###.
V #...# #...# #...# #...# #...# .#.#. ..#..
W #...# #...# #...# #.#.# #.#.# ##.## #...#
X #...# #...# .#.#. ..#.. .#.#. #...# #...#
Y #...# #...# .#.#. ..#.. ..#.. ..#.. ..#..
Z ##### ....# ...#. ..#.. .#... #.... #####
a ..... ..... .###. ....# .#### #...# .####
b #.... #.... ####. #...# #...# #...# ####.
c ..... ..... .###. #.... #.... #.... .###.
d ....# ....# .#### #...# #...# #...# .####
e ..... ..... .###. #...# ##### #.... .###.
f ..##. .#... ####. .#... .#... .#... .#...
g ..... ..... .#### #...# #...# #...# .#### ....# .###.
h #.... #.... ####. #...# #...# #...# #...#
i ..#.. ..... .##.. ..#.. ..#.. ..#.. .###.
j ...#. ..... ..##. ...#. ...#. ...#. ...#. ...#. .##..
k #.... #.... #..#. #.#.. ##... #.#.. #..#.
l .##.. ..#.. ..#.. ..#.. ..#.. ..#.. .###.
m ..... ..... ####. #.#.# #.#.# #.#.# #.#.#
n ..... ..... ####. #...# #...# #...# #...#
o ..... ..... .###. #...# #...# #...# .###.
p ..... ..... ####. #...# #...# #...# ####. #.... #....
q ..... ..... .#### #...# #...# #...# .#### ....# ....#
r ..... ..... #.##. ##..# #.... #.... #....
s ..... ..... .#### #.... .###. ....# ####.
t .#... .#... ####. .#... .#... .#... ..##.
u ..... ..... #...# #...# #...# #...# .####
v ..... ..... #...# #...# #...# .#.#. ..#..
w ..... ..... #...# #.#.# #.#.# #.#.# .#.#.
x ..... ..... #...# .#.#. ..#.. .#.#. #...#
y ..... ..... #...# #...# #...# #...# .#### ....# .###.
z ..... ..... ##### ...#. ..#.. .#... #####
0 .###. #...# #...# #...# #...# #...# .###.
1 ..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.
2 .###. #...# ....# ...#. ..#.. .#... #####
3 .###. #...# ....# ..##. ....# #...# .###.
4 ...#. ..##. .#.#. #..#. ##### ...#. ...#.
5 ##### #.... ####. ....# ....# #...# .###.
6 ..##. .#... #.... ####. #...# #...# .###.
7 ##### ....# ...#. ...#. ..#.. ..#.. ..#..
8 .###. #...# #...# .###. #...# #...# .###.
9 .###. #...# #...# .#### ....# ...#. .##..
. ..... ..... ..... ..... ..... .##.. .##..
, ..... ..... ..... ..... ..... ..#.. ..#.. .#...
: ..... ..... .##.. .##.. ..... .##.. .##..
; ..... ..... ..#.. ..#.. ..... ..#.. ..#.. .#...
! ..#.. ..#.. ..#.. ..#.. ..... ..... ..#..
? .###. #...# ....# ...#. ..#.. ..... ..#..
- ..... ..... ..... .###. ..... ..... .....
– ..... ..... ..... ##### ..... ..... .....
+ ..... ..#.. ..#.. ##### ..#.. ..#.. .....
= ..... ..... ##### ..... ##### ..... .....
/ ....# ....# ...#. ..#.. .#... #.... #....
( ...#. ..#.. .#... .#... .#... ..#.. ...#.
) .#... ..#.. ...#. ...#. ...#. ..#.. .#...
% ##..# ##..# ...#. ..#.. .#... #..## #..##
$ ..#.. .#### #.#.. .###. ..#.# ####. ..#..
' ..#.. ..#.. ..#.. ..... ..... ..... .....
" .#.#. .#.#. .#.#. ..... ..... ..... .....
“ .#.#. #.#.. #.#.. ..... ..... ..... .....
” .#.#. .#.#. #.#.. ..... ..... ..... .....
"""
ACENTOS = {
    "áéíóú": "...#. ..#..",
    "àèìòù": ".#... ..#..",
    "âêîôû": "..#.. .#.#.",
    "ãõñ": ".#.#. #.#..",
    "äëïöü": "..... .#.#.",
}


def desenhos() -> dict[str, list[str]]:
    letras = {}
    for linha in LETRAS.strip().splitlines():
        ch, *linhas = linha.split()
        letras[ch] = linhas
    semi_ponto = ["....."] * 2 + letras["i"][2:]
    for grupo, marca in ACENTOS.items():
        for ch in grupo:
            letra = unicodedata.normalize("NFD", ch)[0]
            corpo = semi_ponto if letra == "i" else letras[letra]
            # Nas minúsculas o acento entra nas duas linhas livres do topo; nas maiúsculas, acima da letra.
            letras[ch] = marca.split() + corpo[2:]
            letras[ch.upper()] = marca.split() + letras[letra.upper()]
    for ch, letra in (("ç", "c"), ("Ç", "C")):
        letras[ch] = [*letras[letra], "..#..", ".#..."]
    return letras


def pontos(ch: str, linhas: list[str]):
    acentuada = bool(unicodedata.decomposition(ch)) and ch not in "çÇ"
    topo = 8 if acentuada and ch.isupper() else 6
    for i, linha in enumerate(linhas):
        for coluna, marca in enumerate(linha):
            if marca == "#":
                # O acento sobe quase uma linha para não encostar na letra.
                folga = 0 if not acentuada or i > 1 else 0.7 if ch.islower() else 0.9
                yield (coluna + 1) * PASSO, (topo - i + folga) * PASSO + 55


def contornos(forma):
    pen = TTGlyphPen(None)
    for poligono in getattr(forma, "geoms", [forma]):
        if not isinstance(poligono, Polygon) or poligono.is_empty:
            continue
        poligono = orient(poligono.simplify(0.7), -1)
        for anel in [poligono.exterior, *poligono.interiors]:
            cantos = [(round(x), round(y)) for x, y in anel.coords[:-1]]
            pen.moveTo(cantos[0])
            for canto in cantos[1:]:
                pen.lineTo(canto)
            pen.closePath()
    return pen.glyph()


def main() -> None:
    letras = desenhos()
    for nome, sufixo, peso, raio, passadas in PESOS:
        vazio = TTGlyphPen(None).glyph()
        glifos = {".notdef": vazio, "space": vazio}
        for ch, linhas in letras.items():
            bolas = [
                Point(x + dx, y).buffer(raio, quad_segs=5) for x, y in pontos(ch, linhas) for dx in passadas
            ]
            glifos[f"uni{ord(ch):04X}"] = contornos(unary_union(bolas))
        fb = FontBuilder(1000, isTTF=True)
        fb.setupGlyphOrder(list(glifos))
        mapa = {ord(ch): f"uni{ord(ch):04X}" for ch in letras}
        fb.setupCharacterMap({32: "space", 160: "space", **mapa})
        fb.setupGlyf(glifos)
        fb.setupHorizontalMetrics({
            letra: (AVANCO, getattr(g, "xMin", 0) or 0) for letra, g in fb.font["glyf"].glyphs.items()
        })
        fb.setupHorizontalHeader(ascent=1060, descent=-230)
        fb.setupNameTable({
            "familyName": "Cupom", "styleName": nome, "fullName": f"Cupom {nome}", "psName": f"Cupom-{nome}",
            "uniqueFontIdentifier": f"Cupom {nome} 1.0", "version": "Version 1.0", "designer": "Gabriel Arcanjo",
        })
        fb.setupOS2(
            sTypoAscender=1060, sTypoDescender=-230, sTypoLineGap=0, usWinAscent=1060, usWinDescent=230,
            usWeightClass=peso, sxHeight=500, sCapHeight=700, fsSelection=0x20 if peso == 700 else 0x40,
        )
        fb.updateHead(macStyle=int(peso == 700))
        fb.setupPost(isFixedPitch=1)
        fb.font.flavor = "woff2"
        saida = PASTA / f"cupom{sufixo}.woff2"
        fb.font.save(saida)
        print(f"{saida.name}: {saida.stat().st_size / 1024:.1f} KB, {len(letras)} letras e sinais")


if __name__ == "__main__":
    main()
