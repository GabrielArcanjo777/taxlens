"""Dados fictícios para testar o TaxLens e gravar o GIF sem expor suas notas reais."""

from __future__ import annotations

import random
from datetime import datetime
from decimal import Decimal

from .banco import Repositorio
from .modelos import Contracheque, Item, Nota, digito_verificador


def _chave(chave43: str) -> str:
    return chave43 + digito_verificador(chave43)


# (loja, cnpj, faixa de valor, % de imposto aproximado, compras por mês)
LOJAS = [
    ("SUPERMERCADO BOM PRECO LTDA", "10000000000101", (60, 320), 0.21, 4),
    ("ATACADAO DO POVO", "10000000000202", (120, 450), 0.19, 1),
    ("DROGARIA SAUDE MAIS", "10000000000303", (25, 140), 0.31, 1),
    ("AUTO POSTO RODOVIA", "10000000000404", (80, 200), 0.34, 2),
    ("LANCHONETE DO ZE", "10000000000505", (18, 60), 0.26, 3),
    ("PADARIA PAO QUENTE", "10000000000606", (8, 35), 0.24, 4),
    ("LOJA MODA JOVEM", "10000000000707", (60, 250), 0.35, 0),
    ("MAGAZINE ELETRO TOTAL", "10000000000808", (150, 1800), 0.40, 0),
]


def carregar_demo(repo: Repositorio, ano: int, ate_mes: int) -> int:
    # dados fictícios, não é criptografia
    rnd = random.Random(ano)  # nosec B311
    seq = 0
    with repo.lote():
        for mes in range(1, ate_mes + 1):
            repo.salvar_contracheque(Contracheque(f"{ano}-{mes:02d}", Decimal("2800.00"),
                                                  Decimal("0.00"), Decimal("229.41")))
            for loja, cnpj, (lo, hi), aliquota, vezes in LOJAS:
                vezes = vezes or (1 if rnd.random() < 0.25 else 0)
                for _ in range(vezes):
                    seq += 1
                    total = Decimal(str(round(rnd.uniform(lo, hi), 2)))
                    trib = (total * Decimal(str(aliquota + rnd.uniform(-0.03, 0.03)))).quantize(Decimal("0.01"))
                    dia = rnd.randint(1, 28)
                    chave = _chave(f"33{ano % 100:02d}{mes:02d}{cnpj}65001{seq:09d}1{seq:08d}")
                    repo.salvar_nota(Nota(chave, cnpj, loja,
                                          datetime(ano, mes, dia, rnd.randint(8, 21), rnd.randint(0, 59)),
                                          total, trib, origem="demo",
                                          itens=[Item("ITEM DEMONSTRACAO", Decimal("1"), total)]))
    return seq
