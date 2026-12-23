import assert from "node:assert/strict";
import test from "node:test";
import { impostoDeRenda } from "./conta.js";
import { comparar, decimoTerceiro, ferias, rescisao, salarioDoMes } from "./trabalho.js";

const mapa = ({ linhas }) => Object.fromEntries(linhas.map(({ id, valor }) => [id, valor]));
const perto = (a, b, folga = 0.011) => assert.ok(Math.abs(a - b) <= folga, `${a} devia ser ${b}`);

test("salário do mês com extras, descanso, falta e vale", () => {
  const m = mapa(salarioDoMes({ salario: 2200, extras50: 10, extras100: 4, descansos: 5, faltas: 1, valeTransporte: true }));
  assert.equal(m.extras50, 150); // hora de R$ 10 x 1,5 x 10
  assert.equal(m.extras100, 80);
  assert.equal(m.dsr, 46); // 230 / 25 x 5
  perto(m.faltas, 73.33);
  assert.equal(m.vt, 132);
  perto(m.inss, 121.575 + (2402.67 - 1621) * 0.09);
  perto(m.fgts, 2402.67 * 0.08);
  assert.equal(mapa(salarioDoMes({ salario: 1000, aprendiz: true })).fgts, 20);
});

test("férias: terço, dias vendidos e o que entra no desconto", () => {
  const inteira = ferias({ salario: 3000 });
  assert.deepEqual([mapa(inteira).ferias, mapa(inteira).terco], [3000, 1000]);
  perto(mapa(inteira).inss, 121.575 + 1281.84 * 0.09 + (4000 - 2902.84) * 0.12);
  const vendeu = mapa(ferias({ salario: 3000, dias: 20, vendeu: true }));
  assert.deepEqual([vendeu.ferias, vendeu.venda, vendeu.ir], [2000, 1000, undefined]);
  perto(vendeu.terco, 666.67);
  perto(vendeu.tercoVenda, 333.33);
  perto(vendeu.inss, 121.575 + (2666.67 - 1621) * 0.09); // só sobre o descanso
});

test("13º: duas parcelas, desconto só na segunda", () => {
  const conta = decimoTerceiro({ salario: 2400, meses: 6 });
  assert.deepEqual([mapa(conta).primeira, mapa(conta).segunda, mapa(conta).inss], [600, 600, 90]);
  assert.equal(conta.liquido, 1110);
  assert.equal(mapa(decimoTerceiro({ salario: 6000 })).ir, impostoDeRenda(6000));
});

test("dependente só ajuda quando passa do desconto simplificado", () => {
  assert.equal(impostoDeRenda(5900, { dependentes: 0 }), 348.14);
  perto(impostoDeRenda(5900, { dependentes: 1 }), 348.14 - 189.59 * 0.275);
  assert.equal(impostoDeRenda(4900, { dependentes: 3 }), 0);
});

test("demissão sem justa causa com aviso indenizado", () => {
  // 2 anos e 5 meses: aviso de 36 dias, que leva o contrato de 10/06 até 16/07.
  const conta = rescisao({ salario: 3000, entrada: "2024-01-10", saida: "2026-06-10", motivo: "semJustaCausa", saldoFgts: 7000 }), m = mapa(conta);
  assert.equal(m.saldo, 1000);
  assert.equal(m.aviso, 3600);
  assert.equal(m.decimo, 1750); // janeiro a julho
  assert.equal(m.proporcionais, 1500); // de 10/01 a 16/07: 6 meses e 7 dias
  assert.equal(m.terco, 500);
  assert.equal(m.multa, 2800);
  assert.equal(conta.liquido, Number((1000 + 3600 + 1750 + 1500 + 500 - m.inss - m.inss13).toFixed(2))); // multa vai para o FGTS
  assert.match(conta.avisos[0], /20\/06\/2026/);
});

test("pedido, acordo, fim do contrato e justa causa", () => {
  const base = { salario: 3000, entrada: "2025-03-01", saida: "2026-09-30", saldoFgts: 4500, feriasVencidas: 1 };
  const pedido = mapa(rescisao({ ...base, motivo: "pedido", aviso: "naoCumprido" }));
  assert.deepEqual([pedido.aviso, pedido.multa, pedido.semAviso, pedido.vencidas], [undefined, undefined, 3000, 3000]);
  assert.deepEqual([pedido.saldo, pedido.decimo, pedido.proporcionais], [3000, 2250, 1750]); // 9 meses do ano, 7 desde março
  const acordo = mapa(rescisao({ ...base, motivo: "acordo" }));
  assert.deepEqual([acordo.aviso, acordo.multa], [1650, 900]); // metade de 33 dias e 20%
  const fim = mapa(rescisao({ salario: 900, entrada: "2024-11-12", saida: "2026-11-11", motivo: "fimDoContrato" }));
  assert.deepEqual([fim.aviso, fim.multa, fim.saldo, fim.decimo], [undefined, undefined, 330, 750]); // novembro teve só 11 dias
  assert.equal(fim.proporcionais, undefined); // fechou 2 anos: são vencidas, não proporcionais
  const justa = mapa(rescisao({ ...base, motivo: "justaCausa" }));
  assert.deepEqual([justa.decimo, justa.proporcionais, justa.vencidas, justa.terco], [undefined, undefined, 3000, 1000]);
});

test("aviso que vira o ano, limite de 90 dias e data trocada", () => {
  const virada = mapa(rescisao({ salario: 1200, entrada: "2026-02-01", saida: "2026-12-20", motivo: "semJustaCausa" }));
  assert.equal(virada.decimo, 1200); // 11 meses de 2026 e janeiro de 2027
  assert.equal(mapa(rescisao({ salario: 3000, entrada: "1990-01-01", saida: "2026-06-30", motivo: "semJustaCausa" })).aviso, 9000);
  assert.throws(() => rescisao({ salario: 1, entrada: "2026-02-01", saida: "2026-01-01", motivo: "pedido" }), /depois da entrada/);
});

test("comparar aponta quem saiu perdendo", () => {
  assert.equal(comparar({ sinal: 1, valor: 1000 }, 999.5).certo, true);
  assert.deepEqual(comparar({ sinal: 1, valor: 1000 }, 900), { certo: false, contra: true, diferenca: 100, texto: "R$\u00a0100,00 a menos" });
  assert.equal(comparar({ sinal: -1, valor: 100 }, 150).contra, true); // desconto maior que o certo
  assert.equal(comparar({ sinal: -1, valor: 100 }, 50).contra, false);
});
