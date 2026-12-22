"""Tudo que aparece na tela: banner, tabelas, painéis e gráficos de barras no terminal."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from rich import box
from rich.console import Console, Group
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__
from .analise import Categorizador, ResumoAno
from .modelos import Nota

console = Console(highlight=False)

BANNER = r"""
████████╗ █████╗ ██╗  ██╗██╗     ███████╗███╗   ██╗███████╗
╚══██╔══╝██╔══██╗╚██╗██╔╝██║     ██╔════╝████╗  ██║██╔════╝
   ██║   ███████║ ╚███╔╝ ██║     █████╗  ██╔██╗ ██║███████╗
   ██║   ██╔══██║ ██╔██╗ ██║     ██╔══╝  ██║╚██╗██║╚════██║
   ██║   ██║  ██║██╔╝ ██╗███████╗███████╗██║ ╚████║███████║
   ╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝╚══════╝╚═╝  ╚═══╝╚══════╝
""".strip("\n")

# degradê: verde -> ciano -> violeta
CORES = [(0x00, 0xF5, 0xA0), (0x00, 0xD9, 0xF5), (0x7B, 0x61, 0xFF)]
DESTAQUE = "#00D9F5"
VERDE = "#00F5A0"
VIOLETA = "#7B61FF"

NOMES_CATEGORIA = {
    "mercado": "Mercado", "farmacia": "Farmácia", "combustivel": "Combustível",
    "alimentacao": "Alimentação", "vestuario": "Vestuário", "eletronicos": "Eletrônicos",
    "casa": "Casa", "servicos": "Serviços", "outros": "Outros",
}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def _cor(pos: float) -> str:
    """Cor do degradê na posição 0..1."""
    trecho = min(int(pos * (len(CORES) - 1)), len(CORES) - 2)
    local = pos * (len(CORES) - 1) - trecho
    a, b = CORES[trecho], CORES[trecho + 1]
    r, g, bl = (round(a[i] + (b[i] - a[i]) * local) for i in range(3))
    return f"#{r:02x}{g:02x}{bl:02x}"


def brl(valor: Decimal) -> str:
    v = valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    inteiro, _, centavos = f"{abs(v):,.2f}".partition(".")
    sinal = "-" if v < 0 else ""
    return f"{sinal}R$ {inteiro.replace(',', '.')},{centavos}"


def pct(valor: Decimal) -> str:
    return f"{valor.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%".replace(".", ",")


def barra(valor: Decimal, maximo: Decimal, largura: int = 24) -> Text:
    cheio = 0 if not maximo else round(float(valor / maximo) * largura)
    t = Text()
    for i in range(cheio):
        t.append("█", style=_cor(i / max(largura - 1, 1)))
    t.append("░" * (largura - cheio), style="grey23")
    return t


# ---------------------------------------------------------------- mensagens
# ok/aviso/erro recebem texto puro (pode vir de nota ou do usuário), então escapamos o markup
def ok(msg: str) -> None:
    console.print(f"[bold {VERDE}]✔[/] {escape(msg)}")


def aviso(msg: str) -> None:
    console.print(f"[bold yellow]![/] {escape(msg)}")


def erro(msg: str, dica: bool = False) -> None:
    extra = "  [grey50](digite ajuda)[/]" if dica else ""
    console.print(f"[bold red]✘[/] {escape(msg)}{extra}")


def info(msg: str) -> None:
    console.print(f"[{DESTAQUE}]›[/] {msg}")


# ---------------------------------------------------------------- telas
def banner(demo: bool = False) -> None:
    linhas = BANNER.splitlines()
    largura = max(len(linha) for linha in linhas)
    if console.width < largura + 2:  # terminal estreito: o desenho quebraria, usa só o nome
        linhas = ["T A X L E N S"]
        largura = len(linhas[0])
    console.print()
    for linha in linhas:
        t = Text("  ")
        for i, ch in enumerate(linha):
            t.append(ch, style=f"bold {_cor(i / (largura - 1))}")
        console.print(t)
    sub = Text("  ")
    sub.append(f"v{__version__}", style=f"bold {VIOLETA}")
    sub.append(" · quanto do seu dinheiro vira imposto", style="grey62")
    if demo:
        sub.append("  [modo demo: dados fictícios]", style="bold yellow")
    console.print(sub)
    console.print(
        "  [grey50]cole o link do QR Code ou arraste a foto do cupom para importar[/]\n"
        "  [grey50]digite[/] [bold]ajuda[/] [grey50]para ver os comandos ·[/] [bold]sair[/] [grey50]para fechar[/]\n"
    )


COMANDOS = [
    ("<cole o link ou arraste a foto>", "importa a nota direto, sem digitar nada antes"),
    ("sincronizar", "puxa sozinho as compras do banco (Open Finance) e os cupons da pasta"),
    ("banco conectar|status|desconectar", "liga o TaxLens ao Meu Pluggy (Open Finance, grátis)"),
    ("importar <foto|link|arquivo.html>", "importa uma NFC-e pelo QR Code (foto ou link) ou pela página salva"),
    ("contracheque <AAAA-MM> --bruto X --inss Y --irrf Z", "lança o salário e os descontos do mês"),
    ("resumo [ano]", "painel com tudo que você pagou de imposto no ano"),
    ("notas [ano]", "lista as notas importadas"),
    ("exportar [ano] [--arquivo x.csv]", "salva as notas em CSV (abre no Excel)"),
    ("categoria <cnpj> <categoria>", "corrige a categoria de uma loja"),
    ("remover <chave>", "apaga uma nota (pode ser só o final da chave que aparece em notas)"),
    ("limpar", "limpa a tela"),
    ("sair", "fecha o TaxLens"),
]


def ajuda() -> None:
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, header_style=f"bold {DESTAQUE}", pad_edge=False)
    t.add_column("comando", style="bold")
    t.add_column("o que faz", style="grey70")
    for cmd, desc in COMANDOS:
        t.add_row(escape(cmd), escape(desc))  # senão o Rich some com o "[ano]"
    console.print(t)
    console.print(f"  [grey50]categorias:[/] {', '.join(NOMES_CATEGORIA)}\n")


def mostrar_nota(n: Nota, categoria: str) -> None:
    corpo = Table.grid(padding=(0, 2))
    corpo.add_column(style="grey62")
    corpo.add_column()
    corpo.add_row("loja", f"[bold]{escape(n.nome_loja)}[/]")
    corpo.add_row("data", n.data_emissao.strftime("%d/%m/%Y %H:%M"))
    corpo.add_row("categoria", NOMES_CATEGORIA.get(categoria, categoria))
    corpo.add_row("itens", str(len(n.itens)))
    corpo.add_row("total", brl(n.valor_total))
    corpo.add_row(
        "impostos", f"[bold {VERDE}]{brl(n.valor_tributos)}[/] [grey62]({pct(n.percentual_tributos)} da compra)[/]"
    )
    console.print(Panel(corpo, title="[bold]nota importada[/]", title_align="left",
                        border_style=DESTAQUE, box=box.ROUNDED, expand=False))


def tabela_notas(notas: list[Nota], cat: Categorizador, ano: int) -> None:
    if not notas:
        info(f"nenhuma nota em {ano}. Cole aqui o link do QR Code ou arraste a foto do cupom para começar.")
        return
    t = Table(title=f"notas de {ano}", title_style=f"bold {DESTAQUE}", box=box.ROUNDED,
              border_style="grey37", header_style="bold")
    t.add_column("data")
    t.add_column("loja", max_width=32, overflow="ellipsis", no_wrap=True)
    t.add_column("categoria", style="grey70")
    t.add_column("total", justify="right")
    t.add_column("impostos", justify="right", style=VERDE)
    t.add_column("chave", style="grey50", no_wrap=True)
    for n in notas:
        t.add_row(n.data_emissao.strftime("%d/%m"), escape(n.nome_loja),
                  NOMES_CATEGORIA.get(cat.categoria(n), "?"), brl(n.valor_total),
                  brl(n.valor_tributos), f"…{n.chave[-8:]}")
    console.print(t)


def painel_resumo(r: ResumoAno) -> None:
    if not r.qtd_notas and not r.meses_contracheque and not r.qtd_compras_banco:
        info(f"sem dados em {r.ano}. Rode [bold]sincronizar[/], importe notas ou lance um contracheque.")
        return

    # ---- números grandes ----
    topo = Table.grid(padding=(0, 3))
    topo.add_column(style="grey62")
    topo.add_column(justify="right")
    topo.add_row("total pago em impostos", f"[bold {VERDE}]{brl(r.total_impostos)}[/]")
    if r.percentual_salario is not None:
        topo.add_row("do seu salário bruto", f"[bold]{pct(r.percentual_salario)}[/]")
        topo.add_row("dias trabalhando pro governo", f"[bold {VIOLETA}]{r.dias_trabalhando_pro_governo} de 365[/]")
    topo.add_row("", "")
    notas = "nota" if r.qtd_notas == 1 else "notas"
    meses = "mês" if r.meses_contracheque == 1 else "meses"
    if r.qtd_notas or not r.qtd_compras_banco:
        topo.add_row(f"nas compras com nota ({r.qtd_notas} {notas})", brl(r.tributos_compras))
    if r.qtd_compras_banco:
        compras = "compra" if r.qtd_compras_banco == 1 else "compras"
        topo.add_row(f"nas compras do banco ({r.qtd_compras_banco} {compras}, estimado)",
                     brl(r.tributos_estimados))
    topo.add_row(f"INSS ({r.meses_contracheque} {meses})", brl(r.inss))
    topo.add_row("imposto de renda", brl(r.irrf))
    gasto = r.gasto_compras + r.gasto_estimado
    if gasto:
        imposto = r.tributos_compras + r.tributos_estimados
        topo.add_row("de tudo que você comprou", pct(imposto / gasto * 100) + " era imposto")

    partes: list = [topo]

    # ---- por categoria ----
    if r.por_categoria:
        maior = max(v[1] for v in r.por_categoria.values())
        cats = Table.grid(padding=(0, 2))
        cats.add_column(style="grey70", min_width=12)
        cats.add_column()
        cats.add_column(justify="right")
        for c, (_, trib) in r.por_categoria.items():
            cats.add_row(NOMES_CATEGORIA.get(c, c), barra(trib, maior), brl(trib))
        partes += [Text(""), Text("imposto por categoria", style=f"bold {DESTAQUE}"), cats]

    # ---- por mês ----
    if r.por_mes:
        maior = max(r.por_mes.values())
        meses = Table.grid(padding=(0, 2))
        meses.add_column(style="grey70", min_width=12)
        meses.add_column()
        meses.add_column(justify="right")
        for m, v in r.por_mes.items():
            meses.add_row(MESES[m - 1], barra(v, maior), brl(v))
        partes += [Text(""), Text("imposto por mês (compras + contracheque)", style=f"bold {DESTAQUE}"), meses]

    # ---- lojas ----
    if r.top_lojas:
        lojas = Table.grid(padding=(0, 2))
        lojas.add_column(style="grey70", max_width=34, overflow="ellipsis", no_wrap=True)
        lojas.add_column(justify="right")
        for loja, v in r.top_lojas:
            lojas.add_row(escape(loja), brl(v))
        partes += [Text(""), Text("lojas onde mais foi imposto", style=f"bold {DESTAQUE}"), lojas]

    console.print(Panel(Group(*partes), title=f"[bold]raio-x {r.ano}[/]", title_align="left",
                        border_style=VIOLETA, box=box.ROUNDED, padding=(1, 2), expand=False))
    console.print("  [grey50]* tributos das compras = valor aproximado informado na nota (Lei 12.741/2012)[/]")
    if r.qtd_compras_banco:
        console.print("  [grey50]* compras do banco sem nota: imposto estimado pela categoria "
                      "(média das suas notas ou da tabela do IBPT)[/]")
    console.print()
