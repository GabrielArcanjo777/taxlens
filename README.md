# TaxLens

[![CI](https://github.com/GabrielArcanjo777/taxlens/actions/workflows/ci.yml/badge.svg)](https://github.com/GabrielArcanjo777/taxlens/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

> Quanto do seu dinheiro vira imposto.

TaxLens lê as notas fiscais do seu CPF (NFC-e), junta com o seu contracheque e mostra, direto no terminal, quanto você pagou de imposto no ano: total, % do salário, dias trabalhando pro governo, por categoria, por mês e por loja.

Tudo roda **local**: os dados ficam num SQLite no seu computador (`~/.taxlens/taxlens.db`).

```
████████╗ █████╗ ██╗  ██╗██╗     ███████╗███╗   ██╗███████╗
╚══██╔══╝██╔══██╗╚██╗██╔╝██║     ██╔════╝████╗  ██║██╔════╝
   ██║   ███████║ ╚███╔╝ ██║     █████╗  ██╔██╗ ██║███████╗
   ██║   ██╔══██║ ██╔██╗ ██║     ██╔══╝  ██║╚██╗██║╚════██║
   ██║   ██║  ██║██╔╝ ██╗███████╗███████╗██║ ╚████║███████║
   ╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝╚══════╝╚═╝  ╚═══╝╚══════╝
```

## Instalação

```bash
git clone https://github.com/GabrielArcanjo777/taxlens.git
cd taxlens
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

## Uso

```bash
taxlens --demo        # abre com dados fictícios (bom pra testar e gravar GIF)
taxlens               # abre o modo interativo:  taxlens › _
```

Dentro do modo interativo (ou direto: `taxlens resumo 2026`):

| comando | o que faz |
| --- | --- |
| `importar <foto\|link\|arquivo.html>` | importa uma NFC-e |
| `contracheque 2026-09 --bruto 2800 --inss 229,41 --irrf 0` | lança o mês |
| `resumo [ano]` | painel com o raio-x do ano |
| `notas [ano]` | lista as notas |
| `exportar [ano]` | salva as notas em CSV (abre no Excel) |
| `categoria <cnpj> <categoria>` | corrige a categoria de uma loja |
| `remover <chave>` | apaga uma nota |

### Como importar uma nota

No modo interativo basta **colar o link do QR Code** ou **arrastar a foto do cupom** (ou a página `.html` salva) para o terminal e apertar Enter. Não precisa digitar `importar`.

1. **Foto do cupom:** arraste o arquivo, ou `importar ~/Downloads/cupom.jpg` (o QR Code é lido com OpenCV)
2. **Link do QR Code:** aponte a câmera do celular pro QR, copie o link e cole no TaxLens
3. **Página salva:** abra o link no navegador, salve como `.html` e arraste o arquivo

Só a chave de 44 dígitos não basta: a consulta por chave na SEFAZ pede CAPTCHA.

## Arquitetura

```
taxlens/
  coletores/   # interface Coletor + ColetorQRCode (v2: gov.br, v3: NFeDistribuicaoDFe)
  parsers/     # leitura da página de consulta da NFC-e
  modelos.py   # Nota, Item, Contracheque
  banco.py     # Repositorio (SQLite local)
  analise.py   # Categorizador + CalculadoraImpostos
  ui.py        # banner, painéis e gráficos no terminal (Rich)
  cli.py       # comandos e modo interativo
tests/
```

Cada fonte de notas é um `Coletor`. Uma fonte nova não mexe no resto do sistema.

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest --cov=taxlens     # testes + cobertura
ruff check .             # lint
bandit -c pyproject.toml -r taxlens   # análise de segurança
pip-audit --skip-editable            # vulnerabilidades nas dependências
```

A CI roda tudo isso em Linux e Windows, Python 3.10 a 3.13.

## Privacidade e segurança

Seus dados nunca saem do computador, e o TaxLens só acessa sites `*.gov.br`. Detalhes em [SECURITY.md](SECURITY.md).

## Limitações

- O imposto das compras é o **valor aproximado** que a nota informa (Lei 12.741/2012).
- O parser foi escrito para o layout padrão da página de consulta da NFC-e e testado com uma nota de exemplo. Se a SEFAZ do seu estado usar outro layout, salve a página em `tests/fixtures/` e ajuste `parsers/nfce.py`.

## Roadmap

- [x] MVP: QR Code, contracheque, resumo no terminal
- [ ] Coletor da Plataforma da Reforma Tributária (gov.br, login feito pelo usuário)
- [ ] Coletor de NF-e via web service da SEFAZ com e-CPF
- [x] Exportar CSV
- [ ] Relatório em PDF
- [ ] Dashboard web
