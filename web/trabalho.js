// O que a empresa tem que pagar em cada situação, linha por linha, como no papel.
// Férias: CLT arts. 129 a 147. 13º: Lei 4.090/1962. Rescisão: CLT arts. 477 a 487 e 484-A.
// Aviso proporcional: Lei 12.506/2011. FGTS e multa: Lei 8.036/1990.
import { centavos, impostoDeRenda, inss } from "./conta.js";

const DIA = 86_400_000;
const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

const ganho = (id, nome, valor, conta) => ({ id, nome, valor: centavos(valor), conta, sinal: 1 });
const desconto = (id, nome, valor, conta) => ({ id, nome, valor: centavos(valor), conta, sinal: -1 });
/** Não entra no que cai na conta: é depósito no FGTS. */
const fora = (id, nome, valor, conta) => ({ id, nome, valor: centavos(valor), conta, sinal: 0 });

function fechar(linhas, avisos = []) {
  const certas = linhas.filter(({ valor, sempre }) => valor > 0 || sempre);
  return { linhas: certas, liquido: centavos(certas.reduce((soma, { valor, sinal }) => soma + valor * sinal, 0)), avisos };
}
function impostos(base, dependentes, sufixo = "", nome = "") {
  const previdencia = inss(base);
  return [
    desconto(`inss${sufixo}`, `INSS${nome}`, previdencia, `Por faixa, sobre ${reais.format(base)}.`),
    { ...desconto(`ir${sufixo}`, `Imposto de renda${nome}`, impostoDeRenda(base, { previdencia, dependentes }), base <= 5000 ? "Até R$ 5.000 não paga." : `Tabela de 2026, sobre ${reais.format(base)}.`), sempre: base > 5000 },
  ];
}

export function salarioDoMes({ salario, extras50 = 0, extras100 = 0, descansos = 5, faltas = 0, valeTransporte = false, dependentes = 0, aprendiz = false, horasMes = 220 }) {
  const hora = salario / horasMes;
  const e50 = centavos(hora * 1.5 * extras50), e100 = centavos(hora * 2 * extras100);
  const reflexo = centavos((e50 + e100) / (30 - descansos) * descansos);
  const falta = centavos(salario / 30 * faltas);
  const bruto = centavos(salario + e50 + e100 + reflexo - falta);
  return fechar([
    ganho("salario", "Salário", salario, "O valor do contrato."),
    ganho("extras50", "Horas extras 50%", e50, `${extras50} h de ${reais.format(hora)}, mais 50%.`),
    ganho("extras100", "Horas extras 100%", e100, `${extras100} h de ${reais.format(hora)}, em dobro.`),
    ganho("dsr", "Descanso sobre as extras", reflexo, `As extras divididas pelos ${30 - descansos} dias úteis, vezes ${plural(descansos, "domingo ou feriado", "domingos e feriados")}.`),
    desconto("faltas", "Faltas", falta, `${plural(faltas, "dia", "dias")} de ${reais.format(salario / 30)}.`),
    ...impostos(bruto, dependentes),
    desconto("vt", "Vale-transporte", valeTransporte ? salario * 0.06 : 0, "No máximo 6% do salário. Se a passagem do mês custa menos, desconta só o custo."),
    fora("fgts", "Depósito no FGTS", bruto * (aprendiz ? 0.02 : 0.08), `${aprendiz ? 2 : 8}% do que você ganhou. Quem paga é a empresa.`),
  ]);
}

export function ferias({ salario, dias = 30, vendeu = false, dependentes = 0 }) {
  if (vendeu) dias = Math.min(dias, 20); // quem vende 10 descansa no máximo 20
  const diaria = salario / 30, descanso = diaria * dias, vendidos = vendeu ? 10 : 0, venda = diaria * vendidos;
  const base = centavos(descanso + descanso / 3);
  const tercoVenda = centavos(venda / 3);
  const previdencia = inss(base);
  return fechar([
    ganho("ferias", "Férias", descanso, `${plural(dias, "dia", "dias")} de ${reais.format(diaria)}.`),
    ganho("terco", "Um terço", descanso / 3, "Um terço a mais sobre as férias."),
    ganho("venda", "Dias vendidos", venda, `${vendidos} dias de ${reais.format(diaria)}.`),
    ganho("tercoVenda", "Um terço dos dias vendidos", tercoVenda, "O terço vale também para o que você vendeu."),
    desconto("inss", "INSS", previdencia, `Por faixa, sobre ${reais.format(base)}. Os dias vendidos não entram.`),
    { ...desconto("ir", "Imposto de renda", impostoDeRenda(base + tercoVenda, { previdencia, dependentes }), base + tercoVenda <= 5000 ? "Até R$ 5.000 não paga." : "Calculado separado do salário."), sempre: base + tercoVenda > 5000 },
  ], ["O pagamento tem que cair até 2 dias antes das férias começarem.", "Se as férias pegam dois meses, o INSS pode vir junto com o do salário e dar diferença."]);
}

export function decimoTerceiro({ salario, meses = 12, dependentes = 0 }) {
  const total = centavos(salario / 12 * meses), primeira = centavos(total / 2);
  const [previdencia, imposto] = impostos(total, dependentes);
  return fechar([
    ganho("primeira", "1ª parcela", primeira, `Metade de ${reais.format(total)}, sem desconto. Até 30 de novembro.`),
    ganho("segunda", "2ª parcela, antes dos descontos", total - primeira, "A outra metade. Até 20 de dezembro."),
    { ...previdencia, conta: `${previdencia.conta} Sai todo na 2ª parcela.` }, imposto,
  ]);
}

// ------------------------------------------------------------------------ rescisão
export const MOTIVOS = {
  semJustaCausa: "A empresa me demitiu",
  pedido: "Eu pedi demissão",
  acordo: "Fizemos um acordo",
  fimDoContrato: "O contrato acabou no prazo",
  justaCausa: "Justa causa",
};
const data = (texto) => { const [a, m, d] = texto.split("-").map(Number); return Date.UTC(a, m - 1, d); };
const partes = (t) => { const d = new Date(t); return [d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()]; };
/** Mesmo dia, n meses depois; 31 de janeiro mais um mês vira o último dia de fevereiro. */
function maisMeses(t, n) {
  const [a, m, d] = partes(t);
  return Date.UTC(a, m + n, Math.min(d, new Date(Date.UTC(a, m + n + 1, 0)).getUTCDate()));
}
export function anosCompletos(inicio, fim) {
  let anos = 0;
  while (maisMeses(inicio, (anos + 1) * 12) <= fim + DIA) anos++;
  return anos;
}
/** 13º: conta o mês do calendário em que trabalhou 15 dias ou mais. */
export function mesesDo13(inicio, fim) {
  const [ano, ultimo] = partes(fim);
  let meses = 0;
  for (let m = 0; m <= ultimo; m++) {
    const de = Math.max(inicio, Date.UTC(ano, m, 1)), ate = Math.min(fim, Date.UTC(ano, m + 1, 0));
    if ((ate - de) / DIA + 1 >= 15) meses++;
  }
  return meses;
}
/** Férias proporcionais: meses desde o último aniversário na empresa; sobra de 15 dias ou mais conta como mês. */
export function mesesDeFerias(inicio, fim) {
  const desde = maisMeses(inicio, anosCompletos(inicio, fim) * 12);
  let meses = 0;
  while (maisMeses(desde, meses + 1) <= fim + DIA) meses++;
  const sobra = (fim - maisMeses(desde, meses)) / DIA + 1;
  return Math.min(12, meses + (sobra >= 15 ? 1 : 0));
}

export function rescisao({ salario, entrada, saida, motivo, aviso = "indenizado", feriasVencidas = 0, saldoFgts = 0, dependentes = 0 }) {
  const inicio = data(entrada), fim = data(saida);
  if (!(fim >= inicio)) throw new Error("A saída tem que ser depois da entrada.");
  const [ano, mes, diaSaida] = partes(fim), diaria = salario / 30;
  const doMes = Math.max(inicio, Date.UTC(ano, mes, 1)), ultimoDia = new Date(Date.UTC(ano, mes + 1, 0)).getUTCDate();
  const trabalhou = diaSaida === ultimoDia && doMes === Date.UTC(ano, mes, 1) ? 30 : Math.min(30, (fim - doMes) / DIA + 1);

  const daEmpresa = motivo === "semJustaCausa" || motivo === "acordo";
  const diasAviso = daEmpresa ? Math.min(90, 30 + 3 * anosCompletos(inicio, fim)) : 30;
  const indenizado = daEmpresa && aviso === "indenizado", pagos = motivo === "acordo" ? diasAviso / 2 : diasAviso;
  // O aviso pago sem trabalhar conta como tempo de casa para o 13º e as férias.
  const projetado = indenizado ? fim + pagos * DIA : fim;
  const perde = motivo === "justaCausa";
  // Se o aviso vira o ano, os meses dos dois anos somam.
  const viraAno = partes(projetado)[0] > ano;
  const avos13 = perde ? 0 : viraAno ? mesesDo13(inicio, Date.UTC(ano, 11, 31)) + mesesDo13(inicio, projetado) : mesesDo13(inicio, projetado);
  const avosFerias = perde ? 0 : mesesDeFerias(inicio, projetado);
  const fechouAno = anosCompletos(inicio, projetado) - anosCompletos(inicio, fim);

  const saldo = centavos(diaria * trabalhou), decimo = centavos(salario / 12 * avos13);
  const proporcional = salario / 12 * (avosFerias + 12 * (perde ? 0 : fechouAno)), vencidas = salario * feriasVencidas;
  const multa = motivo === "semJustaCausa" ? 0.4 : motivo === "acordo" ? 0.2 : 0;
  const semAviso = motivo === "pedido" && aviso === "naoCumprido";
  const prazo = new Date(fim + 10 * DIA).toLocaleDateString("pt-BR", { timeZone: "UTC" });
  const saque = { semJustaCausa: "Você pode sacar todo o FGTS e pedir o seguro-desemprego, se tiver o tempo exigido.", acordo: "Você pode sacar até 80% do FGTS. Acordo não dá seguro-desemprego.", fimDoContrato: "Você pode sacar o FGTS deste contrato.", pedido: "Quem pede demissão não saca o FGTS agora: ele continua guardado.", justaCausa: "Na justa causa o FGTS fica guardado." }[motivo];

  return fechar([
    ganho("saldo", "Dias trabalhados no mês", saldo, `${plural(trabalhou, "dia", "dias")} de ${reais.format(diaria)}.`),
    ganho("aviso", "Aviso prévio", indenizado ? diaria * pagos : 0, `30 dias, mais 3 por ano de casa: ${plural(diasAviso, "dia", "dias")}${motivo === "acordo" ? ", pagos pela metade no acordo" : ""}.`),
    ganho("decimo", "13º proporcional", decimo, `${avos13} de 12 meses${indenizado ? ", contando o aviso" : ""}.`),
    ganho("vencidas", "Férias vencidas", vencidas, `${plural(feriasVencidas, "período", "períodos")} que você não tirou.`),
    ganho("proporcionais", "Férias proporcionais", proporcional, `${avosFerias + 12 * (perde ? 0 : fechouAno)} de 12 meses${indenizado ? ", contando o aviso" : ""}.`),
    ganho("terco", "Um terço das férias", (vencidas + proporcional) / 3, "Sobre todas as férias acima."),
    ...impostos(saldo, dependentes, "", " do salário"),
    ...(decimo ? impostos(decimo, dependentes, "13", " do 13º") : []),
    desconto("semAviso", "Aviso não cumprido", semAviso ? salario : 0, "A empresa pode descontar até 30 dias."),
    fora("multa", `Multa do FGTS (${multa * 100}%)`, saldoFgts * multa, `Sobre ${reais.format(saldoFgts)}. Vai para a conta do FGTS.`),
  ], [`O pagamento tem que cair até ${prazo}.`, saque]);
}

/** Compara com o papel. Até R$ 1 de diferença é arredondamento. */
export function comparar({ sinal, valor }, noPapel) {
  const falta = centavos(noPapel - valor);
  if (Math.abs(falta) <= 1) return { certo: true, texto: "Bateu" };
  const contra = sinal < 0 ? falta > 0 : falta < 0;
  return { certo: false, contra, diferenca: Math.abs(falta), texto: `${reais.format(Math.abs(falta))} a ${falta > 0 ? "mais" : "menos"}` };
}
