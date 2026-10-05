"""Categorização das compras e cálculo dos impostos do ano."""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from .banco import Repositorio
from .modelos import Nota

CATEGORIAS = ["mercado", "farmacia", "combustivel", "alimentacao", "vestuario",
              "eletronicos", "casa", "outros"]

# palavras no nome da loja -> categoria (ordem importa: a primeira que bater vence)
REGRAS = [
    ("farmacia", ["DROGA", "FARMA", "PACHECO", "RAIA", "VENANCIO", "PAGUE MENOS"]),
    ("combustivel", ["POSTO", "COMBUST", "PETROBRAS", "IPIRANGA", "SHELL", "AUTO POSTO"]),
    ("mercado", ["SUPERMERC", "MERCADO", "ATACAD", "ASSAI", "GUANABARA", "PREZUNIC",
                 "CARREFOUR", "MUNDIAL", "HORTIFRUTI", "SENDAS", "EXTRA", "PAO DE ACUCAR"]),
    ("alimentacao", ["RESTAUR", "LANCH", "PIZZ", "BURGER", "PADARIA", "PANIF", "BAR ",
                     "CAFE", "SUBWAY", "MCDONALD", "BOB'S", "BOBS", "IFOOD"]),
    ("vestuario", ["CALCAD", "MODA", "CONFEC", "RENNER", "RIACHUELO", "C&A", "CEA ", "HERING", "CENTAURO"]),
    ("eletronicos", ["ELETRO", "INFORMATICA", "MAGAZINE", "KABUM", "CASAS BAHIA", "PONTO FRIO", "FAST SHOP"]),
    ("casa", ["MATERIAIS", "CONSTRU", "LEROY", "TELHA NORTE", "UTILIDADES", "HOME"]),
]


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return f" {sem_acento.upper()} "


class Categorizador:
    def __init__(self, manuais: dict[str, str] | None = None):
        self.manuais = manuais or {}

    def categoria(self, nota: Nota) -> str:
        if nota.cnpj_emitente in self.manuais:
            return self.manuais[nota.cnpj_emitente]
        nome = _normalizar(nota.nome_loja)
        for categoria, palavras in REGRAS:
            if any(p in nome for p in palavras):
                return categoria
        return "outros"


@dataclass
class ResumoAno:
    ano: int
    gasto_compras: Decimal = Decimal("0")
    tributos_compras: Decimal = Decimal("0")
    irrf: Decimal = Decimal("0")
    inss: Decimal = Decimal("0")
    salario_bruto: Decimal = Decimal("0")
    qtd_notas: int = 0
    meses_contracheque: int = 0
    por_categoria: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)  # cat -> (gasto, tributo)
    por_mes: dict[int, Decimal] = field(default_factory=dict)  # mês -> imposto total
    top_lojas: list[tuple[str, Decimal]] = field(default_factory=list)  # (loja, tributo)

    @property
    def total_impostos(self) -> Decimal:
        return self.tributos_compras + self.irrf + self.inss

    @property
    def percentual_salario(self) -> Decimal | None:
        if not self.salario_bruto:
            return None
        return self.total_impostos / self.salario_bruto * 100

    @property
    def dias_trabalhando_pro_governo(self) -> int | None:
        p = self.percentual_salario
        if p is None:
            return None
        return int((p / 100 * 365).to_integral_value())


class CalculadoraImpostos:
    def __init__(self, repo: Repositorio):
        self.repo = repo

    def resumo(self, ano: int) -> ResumoAno:
        r = ResumoAno(ano=ano)
        cat = Categorizador(self.repo.categorias_manuais())
        por_cat: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal("0"), Decimal("0")])
        por_mes: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
        por_loja: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))

        for n in self.repo.notas_do_ano(ano):
            r.qtd_notas += 1
            r.gasto_compras += n.valor_total
            r.tributos_compras += n.valor_tributos
            c = cat.categoria(n)
            por_cat[c][0] += n.valor_total
            por_cat[c][1] += n.valor_tributos
            por_mes[n.data_emissao.month] += n.valor_tributos
            por_loja[n.nome_loja] += n.valor_tributos

        for cc in self.repo.contracheques_do_ano(ano):
            r.meses_contracheque += 1
            r.salario_bruto += cc.salario_bruto
            r.irrf += cc.irrf
            r.inss += cc.inss
            por_mes[int(cc.mes[5:7])] += cc.total_descontos

        r.por_categoria = dict(sorted(((k, (v[0], v[1])) for k, v in por_cat.items()),
                                      key=lambda kv: kv[1][1], reverse=True))
        r.por_mes = dict(sorted(por_mes.items()))
        r.top_lojas = sorted(por_loja.items(), key=lambda kv: kv[1], reverse=True)[:5]
        return r
