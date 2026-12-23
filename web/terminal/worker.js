// Roda o Python fora da tela principal, para a página não travar.
const PYODIDE = "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/";
const PASTA = "/home/pyodide";
let terminal;

async function abrir() {
  const { loadPyodide } = await import(PYODIDE + "pyodide.mjs");
  const python = await loadPyodide({ indexURL: PYODIDE });
  const resposta = await fetch("taxlens.zip");
  if (!resposta.ok) throw new Error(`taxlens.zip respondeu ${resposta.status}`);
  python.unpackArchive(await resposta.arrayBuffer(), "zip", { extractDir: `${PASTA}/app` });
  python.runPython(`import os, sys; sys.path.insert(0, "${PASTA}/app"); os.chdir("${PASTA}")`);
  terminal = python.pyimport("ponte").Terminal(PASTA);
  postMessage({ tipo: "pronto" });
}

const aberto = abrir().catch((erro) => postMessage({ tipo: "falhou", detalhe: String(erro.message || erro) }));

onmessage = async ({ data }) => {
  await aberto;
  if (!terminal) return;
  try {
    postMessage({ tipo: "saida", ...JSON.parse(terminal.rodar(data.linha, data.largura)) });
  } catch (erro) {
    postMessage({ tipo: "erro", detalhe: String(erro.message || erro).trim().split("\n").at(-1) });
  }
};
