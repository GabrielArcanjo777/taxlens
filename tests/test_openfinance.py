import json
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from taxlens import cli
from taxlens.analise import ALIQUOTAS_PADRAO, CalculadoraImpostos, Categorizador, aliquotas_estimadas, compras_sem_nota
from taxlens.banco import Repositorio
from taxlens.coletores import openfinance as of
from taxlens.coletores.openfinance import ClientePluggy, ErroOpenFinance, categoria_taxlens, para_compra
from taxlens.modelos import Compra, Item, Nota

from .test_cli import Base

ITEM = "11111111-2222-3333-4444-555555555555"
CONTA = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def transacao(id_="t1", valor=-100, categoria="Groceries", tipo="DEBIT", dia="2026-09-10", desc="SUPERMERCADO X"):
    return {"id": id_, "amount": valor, "category": categoria, "type": tipo, "date": f"{dia}T12:00:00.000Z",
            "description": desc, "status": "POSTED"}


class Resposta:
    def __init__(self, status=200, corpo=None):
        self.status_code = status
        self._corpo = json.dumps(corpo if corpo is not None else {}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, tamanho):
        for i in range(0, len(self._corpo), tamanho):
            yield self._corpo[i:i + tamanho]


class SessaoFalsa:
    """Responde conforme o caminho e guarda as chamadas feitas."""

    def __init__(self, rotas):
        self.rotas = rotas
        self.chamadas = []

    def request(self, metodo, url, headers=None, timeout=None, allow_redirects=True, stream=False, **kw):
        assert url.startswith("https://api.pluggy.ai/")
        assert allow_redirects is False and timeout
        self.chamadas.append((metodo, url, headers, kw))
        resposta = self.rotas[url.removeprefix(of.API)]
        return resposta(kw) if callable(resposta) else resposta


class TestCategorias(unittest.TestCase):
    def test_mapa(self):
        casos = {"Groceries": "mercado", "Pharmacy": "farmacia", "Gas stations": "combustivel",
                 "Food delivery": "alimentacao", "Coffee shops": "alimentacao", "Telecommunications": "servicos",
                 "Taxi and ride-hailing": "outros", "Shopping": "outros",
                 "Transfers - PIX": None, "Bank fees": None, "Taxes": None, "Salary": None,
                 "Credit card payment": None, "Investments": None, "": None}
        for categoria, esperado in casos.items():
            self.assertEqual(categoria_taxlens(categoria), esperado, categoria)

    def test_para_compra(self):
        c = para_compra(transacao())
        self.assertEqual((c.valor, c.data, c.categoria), (Decimal("100.00"), date(2026, 9, 10), "mercado"))
        self.assertIsNone(para_compra(transacao(tipo="CREDIT")))           # estorno / entrada
        self.assertIsNone(para_compra(transacao(categoria="Transfers")))   # Pix pra alguém
        self.assertIsNone(para_compra({**transacao(), "status": "PENDING"}))
        self.assertIsNone(para_compra({**transacao(), "amount": "abc"}))
        self.assertIsNone(para_compra(transacao(valor=0)))

    def test_descricao_com_controle_e_limpa(self):
        c = para_compra(transacao(desc="LOJA\x1b[31m X"))
        self.assertNotIn("\x1b", c.descricao)


class TestCliente(unittest.TestCase):
    def rotas(self, **extra):
        paginas = {
            None: {"results": [transacao("t1"), transacao("t2", categoria="Transfers")], "next": "?after=CUR2"},
            "CUR2": {"results": [transacao("t3", valor=-50, categoria="Pharmacy")]},
        }
        return {
            "/auth": Resposta(200, {"apiKey": "CHAVE"}),
            f"/items/{ITEM}": Resposta(200, {"id": ITEM, "connector": {"name": "Nubank"}}),
            "/accounts": Resposta(200, {"results": [{"id": CONTA, "type": "CREDIT"}]}),
            "/v2/transactions": lambda kw: Resposta(200, paginas[kw["params"].get("after")]),
            **extra,
        }

    def test_puxa_compras_com_paginacao(self):
        sessao = SessaoFalsa(self.rotas())
        lista, bancos = of.compras(ClientePluggy("id", "segredo", sessao), [ITEM], date(2026, 1, 1))
        self.assertEqual(bancos, ["Nubank"])
        self.assertEqual([c.id for c in lista], ["t1", "t3"])  # transferência ficou de fora
        metodo, _, cab, kw = sessao.chamadas[0]
        self.assertEqual((metodo, kw["json"]), ("POST", {"clientId": "id", "clientSecret": "segredo"}))
        self.assertTrue(all(c[2].get("X-API-KEY") == "CHAVE" for c in sessao.chamadas[1:]))

    def test_credencial_errada(self):
        sessao = SessaoFalsa(self.rotas(**{"/auth": Resposta(401)}))
        with self.assertRaises(ErroOpenFinance) as ctx:
            ClientePluggy("id", "errado", sessao).item(ITEM)
        self.assertIn("Client ID", str(ctx.exception))

    def test_redirecionamento_e_recusado(self):
        sessao = SessaoFalsa(self.rotas(**{"/auth": Resposta(302)}))
        with self.assertRaises(ErroOpenFinance):
            ClientePluggy("id", "s", sessao).autenticar()

    def test_id_invalido_nem_chama_a_api(self):
        sessao = SessaoFalsa(self.rotas())
        with self.assertRaises(ErroOpenFinance):
            ClientePluggy("id", "s", sessao).item("../../auth")
        self.assertEqual(sessao.chamadas, [])

    def test_resposta_grande_demais(self):
        grande = Resposta(200)
        grande._corpo = b"x" * (of.MAX_RESPOSTA + 1)
        with self.assertRaises(ErroOpenFinance):
            ClientePluggy("id", "s", SessaoFalsa(self.rotas(**{"/auth": grande}))).autenticar()


def nota(valor, trib, dia, loja="SUPERMERCADO Y", chave="1" * 44):
    return Nota(chave, "11111111000111", loja, datetime.fromisoformat(dia), Decimal(valor), Decimal(trib),
                itens=[Item("X", Decimal("1"), Decimal(valor))])


def compra(id_, valor, dia, categoria="mercado"):
    return Compra(id_, date.fromisoformat(dia), "COMPRA", Decimal(valor), "Groceries", categoria)


class TestEstimativa(unittest.TestCase):
    def test_compra_com_nota_nao_conta_duas_vezes(self):
        notas = [nota("100.00", "25", "2026-09-10T10:00:00")]
        compras = [compra("a", "100.03", "2026-09-11"), compra("b", "100.00", "2026-09-20"),
                   compra("c", "100.00", "2026-09-10")]
        self.assertEqual([c.id for c in compras_sem_nota(compras, notas)], ["b", "c"])  # 1 nota casa com 1 compra

    def test_aliquota_usa_suas_notas_quando_ha_o_bastante(self):
        cat = Categorizador()
        poucas = [nota("100", "30", "2026-01-01T10:00:00")]
        self.assertEqual(aliquotas_estimadas(poucas, cat)["mercado"], ALIQUOTAS_PADRAO["mercado"])
        muitas = [nota("100", "30", f"2026-01-0{i}T10:00:00", chave=str(i) * 44) for i in range(1, 4)]
        self.assertEqual(aliquotas_estimadas(muitas, cat)["mercado"], Decimal("0.3"))

    def test_resumo_soma_estimado(self):
        repo = Repositorio(":memory:")
        repo.salvar_nota(nota("100.00", "25.00", "2026-09-10T10:00:00"))
        repo.salvar_compras([compra("a", "100.00", "2026-09-10"), compra("b", "200.00", "2026-09-15", "combustivel")])
        r = CalculadoraImpostos(repo).resumo(2026)
        self.assertEqual(r.qtd_compras_banco, 1)  # a compra "a" é a mesma da nota
        self.assertEqual(r.tributos_estimados, Decimal("76.00"))  # 200 x 38%
        self.assertEqual(r.total_impostos, Decimal("101.00"))
        repo.fechar()


class TestComandosBanco(Base):
    def test_conectar_guarda_segredo_no_cofre_e_nao_no_banco(self):
        entradas = iter(["meu-client-id", ITEM])
        with mock.patch("builtins.input", lambda *a: next(entradas)), \
             mock.patch.object(cli.getpass, "getpass", return_value="SEGREDO-123"), \
             mock.patch.object(ClientePluggy, "item", return_value={"connector": {"name": "Nubank"}}):
            self.assertEqual(self.rodar("banco", "conectar"), 0)
        self.assertEqual(self.cofre["pluggy"], ("meu-client-id", "SEGREDO-123"))
        self.assertIn("conectado: Nubank", self.texto)
        self.assertNotIn(b"SEGREDO-123", self.db.read_bytes())
        self.assertNotIn("SEGREDO-123", self.texto)

    def test_conectar_recusa_id_invalido(self):
        entradas = iter(["id", "nao-e-uuid"])
        with mock.patch("builtins.input", lambda *a: next(entradas)), \
             mock.patch.object(cli.getpass, "getpass", return_value="s"):
            self.assertEqual(self.rodar("banco", "conectar"), 2)
        self.assertNotIn("pluggy", self.cofre)

    def conectado(self):
        self.cofre["pluggy"] = ("id", "segredo")
        repo = Repositorio(self.db)
        repo.definir_config("pluggy_itens", json.dumps([ITEM]))
        repo.fechar()

    def test_sincronizar_puxa_e_resumo_mostra_estimado(self):
        self.conectado()
        lista = [compra("a", "200.00", f"{date.today().year}-01-15", "combustivel")]
        with mock.patch.object(cli, "compras", return_value=(lista, ["Nubank"])) as puxar:
            self.assertEqual(self.rodar("sincronizar"), 0)
            self.assertEqual(self.rodar("sincronizar"), 0)
        self.assertIn("1 compra nova do banco (Nubank)", self.texto)
        self.assertIn("0 compras novas", self.texto)
        segunda_vez_desde = puxar.call_args_list[1].args[2]
        self.assertEqual(segunda_vez_desde, date.today() - timedelta(days=10))
        self.assertEqual(self.rodar("resumo"), 0)
        self.assertIn("estimado", self.texto)
        self.assertIn("R$ 76,00", self.texto)

    def test_erro_do_banco_nao_derruba(self):
        self.conectado()
        with mock.patch.object(cli, "compras", side_effect=ErroOpenFinance("Meu Pluggy fora do ar")):
            self.assertEqual(self.rodar("sincronizar"), 0)
        self.assertIn("Meu Pluggy fora do ar", self.texto)

    def test_status_e_desconectar(self):
        self.conectado()
        self.rodar("banco", "status")
        self.assertIn("1 conexão", self.texto)
        self.rodar("banco", "desconectar")
        self.assertNotIn("pluggy", self.cofre)
        self.rodar("banco", "status")
        self.assertIn("nenhum banco conectado", self.texto)

    def test_demo_nao_usa_dados_reais(self):
        import os
        with mock.patch.dict(os.environ, {"TAXLENS_DB": str(self.dir / "real.db")}):
            self.assertEqual(cli.main(["--demo", "sincronizar"]), 2)
        self.assertIn("modo demo", self.texto)


if __name__ == "__main__":
    unittest.main()
