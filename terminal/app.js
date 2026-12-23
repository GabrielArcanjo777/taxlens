const $ = (id) => document.getElementById(id);
const tela = $("tela");
const campo = $("comando");
const historico = [];
let posicao = 0;
let ocupado = true;
let worker;

// Quantas letras cabem numa linha. Abaixo de 48 as tabelas quebram demais: melhor rolar para o lado.
function largura() {
  const estilo = getComputedStyle(tela);
  const util = tela.clientWidth - parseFloat(estilo.paddingLeft) - parseFloat(estilo.paddingRight);
  return Math.max(48, Math.min(110, Math.floor(util / $("medida").getBoundingClientRect().width * 10)));
}

function escrever(classe, texto) {
  const bloco = document.createElement("div");
  bloco.className = classe;
  if (texto !== undefined) bloco.textContent = texto;
  $("saida").append(bloco);
  return bloco;
}

function liberar(sim) {
  ocupado = !sim;
  for (const botao of document.querySelectorAll("[data-comando]")) botao.disabled = !sim;
}

function rodar(linha) {
  if (ocupado || !linha.trim()) return;
  if (/^(limpar|clear|cls)$/i.test(linha.trim())) $("saida").replaceChildren();
  else escrever("digitado", linha);
  if (historico.at(-1) !== linha) historico.push(linha);
  posicao = historico.length;
  campo.value = "";
  liberar(false);
  worker.postMessage({ linha, largura: largura() });
}

const respostas = {
  pronto() {
    $("espera").hidden = true;
    $("saida").replaceChildren();
    liberar(true);
    rodar("resumo");
  },
  falhou({ detalhe }) {
    $("espera").hidden = false;
    $("espera-texto").textContent = `Não deu para abrir o Python (${detalhe}). Confira a conexão.`;
    $("de-novo").hidden = false;
  },
  saida({ html, arquivos }) {
    const bloco = escrever("resposta");
    bloco.innerHTML = html; // o Rich escapa tudo o que não é cor
    for (const { nome, texto } of arquivos) {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([texto], { type: "text/csv" }));
      link.download = nome;
      link.textContent = `Baixar ${nome}`;
      bloco.append(link);
    }
    liberar(true);
    const alvo = bloco.previousElementSibling ?? bloco;
    if (historico.length > 1) tela.scrollTop = alvo.offsetTop - tela.offsetTop - 12;
  },
  erro({ detalhe }) {
    escrever("resposta", `O programa parou com um erro: ${detalhe}`);
    liberar(true);
  },
};

function abrir() {
  worker?.terminate();
  liberar(false);
  $("espera").hidden = false;
  $("espera-texto").textContent = "Abrindo o Python no seu navegador. São uns 12 MB na primeira vez.";
  $("de-novo").hidden = true;
  worker = new Worker("worker.js", { type: "module" });
  worker.onmessage = ({ data }) => respostas[data.tipo](data);
  worker.onerror = (evento) => respostas.falhou({ detalhe: evento.message || "o navegador bloqueou" });
}

$("linha").addEventListener("submit", (evento) => {
  evento.preventDefault();
  rodar(campo.value);
});
campo.addEventListener("keydown", (evento) => {
  const passo = { ArrowUp: -1, ArrowDown: 1 }[evento.key];
  if (!passo || !historico.length) return;
  evento.preventDefault();
  posicao = Math.max(0, Math.min(historico.length, posicao + passo));
  campo.value = historico[posicao] ?? "";
});
for (const botao of document.querySelectorAll("[data-comando]")) {
  botao.addEventListener("click", () => rodar(botao.dataset.comando));
}
$("de-novo").addEventListener("click", abrir);
abrir();
