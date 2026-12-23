"""Linha de comando do TaxLens.

    taxlens                 -> abre o modo interativo (taxlens ›)
    taxlens resumo 2026     -> roda um comando direto
    taxlens --demo          -> abre com dados fictícios
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import getpass
import json
import os
import re
import shlex
import sqlite3
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from . import __version__, segredos, ui
from .analise import CATEGORIAS, CalculadoraImpostos, Categorizador
from .banco import NotaDuplicada, Repositorio, caminho_padrao
from .coletores import ColetorQRCode, ErroColeta, ErroDefinitivo
from .coletores.openfinance import UUID, ClientePluggy, ErroOpenFinance, compras
from .coletores.pasta import pendentes
from .demo import carregar_demo
from .modelos import VALOR_MAXIMO, Contracheque, dinheiro, expandir, so_digitos

WINDOWS = os.name == "nt"
PASTA_PADRAO = Path.home() / "TaxLens" / "cupons"
VALOR = re.compile(r"-?(\d{1,3}(\.\d{3})+(,\d{1,2})?|\d+([.,]\d{1,2})?)")  # 2800 | 2800,50 | 2800.50 | 2.800,50
FINAL_DA_CHAVE = 8  # quantos dígitos da chave aparecem no comando notas


class ErroUso(Exception):
    pass


class Parser(argparse.ArgumentParser):
    """ArgumentParser que não fecha o programa num erro (essencial no modo interativo)."""

    TRADUCOES = [
        (re.compile(r"argument comando: invalid choice: '([^']*)'.*", re.S), r"comando desconhecido: \1"),
        (re.compile(r"argument categoria: invalid choice: '([^']*)'.*", re.S),
         r"categoria inválida: \1 (use: " + ", ".join(CATEGORIAS) + ")"),
        (re.compile(r"argument acao: invalid choice: '([^']*)'.*", re.S),
         r"não entendi: banco \1 (use: conectar, status ou desconectar)"),
        (re.compile(r"argument (\S+): expected one argument"), r"faltou o valor de \1"),
        (re.compile(r"unrecognized arguments: (.*)"), r"não entendi: \1"),
        (re.compile(r"the following arguments are required: (.*)"), r"faltou informar: \1"),
        (re.compile(r"argument (\S+): invalid int value: '([^']*)'"), r"\1 precisa ser um número (recebi \2)"),
    ]

    def error(self, message):
        for padrao, troca in self.TRADUCOES:
            if padrao.match(message):
                message = padrao.sub(troca, message)
                break
        raise ErroUso(message)

    def exit(self, status=0, message=None):
        if message:
            if status == 0:
                ui.console.print(ui.escape(message.strip()))
            else:
                ui.erro(message.strip())
        raise ErroUso("")


def montar_parser() -> Parser:
    p = Parser(prog="taxlens", description="quanto do seu dinheiro vira imposto")
    p.add_argument("--version", action="version", version=f"taxlens {__version__}")
    p.add_argument("--db", help="arquivo do banco (padrão: ~/.taxlens/taxlens.db)")
    p.add_argument("--demo", action="store_true", help="usa dados fictícios")
    sub = p.add_subparsers(dest="comando")

    s = sub.add_parser("importar", help="importa NFC-e por foto do QR, link ou HTML salvo")
    s.add_argument("entradas", nargs="+", metavar="entrada")

    s = sub.add_parser("sincronizar", help="puxa as compras do banco (Open Finance) e os cupons da pasta")
    s.add_argument("pasta", nargs="?", help="pasta onde chegam as fotos (fica salva para as próximas vezes)")

    s = sub.add_parser("banco", help="liga o TaxLens às suas contas pelo Meu Pluggy (Open Finance)")
    s.add_argument("acao", choices=["conectar", "status", "desconectar"])

    s = sub.add_parser("contracheque", help="lança salário e descontos do mês")
    s.add_argument("mes", help="AAAA-MM")
    s.add_argument("--bruto", required=True)
    s.add_argument("--inss", default="0")
    s.add_argument("--irrf", "--ir", dest="irrf", default="0")

    for nome, ajuda in (("resumo", "painel com o imposto do ano"), ("notas", "lista as notas do ano")):
        s = sub.add_parser(nome, help=ajuda)
        s.add_argument("ano", nargs="?", type=int, default=datetime.now().year)

    s = sub.add_parser("exportar", help="exporta as notas do ano para CSV (abre no Excel)")
    s.add_argument("ano", nargs="?", type=int, default=datetime.now().year)
    s.add_argument("--arquivo", help="caminho do CSV (padrão: taxlens-<ano>.csv)")
    s.add_argument("--forcar", action="store_true", help="sobrescreve o arquivo se já existir")

    s = sub.add_parser("categoria", help="define a categoria de uma loja")
    s.add_argument("cnpj")
    s.add_argument("categoria", choices=CATEGORIAS)

    s = sub.add_parser("remover", help="apaga uma nota pela chave")
    s.add_argument("chave", help="chave inteira ou o final dela, como aparece em notas")
    return p


def _celula_csv(valor: str) -> str:
    """Evita injeção de fórmula no Excel (nome de loja começando com =, +, - ou @)."""
    return "'" + valor if valor[:1] in ("=", "+", "-", "@", "\t", "\r") else valor


def _decimal_br(v: Decimal) -> str:
    return f"{v:.2f}".replace(".", ",")


def _valor(nome: str, texto: str) -> Decimal:
    """Valor digitado pelo usuário. Recusa o que não é número em vez de gravar zero calado."""
    limpo = texto.replace("R$", "").strip()
    if not VALOR.fullmatch(limpo):
        raise ErroUso(f"não entendi o valor de {nome}: {texto} (exemplo: 2800 ou 2.800,50)")
    valor = dinheiro(limpo)
    if valor > VALOR_MAXIMO:
        raise ErroUso(f"o valor de {nome} é grande demais: confira")
    return valor


@contextlib.contextmanager
def _sem_historico():
    """O que for digitado aqui dentro não vai para o arquivo de histórico."""
    try:
        import readline
    except ImportError:  # Windows
        yield
        return
    readline.set_auto_history(False)
    try:
        yield
    finally:
        readline.set_auto_history(True)


# ---------------------------------------------------------------- comandos
class App:
    def __init__(self, repo: Repositorio, caminho: Path, demo: bool = False):
        self.repo = repo
        self.caminho = caminho
        self.demo = demo
        self.coletor = ColetorQRCode()
        self.falhou = False  # algum erro que não interrompe o comando; vira código de saída 1

    def executar(self, args: argparse.Namespace) -> None:
        getattr(self, f"cmd_{args.comando}")(args)

    def _salvar(self, notas, cat: Categorizador) -> int:
        """Salva e mostra as notas; devolve quantas eram novas."""
        novas = 0
        for n in notas:
            try:
                self.repo.salvar_nota(n)
            except NotaDuplicada:
                ui.aviso(f"essa nota já estava importada ({n.nome_loja}, {n.data_emissao:%d/%m/%Y})")
                continue
            ui.mostrar_nota(n, cat.categoria(n))
            if not n.valor_tributos:
                ui.aviso("essa nota não informa o imposto: ela entra no resumo com R$ 0,00 de tributos")
            novas += 1
        return novas

    def cmd_importar(self, args):
        cat = Categorizador(self.repo.categorias_manuais())
        for entrada in args.entradas:
            with ui.console.status(f"[{ui.DESTAQUE}]consultando a nota…", spinner="dots"):
                try:
                    notas = self.coletor.coletar(entrada)
                except ErroColeta as e:
                    ui.erro(str(e))
                    self.falhou = True
                    continue
            self._salvar(notas, cat)

    def _sem_demo(self) -> None:
        if self.demo:
            raise ErroUso("no modo demo não dá para usar seus dados reais. Abra o taxlens sem --demo.")

    # ---------- Open Finance ----------
    def _itens_pluggy(self) -> list[str]:
        try:
            return list(json.loads(self.repo.config("pluggy_itens") or "[]"))
        except ValueError:
            return []

    def cmd_banco(self, args):
        self._sem_demo()
        getattr(self, f"_banco_{args.acao}")()

    def _banco_conectar(self):
        ui.console.print(
            "\n  [bold]Conectar seus bancos (Open Finance, grátis)[/]\n"
            "  1. Crie sua conta em [bold]https://meu.pluggy.ai[/] e conecte seus bancos e cartões.\n"
            "  2. Entre em [bold]https://dashboard.pluggy.ai[/] com a mesma conta, conecte o MeuPluggy\n"
            "     pelo app Demo e copie o [bold]Client ID[/], o [bold]Client Secret[/] (em Applications)\n"
            "     e o [bold]ID de cada conexão[/] (clicando nela na página Demo).\n"
            "  O Client Secret fica no cofre do sistema (Gerenciador de Credenciais do Windows), não em arquivo.\n"
        )
        with _sem_historico():
            client_id = input("  Client ID: ").strip()
            secret = getpass.getpass("  Client Secret (não aparece enquanto digita): ").strip()
            itens = [i for i in re.split(r"[,;\s]+", input("  IDs das conexões (separe por vírgula): ")) if i]
        if not client_id or not secret or not itens:
            raise ErroUso("faltou informar Client ID, Client Secret ou as conexões")
        invalidos = [i for i in itens if not UUID.match(i)]
        if invalidos:
            raise ErroUso(f"ID de conexão inválido: {invalidos[0]} (formato xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx)")
        cliente = ClientePluggy(client_id, secret)
        with ui.console.status(f"[{ui.DESTAQUE}]testando o acesso ao Meu Pluggy…", spinner="dots"):
            try:
                nomes = [str((cliente.item(i).get("connector") or {}).get("name") or i) for i in itens]
            except ErroOpenFinance as e:
                raise ErroUso(str(e)) from None
        try:
            segredos.salvar(client_id, secret)
        except segredos.ErroCofre as e:
            raise ErroUso(str(e)) from None
        self.repo.definir_config("pluggy_itens", json.dumps(itens))
        self.repo.remover_config("pluggy_ultima")  # um banco novo precisa puxar o ano inteiro, não só 10 dias
        ui.ok(f"conectado: {', '.join(nomes)}. Agora é só rodar: sincronizar")

    def _banco_status(self):
        itens = self._itens_pluggy()
        if not itens or not segredos.obter():
            ui.info("nenhum banco conectado. Use: [bold]banco conectar[/]")
            return
        ultima = self.repo.config("pluggy_ultima") or "nunca"
        ui.info(f"{len(itens)} {'conexão' if len(itens) == 1 else 'conexões'} no Meu Pluggy · "
                f"última sincronização: {ui.escape(ultima)}")

    def _banco_desconectar(self):
        segredos.apagar()
        for chave in ("pluggy_itens", "pluggy_ultima"):
            self.repo.remover_config(chave)
        ui.ok("banco desconectado. As compras já puxadas continuam no seu banco local.")

    def _sincronizar_banco(self) -> None:
        cred = segredos.obter()
        itens = self._itens_pluggy()
        ultima = self.repo.config("pluggy_ultima")
        # repassa 10 dias para pegar compras que o banco lança atrasado
        desde = date.fromisoformat(ultima) - timedelta(days=10) if ultima else date.today() - timedelta(days=365)
        with ui.console.status(f"[{ui.DESTAQUE}]puxando suas compras do Open Finance…", spinner="dots"):
            try:
                lista, bancos, sem_categoria = compras(ClientePluggy(*cred), itens, desde)
            except ErroOpenFinance as e:
                ui.erro(str(e))
                return
        novas = self.repo.salvar_compras(lista)
        self.repo.definir_config("pluggy_ultima", date.today().isoformat())
        ui.ok(f"{novas} {'compra nova' if novas == 1 else 'compras novas'} do banco "
              f"({', '.join(bancos)}). Veja em: resumo")
        if sem_categoria:
            ui.info(f"{sem_categoria} {'gasto veio' if sem_categoria == 1 else 'gastos vieram'} sem categoria e "
                    "ficaram de fora: sem ela não dá para saber se é compra ou transferência. "
                    "A categoria pode depender do seu plano na Pluggy.")

    # ---------- pasta de cupons ----------
    def _pasta_cupons(self, informada: str | None) -> Path | None:
        if informada:
            pasta = expandir(informada.strip().strip("\"'")).resolve()
            if not pasta.is_dir():
                raise ErroUso(f"a pasta {pasta} não existe")
            self.repo.definir_config("pasta_cupons", str(pasta))
            return pasta
        salva = self.repo.config("pasta_cupons")
        if salva:
            if not Path(salva).is_dir():
                raise ErroUso(f"a pasta de cupons {salva} sumiu. Informe outra: sincronizar <pasta>")
            return Path(salva)
        return PASTA_PADRAO if PASTA_PADRAO.is_dir() else None

    def cmd_sincronizar(self, args):
        self._sem_demo()
        tem_banco = bool(self._itens_pluggy() and segredos.obter())
        pasta = self._pasta_cupons(args.pasta)
        if not tem_banco and pasta is None:
            ui.info("nada configurado ainda. Para puxar tudo sozinho conecte seu banco: [bold]banco conectar[/]\n"
                    "  (ou use uma pasta de cupons: [bold]sincronizar <pasta>[/])")
            return
        if tem_banco:
            self._sincronizar_banco()
        if pasta is not None:
            self._sincronizar_pasta(pasta)

    def _sincronizar_pasta(self, pasta: Path) -> None:
        fila = pendentes(pasta, self.repo.ids_processados())
        if not fila:
            ui.info(f"nada novo em {ui.escape(str(pasta))}")
            return
        cat = Categorizador(self.repo.categorias_manuais())
        novas, problemas = 0, []
        for i, item in enumerate(fila, 1):
            rotulo = f"[{ui.DESTAQUE}]lendo {ui.escape(item.nome)} ({i}/{len(fila)})…"
            with ui.console.status(rotulo, spinner="dots"):
                try:
                    notas = self.coletor.coletar(item.entrada)
                except ErroDefinitivo as e:  # não adianta tentar de novo: marca e segue
                    self.repo.marcar_processado(item.id, item.nome, f"ignorado: {e}")
                    problemas.append(f"{item.nome}: {e}")
                    continue
                except ErroColeta as e:  # SEFAZ fora do ar etc.: tenta de novo na próxima
                    problemas.append(f"{item.nome}: {e} (tento de novo na próxima)")
                    continue
            novas += self._salvar(notas, cat)
            self.repo.marcar_processado(item.id, item.nome, "ok")
        ui.ok(f"{novas} {'nota nova' if novas == 1 else 'notas novas'} de {len(fila)} "
              f"{'arquivo' if len(fila) == 1 else 'arquivos'} em {pasta}")
        for p in problemas:
            ui.aviso(p)

    def cmd_contracheque(self, args):
        try:
            data = datetime.strptime(args.mes.strip(), "%Y-%m")
        except ValueError:
            raise ErroUso("mês no formato AAAA-MM, ex: 2026-09") from None
        if not 2000 <= data.year <= datetime.now().year + 1:
            raise ErroUso("ano do contracheque fora do intervalo esperado")
        mes = data.strftime("%Y-%m")  # "2026-9" e "2026-09" são o mesmo mês
        c = Contracheque(mes, _valor("--bruto", args.bruto), _valor("--irrf", args.irrf), _valor("--inss", args.inss))
        if c.salario_bruto <= 0:
            raise ErroUso("o salário bruto precisa ser maior que zero")
        if c.irrf < 0 or c.inss < 0:
            raise ErroUso("INSS e IR não podem ser negativos")
        if c.total_descontos > c.salario_bruto:
            raise ErroUso("INSS + IR maior que o salário bruto: confira os valores")
        self.repo.salvar_contracheque(c)
        ui.ok(f"contracheque de {mes} salvo: bruto {ui.brl(c.salario_bruto)}, "
              f"INSS {ui.brl(c.inss)}, IR {ui.brl(c.irrf)}")

    def cmd_resumo(self, args):
        ui.painel_resumo(CalculadoraImpostos(self.repo).resumo(args.ano))

    def cmd_notas(self, args):
        ui.tabela_notas(self.repo.notas_do_ano(args.ano),
                        Categorizador(self.repo.categorias_manuais()), args.ano)

    def cmd_exportar(self, args):
        notas = self.repo.notas_do_ano(args.ano)
        if not notas:
            ui.info(f"nenhuma nota em {args.ano} para exportar.")
            return
        destino = expandir(args.arquivo or f"taxlens-{args.ano}.csv")
        if destino.suffix.lower() != ".csv":
            raise ErroUso("o arquivo precisa terminar em .csv")
        if destino.exists() and not args.forcar:
            raise ErroUso(f"{destino} já existe (use --forcar para sobrescrever)")
        if not destino.parent.is_dir():
            raise ErroUso(f"a pasta {destino.parent} não existe")
        cat = Categorizador(self.repo.categorias_manuais())
        # utf-8-sig + ';' = abre certinho no Excel em português
        try:
            f = destino.open("w", newline="", encoding="utf-8-sig")
        except OSError as e:  # no Windows, o Excel aberto segura o arquivo
            raise ErroUso(f"não consegui gravar {destino} ({type(e).__name__}): ele está aberto no Excel?") from None
        with f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["data", "loja", "cnpj", "categoria", "total", "tributos", "percentual", "chave"])
            for n in notas:
                w.writerow([n.data_emissao.strftime("%d/%m/%Y %H:%M"), _celula_csv(n.nome_loja),
                            n.cnpj_emitente, cat.categoria(n), _decimal_br(n.valor_total),
                            _decimal_br(n.valor_tributos), _decimal_br(n.percentual_tributos), n.chave])
        ui.ok(f"{len(notas)} {'nota exportada' if len(notas) == 1 else 'notas exportadas'} para {destino}")

    def cmd_categoria(self, args):
        cnpj = so_digitos(args.cnpj)
        if len(cnpj) != 14:
            raise ErroUso("CNPJ precisa ter 14 dígitos")
        self.repo.definir_categoria(cnpj, args.categoria)
        ui.ok(f"lojas com CNPJ {cnpj} agora são {ui.NOMES_CATEGORIA[args.categoria]}")

    def cmd_remover(self, args):
        chave = so_digitos(args.chave)
        if len(chave) < FINAL_DA_CHAVE:
            raise ErroUso(f"informe a chave ou pelo menos os {FINAL_DA_CHAVE} últimos dígitos (veja em: notas)")
        achadas = self.repo.chaves_com_final(chave)
        if not achadas:
            raise ErroUso("não achei nota com essa chave")
        if len(achadas) > 1:
            raise ErroUso(f"{len(achadas)} notas terminam com {chave}: informe a chave inteira (ela sai no exportar)")
        self.repo.remover_nota(achadas[0])
        ui.ok("nota removida")


# ---------------------------------------------------------------- modo interativo
COMANDOS_SHELL = ["importar", "sincronizar", "banco", "contracheque", "resumo", "notas", "exportar", "categoria",
                  "remover", "ajuda", "limpar", "sair"]


def _configurar_readline() -> bool:
    """Histórico (setas) e Tab para completar. Devolve False se não houver readline (Windows)."""
    try:
        import readline
    except ImportError:
        return False
    hist = Path.home() / ".taxlens" / "historico"
    try:
        hist.parent.mkdir(parents=True, exist_ok=True)
        if hist.exists():
            readline.read_history_file(hist)
        readline.set_history_length(500)
        import atexit

        def salvar():
            readline.write_history_file(hist)
            if os.name == "posix":
                os.chmod(hist, 0o600)

        atexit.register(salvar)
    except OSError:
        pass

    def completar(texto, estado):
        opcoes = [c for c in COMANDOS_SHELL if c.startswith(texto)]
        return opcoes[estado] if estado < len(opcoes) else None

    readline.set_completer(completar)
    readline.parse_and_bind("tab: complete")
    return True


def dividir_linha(linha: str) -> list[str]:
    """shlex respeitando caminhos do Windows (C:\\Users\\...)."""
    if not WINDOWS:
        return shlex.split(linha)
    partes = shlex.split(linha, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in partes]


def entrada_direta(linha: str) -> str | None:
    """Link ou arquivo colado/arrastado no terminal sem o comando: vira um importar."""
    s = linha.strip().strip("\"'")
    if s.lower().startswith(("http://", "https://")):
        return s
    candidatos = [s] if WINDOWS else [s, re.sub(r"\\(.)", r"\1", s)]  # o Mac cola "minha\ nota.html"
    for c in candidatos:
        with contextlib.suppress(OSError, ValueError):
            if expandir(c).is_file():
                return c
    return None


def ler_comando(demo: bool, tem_readline: bool) -> str:
    sufixo = " (demo)" if demo else ""
    if tem_readline:
        # \001 e \002 avisam o readline que as cores não ocupam espaço na linha
        prompt = (f"\001\033[1;38;2;0;217;245m\002taxlens\001\033[0m\002{sufixo} "
                  f"\001\033[1;38;2;123;97;255m\002›\001\033[0m\002 ")
        return input(prompt)
    ui.console.print(f"[bold {ui.DESTAQUE}]taxlens[/]{sufixo} [bold {ui.VIOLETA}]›[/] ", end="")
    return input()


def processar(app: App, parser: Parser, linha: str, demo: bool) -> bool:
    """Roda uma linha digitada no modo interativo. Devolve False quando a pessoa pede para sair."""
    cmd = linha.split()[0].lower()
    if cmd in ("sair", "exit", "quit"):
        return False
    if cmd in ("ajuda", "help", "?"):
        ui.ajuda()
        return True
    if cmd in ("limpar", "clear", "cls"):
        ui.console.clear()
        ui.banner(demo)
        return True
    try:
        if entrada := entrada_direta(linha):
            args = argparse.Namespace(comando="importar", entradas=[entrada])
        else:
            args = parser.parse_args(dividir_linha(linha))
        if args.comando:
            app.executar(args)
    except ErroUso as e:
        if str(e):
            ui.erro(str(e), dica=True)
    except ValueError as e:  # aspas não fechadas etc.
        ui.erro(f"não entendi o comando ({e})")
    except KeyboardInterrupt:
        print()
    return True


def shell(app: App, parser: Parser, demo: bool) -> None:
    ui.banner(demo)
    tem_readline = _configurar_readline()
    while True:
        try:
            # o PowerShell 5.1 manda um BOM no começo da entrada redirecionada
            linha = ler_comando(demo, tem_readline).replace("﻿", "").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not linha:
            continue
        if not processar(app, parser, linha, demo):
            break
    ui.console.print(f"  [grey50]até mais. seus dados ficam em[/] {ui.escape(str(app.caminho))}\n")


def main(argv: list[str] | None = None) -> int:
    if WINDOWS:  # acentos e caracteres do banner também quando a saída vai pra arquivo/pipe
        for fluxo in (sys.stdout, sys.stderr):
            with contextlib.suppress(AttributeError, ValueError):
                fluxo.reconfigure(encoding="utf-8")

    parser = montar_parser()
    try:
        args = parser.parse_args(argv)
    except ErroUso as e:
        if str(e):
            ui.erro(str(e))
        return 0 if not str(e) else 2

    if args.demo:
        caminho = caminho_padrao().with_name("demo.db")
    elif args.db:
        caminho = expandir(args.db)
    else:
        caminho = caminho_padrao()
    try:
        repo = Repositorio(caminho)
    except (OSError, sqlite3.Error) as e:
        ui.erro(f"não consegui abrir o banco {caminho} ({e})")
        return 2
    hoje = datetime.now()
    if args.demo and hoje.year not in repo.anos_com_dados():
        carregar_demo(repo, hoje.year, max(hoje.month - 1, 1))

    app = App(repo, caminho, demo=args.demo)
    try:
        if args.comando:
            app.executar(args)
        else:
            shell(app, parser, args.demo)
    except ErroUso as e:
        if str(e):
            ui.erro(str(e))
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        repo.fechar()
    return 1 if args.comando and app.falhou else 0


if __name__ == "__main__":
    sys.exit(main())
