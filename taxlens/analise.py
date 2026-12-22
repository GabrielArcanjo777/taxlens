"""Categorização das compras e cálculo dos impostos do ano."""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from .banco import Repositorio
from .modelos import Compra, Nota

CATEGORIAS = ["mercado", "farmacia", "combustivel", "alimentacao", "vestuario",
              "eletronicos", "casa", "servicos", "outros"]

# Carga tributária aproximada no preço final, usada só para compras SEM nota (vindas do banco).
# São médias grosseiras na linha da tabela do IBPT (Lei 12.741/2012). Quando você tem notas
# suficientes de uma categoria, vale a média das suas próprias notas.
ALIQUOTAS_PADRAO = {
    "mercado": Decimal("0.22"), "farmacia": Decimal("0.30"), "combustivel": Decimal("0.38"),
    "alimentacao": Decimal("0.28"), "vestuario": Decimal("0.35"), "eletronicos": Decimal("0.40"),
    "casa": Decimal("0.35"), "servicos": Decimal("0.35"), "outros": Decimal("0.30"),
}
MIN_NOTAS_PARA_MEDIA = 3
FOLGA_VALOR = Decimal("0.05")  # nota e compra do banco são a mesma se o valor bater (±5 centavos)
FOLGA_DIAS = 1                 # ...e a data diferir no máximo 1 dia

# palavras no nome da loja -> categoria (ordem importa: a primeira que bater vence)
# espaço na frente ou atrás = palavra inteira (" RAIA" não pega "PRAIA")
REGRAS = [
    ("farmacia", ["DROGA", "FARMA", "PACHECO", " RAIA", "VENANCIO", "PAGUE MENOS"]),
    ("combustivel", ["POSTO", "COMBUST", "PETROBRAS", "IPIRANGA", "SHELL", "AUTO POSTO"]),
    ("mercado", ["SUPERMERC", "MERCADO", "ATACAD", "ASSAI", "GUANABARA", "PREZUNIC",
                 "CARREFOUR", "MUNDIAL", "HORTIFRUTI", "SENDAS", "EXTRA", "PAO DE ACUCAR"]),
    ("alimentacao", ["RESTAUR", "LANCH", "PIZZ", "BURGER", "PADARIA", "PANIF", " BAR ",
                     "CAFE", "SUBWAY", "MCDONALD", "BOB'S", "BOBS", "IFOOD"]),
    ("vestuario", ["CALCAD", "MODA", "CONFEC", "RENNER", "RIACHUELO", "C&A", " CEA ", "HERING", "CENTAURO"]),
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
    gasto_estimado: Decimal = Decimal("0")      # compras do banco sem nota
    tributos_estimados: Decimal = Decimal("0")
    qtd_compras_banco: int = 0
    meses_contracheque: int = 0
    por_categoria: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)  # cat -> (gasto, tributo)
    por_mes: dict[int, Decimal] = field(default_factory=dict)  # mês -> imposto total
    top_lojas: list[tuple[str, Decimal]] = field(default_factory=list)  # (loja, tributo)

    @property
    def total_impostos(self) -> Decimal:
        return self.tributos_compras + self.tributos_estimados + self.irrf + self.inss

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

        notas = self.repo.notas_do_ano(ano)
        for n in notas:
            r.qtd_notas += 1
            r.gasto_compras += n.valor_total
            r.tributos_compras += n.valor_tributos
            c = cat.categoria(n)
            por_cat[c][0] += n.valor_total
            por_cat[c][1] += n.valor_tributos
            por_mes[n.data_emissao.month] += n.valor_tributos
            por_loja[n.nome_loja] += n.valor_tributos

        aliquotas = aliquotas_estimadas(notas, cat)
        # na virada do ano a nota pode ser de 31/12 e o banco lançar em 01/01: cruza com os anos vizinhos
        vizinhos = (ano - 1, ano, ano + 1)
        compras = [c for a in vizinhos for c in self.repo.compras_do_ano(a)]
        todas_notas = [n for a in vizinhos for n in (notas if a == ano else self.repo.notas_do_ano(a))]
        for cp in compras_sem_nota(compras, todas_notas):
            if cp.data.year != ano:
                continue
            trib = (cp.valor * aliquotas[cp.categoria]).quantize(Decimal("0.01"))
            r.qtd_compras_banco += 1
            r.gasto_estimado += cp.valor
            r.tributos_estimados += trib
            por_cat[cp.categoria][0] += cp.valor
            por_cat[cp.categoria][1] += trib
            por_mes[cp.data.month] += trib
            por_loja[cp.descricao] += trib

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


def aliquotas_estimadas(notas: list[Nota], cat: Categorizador) -> dict[str, Decimal]:
    """Alíquota por categoria: média das suas notas (se houver o bastante) ou a padrão."""
    soma: dict[str, list] = defaultdict(lambda: [Decimal("0"), Decimal("0"), 0])
    for n in notas:
        if not n.valor_tributos:  # a nota não informou o imposto; não quer dizer que foi zero
            continue
        s = soma[cat.categoria(n)]
        s[0] += n.valor_total
        s[1] += n.valor_tributos
        s[2] += 1
    resultado = dict(ALIQUOTAS_PADRAO)
    for c, (total, trib, qtd) in soma.items():
        if qtd >= MIN_NOTAS_PARA_MEDIA and total > 0:
            resultado[c] = trib / total
    return resultado


def compras_sem_nota(compras: list[Compra], notas: list[Nota]) -> list[Compra]:
    """Tira as compras do banco que já têm nota importada (mesmo valor e data), para não contar duas vezes."""
    livres = list(notas)
    sobra = []
    for cp in compras:
        par = next((n for n in livres
                    if abs(n.valor_total - cp.valor) <= FOLGA_VALOR
                    and abs((n.data_emissao.date() - cp.data).days) <= FOLGA_DIAS), None)
        if par is None:
            sobra.append(cp)
        else:
            livres.remove(par)
    return sobra
