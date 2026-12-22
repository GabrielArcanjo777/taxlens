import os
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from taxlens.analise import CalculadoraImpostos, Categorizador
from taxlens.banco import NotaDuplicada, Repositorio
from taxlens.demo import carregar_demo
from taxlens.modelos import Contracheque, Item, Nota, chave_valida


def nota(chave, loja, data, total, trib, cnpj="11111111000111"):
    return Nota(chave, cnpj, loja, datetime.fromisoformat(data), Decimal(total), Decimal(trib),
                itens=[Item("X", Decimal("1"), Decimal(total))])


class TestBanco(unittest.TestCase):
    def setUp(self):
        self.repo = Repositorio(":memory:")

    def tearDown(self):
        self.repo.fechar()

    def test_ida_e_volta(self):
        n = nota("1" * 44, "LOJA'; DROP TABLE nota;--", "2026-01-10T10:00:00", "10.50", "2.10")
        self.repo.salvar_nota(n)
        [lida] = self.repo.notas_do_ano(2026)
        self.assertEqual(lida.nome_loja, n.nome_loja)  # texto guardado como dado, sem SQL injection
        self.assertEqual(lida.valor_total, Decimal("10.50"))
        self.assertEqual(len(lida.itens), 1)

    def test_duplicada(self):
        n = nota("1" * 44, "LOJA", "2026-01-10T10:00:00", "10", "2")
        self.repo.salvar_nota(n)
        with self.assertRaises(NotaDuplicada):
            self.repo.salvar_nota(n)

    def test_remover_apaga_itens(self):
        self.repo.salvar_nota(nota("1" * 44, "LOJA", "2026-01-10T10:00:00", "10", "2"))
        self.assertTrue(self.repo.remover_nota("1" * 44))
        self.assertEqual(self.repo.con.execute("SELECT COUNT(*) FROM item").fetchone()[0], 0)
        self.assertFalse(self.repo.remover_nota("1" * 44))

    def test_contracheque_substitui_mes(self):
        self.repo.salvar_contracheque(Contracheque("2026-01", Decimal("1000")))
        self.repo.salvar_contracheque(Contracheque("2026-01", Decimal("2000")))
        [c] = self.repo.contracheques_do_ano(2026)
        self.assertEqual(c.salario_bruto, Decimal("2000"))

    def test_lote_grava_tudo_ou_nada(self):
        with self.repo.lote():
            self.repo.salvar_nota(nota("1" * 44, "LOJA", "2026-01-10T10:00:00", "10", "2"))
            self.repo.salvar_contracheque(Contracheque("2026-01", Decimal("1000")))
            self.assertTrue(self.repo.con.in_transaction)  # sem commit no meio do lote
        self.assertFalse(self.repo.con.in_transaction)
        self.assertEqual(len(self.repo.notas_do_ano(2026)), 1)

        with self.assertRaises(NotaDuplicada), self.repo.lote():
            self.repo.salvar_nota(nota("2" * 44, "OUTRA", "2026-02-10T10:00:00", "5", "1"))
            self.repo.salvar_nota(nota("1" * 44, "LOJA", "2026-01-10T10:00:00", "10", "2"))
        self.assertEqual(len(self.repo.notas_do_ano(2026)), 1)  # a "OUTRA" foi desfeita

    @unittest.skipUnless(os.name == "posix", "permissões POSIX")
    def test_arquivo_privado(self):
        with tempfile.TemporaryDirectory() as d:
            caminho = Path(d) / "sub" / "t.db"
            Repositorio(caminho).fechar()
            self.assertEqual(caminho.stat().st_mode & 0o777, 0o600)
            self.assertEqual(caminho.parent.stat().st_mode & 0o777, 0o700)

    @unittest.skipUnless(os.name == "posix", "permissões POSIX")
    def test_nao_muda_permissao_de_pasta_que_ja_existia(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d, 0o755)
            caminho = Path(d) / "t.db"
            Repositorio(caminho).fechar()
            self.assertEqual(caminho.stat().st_mode & 0o777, 0o600)
            self.assertEqual(Path(d).stat().st_mode & 0o777, 0o755)


class TestCalculo(unittest.TestCase):
    def setUp(self):
        self.repo = Repositorio(":memory:")

    def tearDown(self):
        self.repo.fechar()

    def test_resumo(self):
        self.repo.salvar_nota(nota("1" * 44, "SUPERMERCADO X", "2026-01-10T10:00:00", "100", "25"))
        self.repo.salvar_nota(nota("2" * 44, "DROGARIA Y", "2026-02-10T10:00:00", "50", "15", "22222222000122"))
        self.repo.salvar_nota(nota("3" * 44, "POSTO Z", "2025-12-31T10:00:00", "200", "80"))  # outro ano
        self.repo.salvar_contracheque(Contracheque("2026-01", Decimal("1000"), Decimal("0"), Decimal("75")))
        self.repo.salvar_contracheque(Contracheque("2026-02", Decimal("1000"), Decimal("10"), Decimal("75")))

        r = CalculadoraImpostos(self.repo).resumo(2026)
        self.assertEqual(r.qtd_notas, 2)
        self.assertEqual(r.tributos_compras, Decimal("40"))
        self.assertEqual(r.total_impostos, Decimal("200"))  # 40 + 10 + 150
        self.assertEqual(r.percentual_salario, Decimal("10"))
        self.assertEqual(r.dias_trabalhando_pro_governo, 36)
        self.assertEqual(list(r.por_categoria), ["mercado", "farmacia"])
        self.assertEqual(r.por_mes, {1: Decimal("100"), 2: Decimal("100")})

    def test_ano_vazio(self):
        r = CalculadoraImpostos(self.repo).resumo(1999)
        self.assertEqual(r.total_impostos, 0)
        self.assertIsNone(r.percentual_salario)

    def test_categorias(self):
        cat = Categorizador({"33333333000133": "casa"})
        casos = {
            "DROGARIA PACHECO": "farmacia", "AUTO POSTO SHELL": "combustivel",
            "Supermercados Guanabara": "mercado", "PADARIA SÃO JOÃO": "alimentacao",
            "LOJAS RENNER": "vestuario", "DROGA RAIA": "farmacia", "RAIA FILIAL 12": "farmacia",
            "POSTO DA PRAIA": "combustivel", "BAR DA PRAIA": "alimentacao", "AMBAR JOIAS": "outros",
            "KABUM COMERCIO": "eletronicos", "LOJA QUALQUER": "outros",
        }
        for loja, esperado in casos.items():
            self.assertEqual(cat.categoria(nota("4" * 44, loja, "2026-03-01T10:00:00", "1", "0")), esperado, loja)
        manual = nota("4" * 44, "LOJA QUALQUER", "2026-03-01T10:00:00", "1", "0", "33333333000133")
        self.assertEqual(cat.categoria(manual), "casa")

    def test_demo_gera_chaves_validas(self):
        qtd = carregar_demo(self.repo, 2026, 3)
        notas = self.repo.notas_do_ano(2026)
        self.assertEqual(len(notas), qtd)
        self.assertTrue(all(chave_valida(n.chave) for n in notas))
        self.assertTrue(all(0 < n.valor_tributos < n.valor_total for n in notas))


if __name__ == "__main__":
    unittest.main()
