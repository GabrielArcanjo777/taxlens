import { ler, milhar } from "../numeros.js";
import { MOTIVOS, comparar, decimoTerceiro, ferias, rescisao, salarioDoMes } from "../trabalho.js";

const $ = (id) => document.getElementById(id);
const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const el = (tag, props = {}, ...filhos) => { const no = Object.assign(document.createElement(tag), props); no.append(...filhos); return no; };

const hoje = new Date();
const dia = (d) => [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join("-");
const DEPENDENTES = ["dependentes", "Dependentes no imposto de renda", "numero", 0, 15];
// [id, nome, tipo, valor inicial, máximo ou opções, mostrar se]
const TELAS = {
  salario: { titulo: "Salário do mês", rotulo: "deve cair na conta", calcular: salarioDoMes, campos: [
    ["extras50", "Horas extras em dia comum", "numero", 0, 200], ["extras100", "Horas extras em domingo ou feriado", "numero", 0, 100],
    ["descansos", "Domingos e feriados no mês", "numero", 5, 12, (d) => d.extras50 > 0 || d.extras100 > 0],
    ["faltas", "Faltas sem justificativa", "numero", 0, 30], DEPENDENTES,
    ["valeTransporte", "Recebo vale-transporte", "marca", false], ["aprendiz", "Sou jovem aprendiz", "marca", false]] },
  ferias: { titulo: "Férias", rotulo: "deve cair antes de você sair", calcular: ferias, campos: [
    ["dias", "Dias de descanso", "numero", 30, 30], DEPENDENTES, ["vendeu", "Vendi 10 dias", "marca", false]] },
  decimo: { titulo: "13º salário", rotulo: "somando as duas parcelas", calcular: decimoTerceiro, campos: [
    ["meses", "Meses trabalhados no ano", "numero", 12, 12], DEPENDENTES] },
  rescisao: { titulo: "Rescisão", rotulo: "deve cair na conta", calcular: rescisao, campos: [
    ["motivo", "Como foi a saída", "escolha", "semJustaCausa", MOTIVOS],
    ["aviso", "Aviso prévio", "escolha", "indenizado", (d) => d.motivo === "pedido" ? { trabalhado: "Cumpri", naoCumprido: "Não cumpri" } : { indenizado: "Não precisei trabalhar", trabalhado: "Trabalhei no aviso" }, (d) => ["semJustaCausa", "acordo", "pedido"].includes(d.motivo)],
    ["entrada", "Entrei em", "data", dia(new Date(hoje.getFullYear() - 2, hoje.getMonth(), 1))], ["saida", "Último dia", "data", dia(hoje)],
    ["feriasVencidas", "Férias vencidas que não tirei", "numero", 0, 3], ["saldoFgts", "Saldo do FGTS desta empresa", "reais", 0], DEPENDENTES] },
};
const valores = Object.fromEntries(Object.entries(TELAS).map(([tipo, { campos }]) => [tipo, Object.fromEntries(campos.map(([id, , , inicial]) => [id, inicial]))]));
const papel = {};
let tipo = "salario";

function campo([id, nome, qual, , extra, seHouver]) {
  const dados = valores[tipo];
  if (seHouver && !seHouver(dados)) return null;
  let entrada;
  if (qual === "marca") {
    entrada = el("input", { type: "checkbox", id, checked: dados[id] });
    entrada.addEventListener("change", () => { dados[id] = entrada.checked; atualizar(); });
    return el("label", { className: "marcar" }, entrada, " " + nome);
  }
  if (qual === "escolha") {
    const opcoes = typeof extra === "function" ? extra(dados) : extra;
    if (!(dados[id] in opcoes)) [dados[id]] = Object.keys(opcoes);
    entrada = el("select", { id }, ...Object.entries(opcoes).map(([valor, texto]) => el("option", { value: valor, selected: valor === dados[id] }, texto)));
  } else if (qual === "data") entrada = el("input", { id, type: "date", value: dados[id], min: "1970-01-01", max: "2099-12-31" });
  else if (qual === "reais") entrada = el("input", { id, inputMode: "decimal", maxLength: 12, value: milhar.format(dados[id]) });
  else entrada = el("input", { id, type: "number", inputMode: "numeric", min: 0, max: extra, step: 1, value: dados[id] });
  entrada.addEventListener(qual === "escolha" ? "change" : "input", () => {
    dados[id] = qual === "numero" ? Math.min(extra, Math.max(0, Math.trunc(Number(entrada.value) || 0))) : qual === "reais" ? ler(entrada.value) : entrada.value;
    if (qual === "escolha" || TELAS[tipo].campos.some((c) => c[5])) mostrarCampos(id);
    atualizar();
  });
  return el("div", {}, el("label", { htmlFor: id }, nome), qual === "reais" ? el("span", { className: "reais" }, entrada) : entrada);
}
/** Redesenha só se algum campo entrou ou saiu, para não tirar o cursor de quem está digitando. */
function mostrarCampos(mantem) {
  const visiveis = TELAS[tipo].campos.filter((c) => !c[5] || c[5](valores[tipo])).map(([id]) => id).join() + (valores[tipo].motivo ?? "");
  if (mantem && $("campos").dataset.visiveis === visiveis) return;
  $("campos").dataset.visiveis = visiveis;
  $("campos").replaceChildren(...TELAS[tipo].campos.map(campo).filter(Boolean));
  if (mantem) $(mantem)?.focus();
}

function linha(item) {
  const { id, nome, valor, conta, sinal } = item, chave = `${tipo}.${id}`;
  const caixa = el("li", { className: sinal < 0 ? "menos" : "" }, el("details", {},
    el("summary", {}, el("span", {}, nome), el("b", {}, (sinal < 0 ? "- " : "") + reais.format(valor))), el("p", {}, conta)));
  if (!$("comparar").checked) return caixa;
  const entrada = el("input", { inputMode: "decimal", maxLength: 12, value: papel[chave] ?? "", placeholder: "no papel" });
  entrada.setAttribute("aria-label", `${nome}: quanto veio no papel`);
  const saida = el("output");
  const conferir = () => {
    const r = papel[chave]?.trim() ? comparar(item, ler(papel[chave])) : null;
    saida.textContent = r?.texto ?? ""; saida.className = r?.contra ? "contra" : "";
  };
  entrada.addEventListener("input", () => { papel[chave] = entrada.value; conferir(); veredito(); });
  conferir();
  caixa.append(el("div", { className: "papel" }, saida, entrada));
  return caixa;
}

let conta = null;
function veredito() {
  const preenchidas = conta.linhas.filter(({ id }) => papel[`${tipo}.${id}`]?.trim());
  $("veredito").hidden = !$("comparar").checked || !preenchidas.length;
  const saldo = preenchidas.reduce((soma, item) => {
    const { certo, contra, diferenca } = comparar(item, ler(papel[`${tipo}.${item.id}`]));
    return certo ? soma : soma + (contra ? diferenca : -diferenca);
  }, 0);
  $("veredito").textContent = saldo > 1 ? `Pelo que você preencheu, faltam ${reais.format(saldo)}.` : saldo < -1 ? `Veio ${reais.format(-saldo)} a mais do que esta conta. Pode ser acordo do sindicato ou alguma média.`
    : `${preenchidas.length === 1 ? "A linha que você preencheu bateu" : "O que você preencheu bateu"}.`;
}

function atualizar() {
  const tela = TELAS[tipo], salario = ler($("salario").value);
  $("titulo-cupom").textContent = tela.titulo;
  $("rotulo").textContent = tela.rotulo;
  try {
    conta = tela.calcular({ salario, ...valores[tipo] });
    $("alerta").hidden = true;
  } catch (erro) {
    $("alerta").textContent = erro.message; $("alerta").hidden = false;
    return;
  }
  $("liquido").textContent = reais.format(conta.liquido);
  const abertas = new Set([...$("linhas").querySelectorAll("details[open]")].map((d) => d.dataset.id));
  $("linhas").replaceChildren(...conta.linhas.map((item) => {
    const no = linha(item), detalhe = no.querySelector("details");
    detalhe.dataset.id = item.id; detalhe.open = abertas.has(item.id);
    return no;
  }));
  $("avisos").replaceChildren(...conta.avisos.map((aviso) => el("li", {}, aviso)));
  veredito();
}

for (const opcao of document.querySelectorAll("[name=tipo]")) opcao.addEventListener("change", () => { tipo = opcao.value; mostrarCampos(); atualizar(); });
$("salario").addEventListener("input", atualizar);
$("salario").addEventListener("blur", () => { $("salario").value = milhar.format(ler($("salario").value)); });
$("comparar").addEventListener("change", atualizar);
$("conta").addEventListener("submit", (evento) => evento.preventDefault());
tipo = document.querySelector("[name=tipo]:checked").value;
mostrarCampos();
atualizar();
