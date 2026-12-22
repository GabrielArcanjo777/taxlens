"""Modelos de dados do TaxLens.

Valores em dinheiro ficam em Decimal para evitar erro de arredondamento.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

_MILHAR_SEM_DECIMAL = re.compile(r"^-?\d{1,3}(\.\d{3})+$")  # "2.800" ou "1.234.567"
VALOR_MAXIMO = Decimal("1e12")  # acima disso é erro de digitação ou nota adulterada
_CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def dinheiro(texto: str | int | float | Decimal | None) -> Decimal:
    """Converte '1.234,56', '2.800', '1234.56', 'R$ 12,90' etc. em Decimal (sempre >= 0 ou negativo explícito)."""
    if texto is None:
        return Decimal("0")
    if isinstance(texto, Decimal):
        return texto
    if isinstance(texto, (int, float)):
        return Decimal(str(texto))
    limpo = re.sub(r"[^\d,.\-]", "", texto)
    if not limpo:
        return Decimal("0")
    if "," in limpo:
        # formato brasileiro: ponto = milhar, vírgula = decimal
        limpo = limpo.replace(".", "").replace(",", ".")
    elif _MILHAR_SEM_DECIMAL.match(limpo):
        # "2.800" no Brasil é dois mil e oitocentos, não 2,8
        limpo = limpo.replace(".", "")
    try:
        valor = Decimal(limpo)
    except InvalidOperation:
        return Decimal("0")
    return valor if valor.is_finite() else Decimal("0")


def so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def limpar_texto(texto: str, limite: int = 200) -> str:
    """Remove caracteres de controle (evita sequências de escape no terminal) e limita o tamanho."""
    return " ".join(_CONTROLE.sub("", texto or "").split())[:limite]


def expandir(caminho: str) -> Path:
    """Path com o ~ trocado pela pasta pessoal; se "~fulano" não existir, fica como veio."""
    try:
        return Path(caminho).expanduser()
    except RuntimeError:
        return Path(caminho)


def digito_verificador(chave43: str) -> str:
    """Dígito verificador (módulo 11, pesos 2 a 9) dos 43 primeiros dígitos da chave de acesso."""
    soma, peso = 0, 2
    for digito in reversed(chave43):
        soma += int(digito) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    return str(0 if resto < 2 else 11 - resto)


def chave_valida(chave: str) -> bool:
    """Confere o tamanho e o dígito verificador da chave de acesso de 44 dígitos."""
    return len(chave) == 44 and chave.isdigit() and digito_verificador(chave[:43]) == chave[43]


@dataclass
class Item:
    descricao: str
    quantidade: Decimal = Decimal("1")
    valor: Decimal = Decimal("0")
    codigo: str = ""


@dataclass
class Nota:
    chave: str
    cnpj_emitente: str
    nome_loja: str
    data_emissao: datetime
    valor_total: Decimal
    valor_tributos: Decimal
    modelo: str = "65"
    origem: str = "qrcode"
    itens: list[Item] = field(default_factory=list)

    @property
    def percentual_tributos(self) -> Decimal:
        if not self.valor_total:
            return Decimal("0")
        return self.valor_tributos / self.valor_total * 100


@dataclass
class Compra:
    """Compra vinda do banco (Open Finance). Não tem nota: o imposto é estimado pela categoria."""

    id: str
    data: date
    descricao: str
    valor: Decimal         # sempre positivo
    categoria_banco: str   # como o banco/Pluggy classificou
    categoria: str         # categoria do TaxLens


@dataclass
class Contracheque:
    mes: str  # AAAA-MM
    salario_bruto: Decimal
    irrf: Decimal = Decimal("0")
    inss: Decimal = Decimal("0")

    @property
    def total_descontos(self) -> Decimal:
        return self.irrf + self.inss
