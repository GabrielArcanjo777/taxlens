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
from taxlens.modelos import Compra, Contracheque, Item, Nota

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
                 "Credit card payment": None, "Investments": None, "": None,
                 # nomes da lista oficial da Pluggy
                 "PIX": None, "TED": None, "DOC": None, "Bank slip": None, "Mutual funds": None, "Rent": None,
                 "Tax on financial operations": None, "Online bet": None, "Lottery": None, "Alimony": None,
                 "Urban land and building tax": None, "Late payment and overdraft costs": None,
                 "Car rental": "outros", "Houseware": "casa"}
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

    def test_compra_em_dolar_usa_o_valor_em_reais(self):
        c = para_compra({**transacao(valor=100), "currencyCode": "USD", "amountInAccountCurrency": 550.0})
        self.assertEqual(c.valor, Decimal("550.00"))
        self.assertEqual(para_compra({**transacao(), "amountInAccountCurrency": None}).valor, Decimal("100.00"))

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
        lista, bancos, _ = of.compras(ClientePluggy("id", "segredo", sessao), [ITEM], date(2026, 1, 1))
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

    def test_raio_x_conferido_a_mao(self):
        repo = Repositorio(":memory:")
        for n in (nota("100.00", "22.00", "2026-01-05", "SUPERMERCADO A", "1" * 44),
                  nota("200.00", "50.00", "2026-01-06", "SUPERMERCADO B", "2" * 44),
                  nota("300.00", "48.00", "2026-02-07", "SUPERMERCADO C", "3" * 44),
                  nota("150.00", "57.45", "2026-02-08", "POSTO D", "4" * 44)):
            repo.salvar_nota(n)
        repo.salvar_compras([compra("a", "80.00", "2026-03-01"),                  # 80 x (120/600) = 16,00
                             compra("b", "99.90", "2026-03-02", "combustivel"),   # 99,90 x 38% = 37,96
                             compra("c", "150.00", "2026-02-08", "combustivel"),  # é a nota do POSTO D
                             compra("d", "150.00", "2026-02-11", "combustivel")])  # 3 dias depois: outra compra, 57,00
        repo.salvar_contracheque(Contracheque("2026-01", Decimal("2800"), inss=Decimal("227.69")))
        repo.salvar_contracheque(Contracheque("2026-02", Decimal("7000"), Decimal("500"), Decimal("781.27")))
        r = CalculadoraImpostos(repo).resumo(2026)
        repo.fechar()
        self.assertEqual((r.inss, r.irrf), (Decimal("1008.96"), Decimal("500")))
        self.assertEqual((r.gasto_compras, r.gasto_estimado), (Decimal("750.00"), Decimal("329.90")))
        self.assertEqual((r.tributos_compras, r.tributos_estimados), (Decimal("177.45"), Decimal("110.96")))
        self.assertEqual(r.total_impostos, Decimal("1797.37"))
        self.assertEqual(r.dias_trabalhando_pro_governo, 67)  # 1797,37 / 9800 x 365 = 66,9
        self.assertEqual(r.por_mes, {1: Decimal("299.69"), 2: Decimal("1443.72"), 3: Decimal("53.96")})
        self.assertEqual(r.por_categoria, {"combustivel": (Decimal("399.90"), Decimal("152.41")),
                                           "mercado": (Decimal("680.00"), Decimal("136.00"))})
        self.assertEqual(r.top_lojas[0], ("COMPRA", Decimal("110.96")))
        self.assertEqual(len(r.top_lojas), 5)

    def test_nota_e_compra_na_virada_do_ano_contam_uma_vez(self):
        repo = Repositorio(":memory:")
        repo.salvar_nota(nota("100.00", "25.00", "2025-12-31T22:00:00"))
        repo.salvar_compras([compra("a", "100.00", "2026-01-01")])  # o banco lançou no dia seguinte
        calc = CalculadoraImpostos(repo)
        self.assertEqual(calc.resumo(2025).total_impostos, Decimal("25.00"))
        self.assertEqual(calc.resumo(2026).qtd_compras_banco, 0)
        # uma segunda compra igual, no dia da nota, fica com a nota; a de janeiro volta a contar
        repo.salvar_compras([compra("b", "100.00", "2025-12-31")])
        self.assertEqual(calc.resumo(2025).qtd_compras_banco, 0)
        self.assertEqual(calc.resumo(2026).qtd_compras_banco, 1)
        repo.fechar()

    def test_nota_que_nao_informa_imposto_nao_zera_a_media(self):
        cat = Categorizador()
        mudas = [nota("100", "0", f"2026-01-0{i}T10:00:00", chave=str(i) * 44) for i in range(1, 4)]
        self.assertEqual(aliquotas_estimadas(mudas, cat)["mercado"], ALIQUOTAS_PADRAO["mercado"])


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
        with mock.patch.object(cli, "compras", return_value=(lista, ["Nubank"], 0)) as puxar:
            self.assertEqual(self.rodar("sincronizar"), 0)
            self.assertEqual(self.rodar("sincronizar"), 0)
        self.assertIn("1 compra nova do banco (Nubank)", self.texto)
        self.assertIn("0 compras novas", self.texto)
        segunda_vez_desde = puxar.call_args_list[1].args[2]
        self.assertEqual(segunda_vez_desde, date.today() - timedelta(days=10))
        self.assertEqual(self.rodar("resumo"), 0)
        self.assertIn("estimado", self.texto)
        self.assertIn("R$ 76,00", self.texto)

    def test_avisa_quando_o_banco_nao_manda_a_categoria(self):
        self.conectado()
        paginas = {"results": [transacao("a", categoria=None), transacao("b", categoria=""), transacao("c"),
                               transacao("d", categoria=None, tipo="CREDIT")]}
        sessao = SessaoFalsa({"/auth": Resposta(corpo={"apiKey": "k"}),
                              f"/items/{ITEM}": Resposta(corpo={"connector": {"name": "Nubank"}}),
                              "/accounts": Resposta(corpo={"results": [{"id": CONTA}]}),
                              "/v2/transactions": Resposta(corpo=paginas)})
        with mock.patch.object(cli, "ClientePluggy", lambda *a: ClientePluggy(*a, sessao)):
            self.assertEqual(self.rodar("sincronizar"), 0)
        self.assertIn("1 compra nova", self.texto)
        self.assertIn("2 gastos vieram sem categoria", " ".join(self.texto.split()))

    def conectar(self, *itens, entrada=None):
        respostas = iter(["meu-client-id", ",".join(itens)])
        with mock.patch("builtins.input", entrada or (lambda *a: next(respostas))), \
             mock.patch.object(cli.getpass, "getpass", return_value="s"), \
             mock.patch.object(ClientePluggy, "item", return_value={"connector": {"name": "Nubank"}}):
            self.assertEqual(self.rodar("banco", "conectar"), 0)

    def test_conexao_nova_puxa_o_ano_inteiro(self):
        self.conectado()
        with mock.patch.object(cli, "compras", return_value=([], ["Nubank"], 0)) as puxar:
            self.rodar("sincronizar")
            self.conectar(ITEM, CONTA)  # incluiu mais um banco
            self.rodar("sincronizar")
        self.assertEqual(puxar.call_args_list[1].args[2], date.today() - timedelta(days=365))

    def test_client_id_nao_vai_para_o_historico(self):
        historico, ligado = [], [True]
        falso = mock.Mock(set_auto_history=lambda v: ligado.__setitem__(0, v))
        respostas = iter(["meu-client-id", ITEM])

        def digitar(*a):  # o input() de verdade grava no histórico quando ele está ligado
            r = next(respostas)
            if ligado[0]:
                historico.append(r)
            return r

        with mock.patch.dict("sys.modules", {"readline": falso}):
            self.conectar(entrada=digitar)
        self.assertEqual(historico, [])
        self.assertTrue(ligado[0])  # volta a gravar os comandos normais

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
