import { calcular } from "./conta.js";

const $ = (id) => document.getElementById(id);
const GASTOS = [
  ["mercado", "Mercado", 700],
  ["servicos", "Contas de casa", 350],
  ["combustivel", "Gasolina", 200],
  ["alimentacao", "Lanche e restaurante", 200],
  ["farmacia", "Farmácia", 80],
  ["vestuario", "Roupa e calçado", 120],
  ["eletronicos", "Eletrônicos", 100],
  ["outros", "Outras compras", 150],
];
const DIAS = 30;

const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
const milhar = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
const semMovimento = matchMedia("(prefers-reduced-motion: reduce)");
const aliquotas = await (await fetch("aliquotas.json")).json();

/** "2.800,50", "2800.5" e "2800" viram número; o que não der vira zero. */
function ler(campo) {
  let texto = campo.value.replace(/[^\d.,]/g, "");
  if (texto.includes(",")) texto = texto.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(texto)) texto = texto.replace(/\./g, "");
  return Math.min(Number.parseFloat(texto) || 0, 9_999_999);
}

for (const [categoria, nome, exemplo] of GASTOS) {
  const linha = document.createElement("div");
  linha.className = "gasto";
  linha.innerHTML = `<label for="${categoria}">${nome}</label>
    <span class="reais"><input id="${categoria}" inputmode="decimal" maxlength="12" value="${exemplo}" aria-describedby="${categoria}-imposto"></span>
    <output id="${categoria}-imposto" for="${categoria}"></output>`;
  $("gastos").append(linha);
}
$("dias").append(...Array.from({ length: DIAS }, (_, indice) => {
  const item = document.createElement("li");
  item.style.setProperty("--i", indice);
  return item;
}));

function linha(nome, valor) {
  const caixa = document.createElement("div");
  const termo = document.createElement("dt");
  const dado = document.createElement("dd");
  termo.textContent = nome;
  dado.textContent = reais.format(valor);
  caixa.append(termo, dado);
  return caixa;
}

/** Leva o número do valor que está na tela até o novo em 0,4 s. */
const rolagens = new Map();
function rolar(campo, valor) {
  const alvo = $(campo);
  const partida = rolagens.get(campo)?.atual ?? 0;
  cancelAnimationFrame(rolagens.get(campo)?.quadro);
  if (semMovimento.matches || document.hidden || partida === valor) {
    rolagens.set(campo, { atual: valor });
    alvo.textContent = reais.format(valor);
    return;
  }
  const passo = { atual: partida };
  rolagens.set(campo, passo);
  let inicio;
  const quadro = (agora) => {
    inicio ??= agora;
    const tempo = Math.min((agora - inicio) / 400, 1);
    passo.atual = tempo === 1 ? valor : partida + (valor - partida) * (1 - (1 - tempo) ** 3);
    alvo.textContent = reais.format(passo.atual);
    if (tempo < 1) passo.quadro = requestAnimationFrame(quadro);
  };
  passo.quadro = requestAnimationFrame(quadro);
}

function atualizar() {
  const salario = ler($("salario"));
  const comCarteira = $("carteira").checked;
  const gastos = Object.fromEntries(GASTOS.map(([categoria]) => [categoria, ler($(categoria))]));
  const conta = calcular({ salario, comCarteira, gastos, aliquotas });
  // Soma os valores já arredondados: quem refizer a conta do cupom tem que chegar no mesmo total.
  const nasCompras = Object.values(conta.compras).reduce((soma, valor) => soma + Math.round(valor), 0);
  const total = nasCompras + Math.round(conta.inss) + Math.round(conta.ir);

  for (const [categoria] of GASTOS) {
    const campo = $(`${categoria}-imposto`);
    const texto = reais.format(conta.compras[categoria]);
    if (campo.textContent && campo.textContent !== texto && !semMovimento.matches) {
      campo.animate([{ transform: "scale(1.3)" }, { transform: "none" }], { duration: 220, easing: "ease-out" });
    }
    campo.textContent = texto;
  }

  const dias = conta.parte === null ? 0 : Math.min(DIAS, Math.round(conta.parte * DIAS));
  rolar("total", total);
  rolar("ano", total * 12);
  $("dias").hidden = conta.parte === null;
  for (const [indice, dia] of [...$("dias").children].entries()) dia.classList.toggle("pago", indice < dias);
  $("frase").textContent = conta.parte === null
    ? "Ponha quanto você ganha para ver quantos dias de trabalho isso dá."
    : `É como trabalhar ${dias} ${dias === 1 ? "dia" : "dias"} do mês só para pagar imposto.`;

  const origem = [linha("Escondido nas compras", nasCompras)];
  if (comCarteira) origem.unshift(linha("INSS", conta.inss), linha("Imposto de renda", conta.ir));
  $("origem").replaceChildren(...origem);

  const sobra = salario - conta.inss - conta.ir;
  $("alerta").hidden = !salario || conta.gasto <= sobra;
  $("alerta").textContent = `Os gastos somam ${reais.format(conta.gasto)}, mais do que os ${reais.format(sobra)} que caem na conta. Confira os números.`;

  $("barra-total").textContent = `${reais.format(total)} de imposto`;
  $("barra-dias").textContent = conta.parte === null ? "" : `${dias} de ${DIAS} dias`;
}

$("conta").addEventListener("input", atualizar);
$("conta").addEventListener("submit", (evento) => evento.preventDefault());
$("conta").addEventListener("focusin", ({ target }) => target.inputMode === "decimal" && target.select());
$("conta").addEventListener("focusout", ({ target }) => {
  if (target.inputMode === "decimal") target.value = milhar.format(ler(target));
});
new IntersectionObserver(([lado]) => {
  $("barra").classList.toggle("some", lado.isIntersecting);
  if (lado.isIntersecting) $("cupom").classList.add("imprime");
}, { rootMargin: "0px 0px -80px" })
  .observe(document.querySelector(".lado"));
atualizar();
