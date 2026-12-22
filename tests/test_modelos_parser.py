import time
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from taxlens.modelos import chave_valida, digito_verificador, dinheiro, limpar_texto
from taxlens.parsers.nfce import ErroParse, parse_html

FIXTURE = Path(__file__).parent / "fixtures" / "nfce_exemplo.html"
CHAVE = "33260912345678000190650010000123451123456784"


def html_exemplo() -> str:
    return FIXTURE.read_text(encoding="utf-8")


class TestDinheiro(unittest.TestCase):
    def test_formatos_brasileiros(self):
        self.assertEqual(dinheiro("1.234,56"), Decimal("1234.56"))
        self.assertEqual(dinheiro("R$ 12,90"), Decimal("12.90"))
        self.assertEqual(dinheiro("2.800"), Decimal("2800"))          # milhar sem centavos
        self.assertEqual(dinheiro("1.234.567"), Decimal("1234567"))

    def test_formato_ponto_decimal(self):
        self.assertEqual(dinheiro("12.5"), Decimal("12.5"))
        self.assertEqual(dinheiro("229.41"), Decimal("229.41"))

    def test_lixo_vira_zero(self):
        for entrada in ("", "abc", "--", None, "1,2,3"):
            self.assertEqual(dinheiro(entrada), Decimal("0"), entrada)


class TestChave(unittest.TestCase):
    def test_digito_verificador(self):
        self.assertEqual(digito_verificador(CHAVE[:43]), "4")
        self.assertTrue(chave_valida(CHAVE))

    def test_chave_invalida(self):
        self.assertFalse(chave_valida(CHAVE[:43] + "5"))
        self.assertFalse(chave_valida("123"))
        self.assertFalse(chave_valida("x" * 44))


class TestLimparTexto(unittest.TestCase):
    def test_remove_escape_de_terminal(self):
        self.assertEqual(limpar_texto("LOJA\x1b[2J\x07 X"), "LOJA[2J X")

    def test_limita_tamanho(self):
        self.assertEqual(len(limpar_texto("A" * 500, limite=120)), 120)


class TestParser(unittest.TestCase):
    def test_nota_exemplo(self):
        n = parse_html(html_exemplo())
        self.assertEqual(n.chave, CHAVE)
        self.assertEqual(n.cnpj_emitente, "12345678000190")
        self.assertEqual(n.nome_loja, "SUPERMERCADO EXEMPLO LTDA")
        self.assertEqual(n.data_emissao, datetime(2026, 9, 18, 18, 42, 10))
        self.assertEqual(n.valor_total, Decimal("55.87"))
        self.assertEqual(n.valor_tributos, Decimal("13.42"))
        self.assertEqual(n.modelo, "65")
        self.assertEqual([i.descricao for i in n.itens],
                         ["ARROZ TIPO 1 5KG", "FEIJAO PRETO 1KG", "REFRIGERANTE COLA 2L"])
        self.assertEqual(n.itens[1].quantidade, Decimal("2"))
        self.assertEqual(n.itens[1].valor, Decimal("16.98"))

    def test_pagina_de_erro(self):
        with self.assertRaises(ErroParse):
            parse_html("<html><body>Erro na consulta</body></html>")

    def test_chave_com_dv_errado(self):
        html = html_exemplo().replace("6784</span>", "6785</span>")
        with self.assertRaises(ErroParse) as ctx:
            parse_html(html)
        self.assertIn("verificador", str(ctx.exception))

    def test_tributos_maior_que_total(self):
        html = html_exemplo().replace('txtObs">13,42', 'txtObs">99,00')
        with self.assertRaises(ErroParse):
            parse_html(html)

    def test_data_impossivel(self):
        with self.assertRaises(ErroParse) as ctx:
            parse_html(html_exemplo().replace("18/09/2026", "31/02/2026"))
        self.assertIn("data de emissão", str(ctx.exception))

    def test_nome_malicioso_e_limpo(self):
        html = html_exemplo().replace("SUPERMERCADO EXEMPLO LTDA", "LOJA\x1b]0;hack\x07[bold red]X")
        n = parse_html(html)
        self.assertNotIn("\x1b", n.nome_loja)
        self.assertNotIn("\x07", n.nome_loja)

    def test_sem_classe_chave_usa_texto(self):
        html = html_exemplo().replace('class="chave"', 'class="outra"')
        self.assertEqual(parse_html(html).chave, CHAVE)

    def test_tributos_pelo_texto_quando_a_classe_muda(self):
        html = html_exemplo().replace('<span class="totalNumb txtObs">13,42', '<span class="outra">13,42')
        self.assertEqual(parse_html(html).valor_tributos, Decimal("13.42"))

    def test_pagina_repetitiva_nao_trava(self):
        html = html_exemplo().replace('<span class="totalNumb txtObs">13,42</span>',
                                      "Tributos Totais Incidentes " * 4000)
        inicio = time.perf_counter()
        self.assertEqual(parse_html(html).valor_tributos, 0)
        self.assertLess(time.perf_counter() - inicio, 2)

    def test_valor_absurdo_e_recusado(self):
        with self.assertRaises(ErroParse):
            parse_html(html_exemplo().replace("55,87", "9" * 40 + ",00"))


if __name__ == "__main__":
    unittest.main()
