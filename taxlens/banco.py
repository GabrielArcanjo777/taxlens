"""Repositório SQLite local. Nada sai do computador do usuário."""

from __future__ import annotations

import contextlib
import os
import sqlite3
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .modelos import Compra, Contracheque, Item, Nota

SCHEMA = """
CREATE TABLE IF NOT EXISTS nota (
    chave           TEXT PRIMARY KEY,
    cnpj_emitente   TEXT NOT NULL,
    nome_loja       TEXT NOT NULL,
    data_emissao    TEXT NOT NULL,
    valor_total     TEXT NOT NULL,
    valor_tributos  TEXT NOT NULL,
    modelo          TEXT NOT NULL DEFAULT '65',
    origem          TEXT NOT NULL DEFAULT 'qrcode'
);
CREATE TABLE IF NOT EXISTS item (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    chave_nota  TEXT NOT NULL REFERENCES nota(chave) ON DELETE CASCADE,
    descricao   TEXT NOT NULL,
    quantidade  TEXT NOT NULL,
    valor       TEXT NOT NULL,
    codigo      TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS categoria_loja (
    cnpj       TEXT PRIMARY KEY,
    categoria  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS arquivo_processado (
    id         TEXT PRIMARY KEY,
    nome       TEXT NOT NULL,
    quando     TEXT NOT NULL,
    resultado  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS compra (
    id               TEXT PRIMARY KEY,
    data             TEXT NOT NULL,
    descricao        TEXT NOT NULL,
    valor            TEXT NOT NULL,
    categoria_banco  TEXT NOT NULL,
    categoria        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS config (
    chave  TEXT PRIMARY KEY,
    valor  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contracheque (
    mes            TEXT PRIMARY KEY,
    salario_bruto  TEXT NOT NULL,
    irrf           TEXT NOT NULL,
    inss           TEXT NOT NULL
);
"""


def caminho_padrao() -> Path:
    if env := os.environ.get("TAXLENS_DB"):
        return Path(env)
    return Path.home() / ".taxlens" / "taxlens.db"


class NotaDuplicada(Exception):
    pass


def _proteger(caminho: Path, pasta_do_taxlens: bool) -> None:
    """No Linux/macOS deixa o banco legível só pelo dono (no Windows o perfil já é privado).

    A pasta só é fechada quando é do TaxLens: com --db numa pasta que já existia, ela pode ser compartilhada.
    """
    if os.name != "posix":
        return
    try:
        if pasta_do_taxlens:
            os.chmod(caminho.parent, 0o700)
        os.chmod(caminho, 0o600)
    except OSError:
        pass


class Repositorio:
    def __init__(self, caminho: str | Path | None = None):
        caminho = Path(caminho) if caminho else caminho_padrao()
        em_disco = str(caminho) != ":memory:"
        if em_disco:
            pasta_do_taxlens = not caminho.parent.exists() or caminho.parent == Path.home() / ".taxlens"
            caminho.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(caminho))
        if em_disco:
            _proteger(caminho, pasta_do_taxlens)
        try:
            self.con.execute("PRAGMA foreign_keys = ON")
            self.con.executescript(SCHEMA)
        except sqlite3.Error:  # o arquivo não é um banco SQLite
            self.con.close()
            raise
        self._em_lote = False

    @contextlib.contextmanager
    def lote(self) -> Iterator[None]:
        """Agrupa várias gravações numa transação só (no Windows cada commit custa caro)."""
        self._em_lote = True
        try:
            with self.con:
                yield
        finally:
            self._em_lote = False

    def _transacao(self) -> contextlib.AbstractContextManager:
        return contextlib.nullcontext() if self._em_lote else self.con

    # ---------- notas ----------
    def salvar_nota(self, nota: Nota) -> None:
        if self.con.execute("SELECT 1 FROM nota WHERE chave = ?", (nota.chave,)).fetchone():
            raise NotaDuplicada(nota.chave)
        with self._transacao():
            self.con.execute(
                "INSERT INTO nota VALUES (?,?,?,?,?,?,?,?)",
                (nota.chave, nota.cnpj_emitente, nota.nome_loja,
                 nota.data_emissao.isoformat(), str(nota.valor_total),
                 str(nota.valor_tributos), nota.modelo, nota.origem),
            )
            self.con.executemany(
                "INSERT INTO item (chave_nota, descricao, quantidade, valor, codigo) VALUES (?,?,?,?,?)",
                [(nota.chave, i.descricao, str(i.quantidade), str(i.valor), i.codigo) for i in nota.itens],
            )

    def remover_nota(self, chave: str) -> bool:
        with self._transacao():
            cur = self.con.execute("DELETE FROM nota WHERE chave = ?", (chave,))
        return cur.rowcount > 0

    def chaves_com_final(self, final: str) -> list[str]:
        return [r[0] for r in self.con.execute("SELECT chave FROM nota WHERE substr(chave, -length(?)) = ?",
                                               (final, final))]

    def notas_do_ano(self, ano: int) -> list[Nota]:
        linhas = self.con.execute(
            "SELECT * FROM nota WHERE substr(data_emissao, 1, 4) = ? ORDER BY data_emissao",
            (str(ano),),
        ).fetchall()
        notas = []
        for chave, cnpj, loja, data, total, trib, modelo, origem in linhas:
            itens = [
                Item(descricao=d, quantidade=Decimal(q), valor=Decimal(v), codigo=c)
                for d, q, v, c in self.con.execute(
                    "SELECT descricao, quantidade, valor, codigo FROM item WHERE chave_nota = ? ORDER BY id",
                    (chave,),
                )
            ]
            notas.append(Nota(chave, cnpj, loja, datetime.fromisoformat(data),
                              Decimal(total), Decimal(trib), modelo, origem, itens))
        return notas

    def anos_com_dados(self) -> list[int]:
        anos = {int(r[0]) for r in self.con.execute("SELECT DISTINCT substr(data_emissao,1,4) FROM nota")}
        anos |= {int(r[0]) for r in self.con.execute("SELECT DISTINCT substr(mes,1,4) FROM contracheque")}
        anos |= {int(r[0]) for r in self.con.execute("SELECT DISTINCT substr(data,1,4) FROM compra")}
        return sorted(anos)

    # ---------- contracheques ----------
    def salvar_contracheque(self, c: Contracheque) -> None:
        with self._transacao():
            self.con.execute(
                "INSERT OR REPLACE INTO contracheque VALUES (?,?,?,?)",
                (c.mes, str(c.salario_bruto), str(c.irrf), str(c.inss)),
            )

    def contracheques_do_ano(self, ano: int) -> list[Contracheque]:
        return [
            Contracheque(m, Decimal(b), Decimal(i), Decimal(s))
            for m, b, i, s in self.con.execute(
                "SELECT * FROM contracheque WHERE substr(mes,1,4) = ? ORDER BY mes", (str(ano),)
            )
        ]

    # ---------- categorias ----------
    def definir_categoria(self, cnpj: str, categoria: str) -> None:
        with self._transacao():
            self.con.execute("INSERT OR REPLACE INTO categoria_loja VALUES (?,?)", (cnpj, categoria))

    def categorias_manuais(self) -> dict[str, str]:
        return dict(self.con.execute("SELECT cnpj, categoria FROM categoria_loja"))

    # ---------- sincronização ----------
    def ids_processados(self) -> set[str]:
        return {r[0] for r in self.con.execute("SELECT id FROM arquivo_processado")}

    def marcar_processado(self, ident: str, nome: str, resultado: str) -> None:
        with self._transacao():
            self.con.execute(
                "INSERT OR REPLACE INTO arquivo_processado VALUES (?,?,?,?)",
                (ident, nome, datetime.now().isoformat(timespec="seconds"), resultado),
            )

    # ---------- compras do banco (Open Finance) ----------
    def salvar_compras(self, compras: list[Compra]) -> int:
        """Grava (ou atualiza) as compras; devolve quantas eram novas."""
        existentes = {r[0] for r in self.con.execute("SELECT id FROM compra")}
        with self._transacao():
            self.con.executemany(
                "INSERT OR REPLACE INTO compra VALUES (?,?,?,?,?,?)",
                [(c.id, c.data.isoformat(), c.descricao, str(c.valor), c.categoria_banco, c.categoria)
                 for c in compras],
            )
        return sum(1 for c in compras if c.id not in existentes)

    def compras_do_ano(self, ano: int) -> list[Compra]:
        return [
            Compra(i, date.fromisoformat(d), desc, Decimal(v), cb, c)
            for i, d, desc, v, cb, c in self.con.execute(
                "SELECT * FROM compra WHERE substr(data, 1, 4) = ? ORDER BY data", (str(ano),)
            )
        ]

    # ---------- configurações ----------
    def config(self, chave: str) -> str | None:
        linha = self.con.execute("SELECT valor FROM config WHERE chave = ?", (chave,)).fetchone()
        return linha[0] if linha else None

    def definir_config(self, chave: str, valor: str) -> None:
        with self._transacao():
            self.con.execute("INSERT OR REPLACE INTO config VALUES (?,?)", (chave, valor))

    def remover_config(self, chave: str) -> None:
        with self._transacao():
            self.con.execute("DELETE FROM config WHERE chave = ?", (chave,))

    def fechar(self) -> None:
        self.con.close()
