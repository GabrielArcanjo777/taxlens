import assert from "node:assert/strict";
import test from "node:test";
import { calcular, impostoDeRenda, inss } from "./conta.js";

test("INSS por faixa, com teto", () => {
  assert.equal(inss(0), 0);
  assert.ok(Math.abs(inss(1621) - 121.575) < 0.01); // 1.621,00 x 7,5%
  assert.ok(Math.abs(inss(2800) - 227.685) < 0.01); // 121,575 + 1.179,00 x 9%
  assert.equal(inss(5900), 627.51); // 121,575 + 115,3656 + 174,1716 + 1.545,73 x 14%
  assert.equal(inss(8475.55), inss(50000));
});

test("imposto de renda com a regra de 2026", () => {
  assert.equal(impostoDeRenda(5000), 0);
  assert.equal(impostoDeRenda(5000.01), 0); // exemplo do governo: 312,89 de imposto menos 312,89 de redução
  assert.equal(impostoDeRenda(5900), 348.14); // (5.900 - 627,51) x 27,5% - 908,73 - (978,62 - 0,133145 x 5.900)
  assert.ok(impostoDeRenda(7350.01) - impostoDeRenda(7350) < 0.05); // e termina sem degrau
});

test("soma o contracheque com o que está escondido nas compras", () => {
  const conta = calcular({
    salario: 2800,
    comCarteira: true,
    gastos: { mercado: 700, farmacia: 100 },
    aliquotas: { mercado: 0.22, farmacia: 0.3 },
  });
  assert.deepEqual(conta.compras, { mercado: 154, farmacia: 30 });
  assert.ok(Math.abs(conta.total - 411.685) < 0.01); // 227,685 + 0 + 184
  assert.equal(conta.gasto, 800);
  assert.ok(Math.abs(conta.parte - 0.14703) < 0.0001);
});

test("sem carteira não desconta nada do salário, e sem salário não há percentual", () => {
  const base = { gastos: { mercado: 100 }, aliquotas: { mercado: 0.22 } };
  assert.equal(calcular({ ...base, salario: 3000, comCarteira: false }).total, 22);
  assert.equal(calcular({ ...base, salario: 0, comCarteira: true }).parte, null);
});
