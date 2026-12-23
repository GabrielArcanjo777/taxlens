"""Liga a página ao TaxLens: recebe uma linha digitada e devolve a saída do terminal em HTML."""
import contextlib
import io
import json
from datetime import datetime
from pathlib import Path

from rich.console import Console

from taxlens import cli, ui
from taxlens.banco import Repositorio
from taxlens.demo import carregar_demo

FORA_DA_PAGINA = ("banco", "sincronizar", "importar")
LARGURA_DAS_NOTAS = 88  # com menos, as colunas da tabela somem
CONVITE = "aqui só dá para usar os dados de exemplo. Para ler suas notas, instale o TaxLens no computador."


class ConsoleDaPagina(Console):
    def status(self, *args, **kwargs):
        return contextlib.nullcontext()  # a animação usa outra thread, e o navegador só dá uma

    def clear(self, *args, **kwargs):
        """Quem limpa é a página."""


class Terminal:
    def __init__(self, pasta: str):
        self.pasta = Path(pasta)
        hoje = datetime.now()
        repo = Repositorio(self.pasta / "demo.db")
        carregar_demo(repo, hoje.year, max(hoje.month - 1, 1))
        self.app = cli.App(repo, self.pasta / "demo.db", demo=True)
        self.parser = cli.montar_parser()

    def rodar(self, linha: str, largura: int) -> str:
        linha = linha.strip()
        comando = linha.split()[0].lower() if linha else ""
        if comando == "notas":
            largura = max(largura, LARGURA_DAS_NOTAS)
        ui.console = ConsoleDaPagina(file=io.StringIO(), record=True, width=largura, highlight=False,
                                     force_terminal=True, color_system="truecolor")
        if comando in FORA_DA_PAGINA or cli.entrada_direta(linha):
            ui.aviso(CONVITE)
        elif linha and not cli.processar(self.app, self.parser, linha, demo=True):
            ui.info("para voltar ao começo, recarregue a página")
        html = ui.console.export_html(code_format="{code}", inline_styles=True)
        exportados = []
        for arquivo in sorted(self.pasta.glob("*.csv")):  # vira download na página
            exportados.append({"nome": arquivo.name, "texto": arquivo.read_text(encoding="utf-8")})
            arquivo.unlink()
        return json.dumps({"html": html, "arquivos": exportados})
