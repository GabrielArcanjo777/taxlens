"""Parser da página de consulta da NFC-e (layout padrão usado pela SEFAZ-RJ e outros estados).

A página tem, em geral:
  - nome do emitente em  #u20 / .txtTopo
  - CNPJ em             .text  ("CNPJ: 00.000.000/0000-00")
  - itens em            #tabResult tr  (span.txtTit, span.Rqtd, span.valor)
  - totais em           #totalNota / #linhaTotal (span.totalNumb)
  - tributos na linha   "Tributos Totais Incidentes (Lei Federal 12.741/2012)"
  - chave em            span.chave
  - data em             "Emissão: dd/mm/aaaa hh:mm:ss"

Cada campo tem um plano B por regex no texto da página, porque o HTML muda de estado para estado.
Se algo essencial não for encontrado, levanta ErroParse em vez de gravar dado errado.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal

from bs4 import BeautifulSoup

from ..modelos import VALOR_MAXIMO, Item, Nota, chave_valida, dinheiro, limpar_texto, so_digitos


class ErroParse(Exception):
    pass


RE_CNPJ = re.compile(r"CNPJ[:\s]*([\d./-]{14,18})", re.I)
RE_EMISSAO = re.compile(r"Emiss[ãa]o[:\s]*(\d{2}/\d{2}/\d{4})(?:\s+(\d{2}:\d{2}(?::\d{2})?))?", re.I)
RE_CHAVE = re.compile(r"((?:\d{4}\s*){11})")
# pula o "(Lei Federal 12.741/2012)", que também tem número
RE_TRIBUTOS = re.compile(r"Tributos\s+Totais\s+Incidentes\s*(?:\([^)]{0,60}\))?[^\d]{0,30}?([\d.]+,\d{2})", re.I)
RE_VALOR_PAGAR = re.compile(r"Valor\s+a\s+pagar\s*R?\$?[:\s]*([\d.]+,\d{2})", re.I)
RE_VALOR_TOTAL = re.compile(r"Valor\s+total\s*R?\$?[:\s]*([\d.]+,\d{2})", re.I)


MAX_ITENS = 2000


def _texto(el, limite: int = 200) -> str:
    return limpar_texto(el.get_text(" ", strip=True), limite) if el else ""


def _valor_da_linha(soup: BeautifulSoup, rotulo: re.Pattern) -> Decimal | None:
    """Procura no bloco de totais uma linha cujo label bate com o rótulo e devolve o número dela."""
    for linha in soup.select("#totalNota div, #linhaTotal, .linhaShade, #totalNota tr"):
        if rotulo.search(_texto(linha)):
            numero = linha.select_one(".totalNumb")
            if numero:
                return dinheiro(_texto(numero))
    return None


def parse_html(html: str, chave_hint: str = "") -> Nota:
    soup = BeautifulSoup(html, "html.parser")
    texto = _texto(soup, limite=500_000)

    # ---- emitente ----
    loja_el = soup.select_one("#u20") or soup.select_one(".txtTopo")
    nome_loja = _texto(loja_el, limite=120)
    m = RE_CNPJ.search(texto)
    cnpj = so_digitos(m.group(1)) if m else ""
    if not nome_loja:
        raise ErroParse("não achei o nome da loja na página")

    # ---- chave ----
    chave_el = soup.select_one(".chave")
    chave = so_digitos(_texto(chave_el)) if chave_el else ""
    if len(chave) != 44:
        m = RE_CHAVE.search(texto)
        chave = so_digitos(m.group(1)) if m else so_digitos(chave_hint)
    if len(chave) != 44:
        raise ErroParse("não achei a chave de acesso (44 dígitos)")
    if not chave_valida(chave):
        raise ErroParse("a chave de acesso tem dígito verificador inválido")
    if not cnpj:
        cnpj = chave[6:20]  # o CNPJ do emitente faz parte da chave

    # ---- data ----
    m = RE_EMISSAO.search(texto)
    if not m:
        raise ErroParse("não achei a data de emissão")
    hora = m.group(2) or "00:00:00"
    if len(hora) == 5:
        hora += ":00"
    try:
        data = datetime.strptime(f"{m.group(1)} {hora}", "%d/%m/%Y %H:%M:%S")
    except ValueError:
        raise ErroParse(f"data de emissão inválida: {m.group(1)} {hora}") from None

    # ---- itens ----
    itens: list[Item] = []
    for tr in soup.select("#tabResult tr")[:MAX_ITENS]:
        desc = tr.select_one(".txtTit")
        valor = tr.select_one(".valor")
        if not desc or not valor:
            continue
        qtd_el = tr.select_one(".Rqtd")
        cod_el = tr.select_one(".RCod")
        itens.append(Item(
            descricao=_texto(desc),
            quantidade=dinheiro(_texto(qtd_el).split(":")[-1]) if qtd_el else Decimal("1"),
            valor=dinheiro(_texto(valor)),
            codigo=so_digitos(_texto(cod_el)) if cod_el else "",
        ))

    # ---- totais ----
    total = _valor_da_linha(soup, re.compile(r"Valor a pagar", re.I))
    if total is None:
        m = RE_VALOR_PAGAR.search(texto) or RE_VALOR_TOTAL.search(texto)
        total = dinheiro(m.group(1)) if m else sum((i.valor for i in itens), Decimal("0"))
    tributos = _valor_da_linha(soup, re.compile(r"Tributos", re.I))
    if tributos is None:
        m = RE_TRIBUTOS.search(texto)
        tributos = dinheiro(m.group(1)) if m else Decimal("0")

    if total <= 0:
        raise ErroParse("não achei o valor total da nota")
    if total > VALOR_MAXIMO:
        raise ErroParse("valor total da nota fora do esperado")
    if tributos < 0 or tributos > total:
        raise ErroParse("valor de tributos inconsistente com o total da nota")

    return Nota(
        chave=chave,
        cnpj_emitente=cnpj,
        nome_loja=nome_loja,
        data_emissao=data,
        valor_total=total,
        valor_tributos=tributos,
        modelo=chave[20:22] or "65",
        itens=itens,
    )
