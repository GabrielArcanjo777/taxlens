"""Coletor Open Finance: puxa sozinho as compras das suas contas e cartões pelo Meu Pluggy.

Por que: no RJ não existe site onde o consumidor veja as NFC-e do próprio CPF. Mas toda compra
passa pelo banco. O Meu Pluggy (gratuito para uso pessoal, autorizado pelo Banco Central)
conecta seus bancos via Open Finance e libera uma API só sua. O TaxLens lê as compras dali e
estima o imposto de cada uma pela categoria (o valor exato vem das notas, quando houver).

Segurança:
  - só fala com https://api.pluggy.ai (sem seguir redirecionamentos);
  - limite de tempo e de tamanho em cada resposta;
  - Client ID/Secret ficam no cofre do sistema (Windows Credential Manager / Keychain), nunca no banco.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal, InvalidOperation

from ..modelos import Compra, limpar_texto
from .base import ErroColeta

API = "https://api.pluggy.ai"
TIMEOUT = 30
MAX_RESPOSTA = 10 * 1024 * 1024  # 10 MB
MAX_PAGINAS = 200
UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

# categoria da Pluggy (em inglês, minúsculas) -> categoria do TaxLens. A primeira que bater vence.
# comparação pelo início das palavras ("fee" não pega "coffee", "taxes" não pega "taxi")
# com espaço no fim = palavra inteira ("rent " não pega "rental")
NAO_E_CONSUMO = ["income", "salary", "transfer", "investment", "loan", "financing", "credit card",
                 "taxes", "fee", "interest", "insurance", "rent ", "donation", "gambling", "same person",
                 "pension", "withdraw", "retirement", "entrepreneurial", "government aid", "mutual fund", "margin ",
                 "late payment", "pix ", "ted ", "doc ", "bank slip", "legal obligation", "blocked balance",
                 "alimony", "lottery", "online bet", "tax on", "land and building tax", "traffic ticket"]
MAPA_CATEGORIAS = [
    ("farmacia", ["pharmac", "drugstore"]),
    ("combustivel", ["gas station", "fuel", "gasoline"]),
    ("mercado", ["groceries", "grocery", "supermarket"]),
    ("alimentacao", ["restaurant", "food", "eating", "bakery", "coffee", "delivery", "bars"]),
    ("vestuario", ["clothing", "apparel", "shoes", "fashion"]),
    ("eletronicos", ["electronic"]),
    ("casa", ["home", "furniture", "construction", "house"]),
    ("servicos", ["telecom", "internet", "phone", "mobile", "electricity", "energy", "water", "utilities",
                  "streaming", "digital service"]),
]


class ErroOpenFinance(ErroColeta):
    pass


def _tem(texto: str, palavras: list[str]) -> bool:
    return any(re.search(r"\b" + re.escape(p), texto) for p in palavras)


def categoria_taxlens(categoria_banco: str) -> str | None:
    """None = não é consumo (transferência, salário, investimento...)."""
    c = (categoria_banco or "").lower() + " "
    if not c.strip() or _tem(c, NAO_E_CONSUMO):
        return None
    for nossa, palavras in MAPA_CATEGORIAS:
        if _tem(c, palavras):
            return nossa
    return "outros"


def para_compra(t: dict) -> Compra | None:
    """Transação da Pluggy -> Compra, ou None se não for uma compra."""
    if t.get("type") != "DEBIT" or t.get("status", "POSTED") != "POSTED":
        return None
    categoria = categoria_taxlens(t.get("category") or "")
    if categoria is None:
        return None
    try:
        # compra no exterior: amount vem na moeda original e amountInAccountCurrency em reais
        bruto = t["amount"] if t.get("amountInAccountCurrency") is None else t["amountInAccountCurrency"]
        valor = abs(Decimal(str(bruto))).quantize(Decimal("0.01"))
        dia = date.fromisoformat(str(t["date"])[:10])
        ident = str(t["id"])
    except (KeyError, InvalidOperation, ValueError):
        return None
    if valor <= 0:
        return None
    descricao = limpar_texto(t.get("description") or t.get("descriptionRaw") or "compra", 120)
    return Compra(ident, dia, descricao, valor, limpar_texto(t.get("category") or "", 60), categoria)


class ClientePluggy:
    def __init__(self, client_id: str, client_secret: str, sessao=None):
        import requests

        self._id = client_id
        self._secret = client_secret
        self._sessao = sessao or requests.Session()
        self._chave: str | None = None

    def _pedir(self, metodo: str, caminho: str, **kw) -> dict:
        import requests

        if self._chave is None and caminho != "/auth":
            self.autenticar()
        cabecalhos = {"Accept": "application/json"}
        if self._chave:
            cabecalhos["X-API-KEY"] = self._chave
        try:
            with self._sessao.request(metodo, API + caminho, headers=cabecalhos, timeout=TIMEOUT,
                                      allow_redirects=False, stream=True, **kw) as r:
                if r.status_code in (401, 403):
                    raise ErroOpenFinance("o Meu Pluggy recusou o acesso: confira o Client ID/Secret "
                                          "(taxlens banco conectar)")
                if r.status_code == 404:
                    raise ErroOpenFinance("conexão não encontrada no Meu Pluggy: confira o ID da conexão")
                if r.status_code >= 300:
                    raise ErroOpenFinance(f"o Meu Pluggy respondeu com erro {r.status_code}")
                corpo = b""
                for pedaco in r.iter_content(64 * 1024):
                    corpo += pedaco
                    if len(corpo) > MAX_RESPOSTA:
                        raise ErroOpenFinance("resposta grande demais do Meu Pluggy")
        except requests.RequestException as e:
            raise ErroOpenFinance(f"não consegui falar com o Meu Pluggy ({type(e).__name__})") from e
        try:
            return json.loads(corpo or b"{}")
        except ValueError as e:
            raise ErroOpenFinance("resposta inválida do Meu Pluggy") from e

    def autenticar(self) -> None:
        resp = self._pedir("POST", "/auth", json={"clientId": self._id, "clientSecret": self._secret})
        chave = resp.get("apiKey")
        if not chave:
            raise ErroOpenFinance("o Meu Pluggy não devolveu a chave de acesso")
        self._chave = chave

    def item(self, item_id: str) -> dict:
        if not UUID.match(item_id):
            raise ErroOpenFinance(f"ID de conexão inválido: {item_id}")
        return self._pedir("GET", f"/items/{item_id}")

    def contas(self, item_id: str) -> list[dict]:
        if not UUID.match(item_id):
            raise ErroOpenFinance(f"ID de conexão inválido: {item_id}")
        return self._pedir("GET", "/accounts", params={"itemId": item_id}).get("results", [])

    def transacoes(self, conta_id: str, desde: date) -> Iterator[dict]:
        if not UUID.match(conta_id):
            raise ErroOpenFinance(f"ID de conta inválido: {conta_id}")
        params = {"accountId": conta_id, "dateFrom": desde.isoformat()}
        for _ in range(MAX_PAGINAS):
            resp = self._pedir("GET", "/v2/transactions", params=params)
            yield from resp.get("results", [])
            proxima = resp.get("next")
            if not proxima:
                return
            params = {"accountId": conta_id, "dateFrom": desde.isoformat(), "after": _cursor(proxima)}


def _cursor(proxima: str) -> str:
    """O campo next vem como query string pronta (ex.: '?accountId=...&after=XYZ'); pega só o cursor."""
    from urllib.parse import parse_qs

    valores = parse_qs(proxima.lstrip("?")).get("after")
    return valores[0] if valores else proxima


def compras(cliente: ClientePluggy, itens: list[str], desde: date) -> tuple[list[Compra], list[str], int]:
    """Compras de todas as contas e cartões das conexões.

    Devolve (compras, nomes dos bancos, débitos que vieram sem categoria e ficaram de fora).
    """
    resultado: dict[str, Compra] = {}
    sem_categoria = 0
    bancos = []
    for item_id in itens:
        info = cliente.item(item_id)
        bancos.append(limpar_texto(str((info.get("connector") or {}).get("name") or item_id), 60))
        for conta in cliente.contas(item_id):
            for t in cliente.transacoes(str(conta.get("id", "")), desde):
                c = para_compra(t)
                if c:
                    resultado[c.id] = c
                elif t.get("type") == "DEBIT" and not t.get("category"):
                    sem_categoria += 1
    return sorted(resultado.values(), key=lambda c: (c.data, c.id)), bancos, sem_categoria
