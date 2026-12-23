// Descontos do contracheque em 2026, para quem tem carteira assinada.
// INSS: Portaria Interministerial MPS/MF 13/2026. IR: Lei 15.191/2025, com a redução da Lei 15.270/2025.
export const ANO = 2026;

const FAIXAS_INSS = [
  [1621.00, 0.075],
  [2902.84, 0.09],
  [4354.27, 0.12],
  [8475.55, 0.14], // teto: o que passa daqui não paga
];
const FAIXAS_IR = [
  [2428.80, 0, 0],
  [2826.65, 0.075, 182.16],
  [3751.05, 0.15, 394.16],
  [4664.68, 0.225, 675.49],
  [Infinity, 0.275, 908.73],
];
const DESCONTO_SIMPLIFICADO = 607.20;
const POR_DEPENDENTE = 189.59;

export const centavos = (valor) => Math.round((valor + Number.EPSILON) * 100) / 100;

export function inss(salario) {
  let total = 0;
  let de = 0;
  for (const [ate, aliquota] of FAIXAS_INSS) {
    if (salario > de) total += (Math.min(salario, ate) - de) * aliquota;
    de = ate;
  }
  return centavos(total);
}

/** Serve para o salário, as férias e o 13º: cada um é calculado separado, com a mesma tabela. */
export function impostoDeRenda(salario, { previdencia = inss(salario), dependentes = 0 } = {}) {
  if (salario <= 5000) return 0;
  const base = salario - Math.max(previdencia + dependentes * POR_DEPENDENTE, DESCONTO_SIMPLIFICADO); // vale o que for melhor para a pessoa
  const [, aliquota, deduzir] = FAIXAS_IR.find(([ate]) => base <= ate);
  const reducao = salario <= 7350 ? 978.62 - 0.133145 * salario : 0;
  return centavos(Math.max(0, base * aliquota - deduzir - reducao));
}

/** Quanto sai por mês, dado o salário bruto, os gastos por categoria e o percentual de cada uma. */
export function calcular({ salario, comCarteira, gastos, aliquotas }) {
  const descontos = comCarteira
    ? { inss: inss(salario), ir: impostoDeRenda(salario) }
    : { inss: 0, ir: 0 };
  const compras = Object.fromEntries(
    Object.entries(gastos).map(([categoria, valor]) => [categoria, centavos(valor * aliquotas[categoria])]),
  );
  const nasCompras = centavos(Object.values(compras).reduce((soma, valor) => soma + valor, 0));
  const total = centavos(descontos.inss + descontos.ir + nasCompras);
  return {
    ...descontos,
    compras,
    nasCompras,
    total,
    gasto: Object.values(gastos).reduce((soma, valor) => soma + valor, 0),
    parte: salario > 0 ? total / salario : null,
  };
}
