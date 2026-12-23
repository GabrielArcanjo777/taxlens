# TaxLens

[![CI](https://github.com/GabrielArcanjo777/taxlens/actions/workflows/ci.yml/badge.svg)](https://github.com/GabrielArcanjo777/taxlens/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

> Quanto do seu dinheiro vira imposto.

**[Fazer a conta no navegador](https://gabrielarcanjo777.github.io/taxlens/)**: ponha seu salário e seus gastos e veja quantos dias do mês vão para imposto. Não precisa instalar nada.

**[Conferir se a empresa pagou certo](https://gabrielarcanjo777.github.io/taxlens/pagamento/)**: salário com horas extras, férias, 13º e rescisão, linha por linha, para comparar com o papel. As contas estão em `web/trabalho.js`.

**[Ver o programa rodando](https://gabrielarcanjo777.github.io/taxlens/terminal/)**: o TaxLens do terminal, com um ano de compras inventadas.

TaxLens puxa sozinho as suas compras do banco (Open Finance), lê as notas fiscais (NFC-e), junta com o seu contracheque e mostra, direto no terminal, quanto você pagou de imposto no ano: total, % do salário, dias trabalhando pro governo, por categoria, por mês e por loja.

Tudo roda **local**: os dados ficam num SQLite no seu computador (`~/.taxlens/taxlens.db`).

Trecho do que sai em `taxlens --demo resumo` (dados fictícios até o mês passado, então os números mudam):

```
╭─ raio-x 2026 ──────────────────────────────────────────╮
│                                                        │
│  total pago em impostos                   R$ 7.537,58  │
│  do seu salário bruto                           24,5%  │
│  dias trabalhando pro governo               89 de 365  │
│                                                        │
│  nas compras com nota (170 notas)         R$ 5.014,07  │
│  INSS (11 meses)                          R$ 2.523,51  │
│  imposto de renda                             R$ 0,00  │
│  de tudo que você comprou           25,5% era imposto  │
│                                                        │
│  imposto por categoria                                 │
│  Mercado       ████████████████████████  R$ 2.344,41   │
│  Combustível   ███████████░░░░░░░░░░░░░  R$ 1.044,92   │
│  Eletrônicos   ███████░░░░░░░░░░░░░░░░░    R$ 699,48   │
│  Alimentação   ██████░░░░░░░░░░░░░░░░░░    R$ 580,26   │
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
taxlens --demo resumo # painel com dados fictícios, não precisa de nota nem de banco
taxlens --demo        # modo interativo com os mesmos dados fictícios
taxlens               # abre o modo interativo:  taxlens › _
```

Dentro do modo interativo (ou direto: `taxlens resumo 2026`):

| comando | o que faz |
| --- | --- |
| `banco conectar` | liga o TaxLens às suas contas e cartões pelo Meu Pluggy (uma vez só) |
| `sincronizar` | puxa as compras novas do banco e os cupons novos da pasta |
| `importar <foto\|link\|arquivo.html>` | importa uma NFC-e |
| `contracheque 2026-09 --bruto 2800 --inss 229,41 --irrf 0` | lança o mês |
| `resumo [ano]` | painel com o raio-x do ano |
| `notas [ano]` | lista as notas |
| `exportar [ano]` | salva as notas em CSV (abre no Excel) |
| `categoria <cnpj> <categoria>` | corrige a categoria de uma loja (o CNPJ está no cupom e no CSV exportado) |
| `remover <chave>` | apaga uma nota; basta o final da chave que aparece em `notas` |

### Automático: puxar do banco (Open Finance)

Não existe (ainda) um site oficial onde o consumidor do RJ veja todas as NFC-e do próprio CPF: a SEFAZ-RJ só consulta pela chave do cupom, e a Plataforma da Reforma Tributária (consumo.tributos.gov.br) não mostra notas para pessoa física. Mas toda compra passa pelo banco. O TaxLens usa o **[Meu Pluggy](https://meu.pluggy.ai)** (gratuito para uso pessoal, até 5 conexões, autorizado pelo Banco Central) para puxar as compras do cartão, débito e Pix:

1. Crie sua conta em [meu.pluggy.ai](https://meu.pluggy.ai) e conecte seus bancos e cartões (a autorização é feita por você, no app do banco).
2. Entre em [dashboard.pluggy.ai](https://dashboard.pluggy.ai) com a mesma conta, conecte o **MeuPluggy** pelo app Demo e copie o **Client ID**, o **Client Secret** (em Applications) e o **ID de cada conexão**.
3. Rode `taxlens banco conectar` e cole esses dados. O Client Secret vai para o cofre do sistema (Gerenciador de Credenciais do Windows), nunca para arquivo.
4. Daí em diante é só `taxlens sincronizar`.

Compras do banco não trazem nota, então o imposto delas é **estimado** pela categoria: com 3 notas ou mais de uma categoria (que informem o imposto), vale a média das suas notas; antes disso, uma média aproximada na linha da tabela do IBPT. Quando a mesma compra também tem nota importada (mesmo valor e data), vale o valor exato da nota e a compra não é contada duas vezes. Transferências, Pix para pessoas, salário, investimentos e pagamento de fatura ficam de fora. O que vier do banco sem categoria também fica, e o `sincronizar` avisa quantos foram.

### Plano B: pasta de cupons

Para ter o valor exato do cupom sem digitar nada:

1. Instale o Google Drive ou o OneDrive no PC e escolha uma pasta sincronizada, por exemplo `Drive\Cupons`.
2. No celular, tire a foto do cupom (com o QR Code nítido) e salve nessa pasta pelo app do Drive/OneDrive.
3. No PC, rode `taxlens sincronizar "<caminho da pasta>"` uma vez. Depois é só `taxlens sincronizar`: ele lembra a pasta, importa as fotos novas e pula as que já foram lidas (mesmo se renomeadas).

Também vale salvar na pasta páginas `.html` da nota ou um `.txt` com links do QR Code (um por linha). Sem pasta configurada, o TaxLens usa `~/TaxLens/cupons`.

### Como importar uma nota avulsa

No modo interativo basta **colar o link do QR Code** ou **arrastar a foto do cupom** (ou a página `.html` salva) para o terminal e apertar Enter. Não precisa digitar `importar`.

1. **Foto do cupom:** arraste o arquivo, ou `importar ~/Downloads/cupom.jpg` (o QR Code é lido com OpenCV)
2. **Link do QR Code:** aponte a câmera do celular pro QR, copie o link e cole no TaxLens
3. **Página salva:** abra o link no navegador, salve como `.html` e arraste o arquivo

Só a chave de 44 dígitos não basta: a consulta por chave na SEFAZ pede CAPTCHA.

## Arquitetura

```
taxlens/
  coletores/   # Coletor: QR Code, pasta de cupons e Open Finance (Meu Pluggy)
  segredos.py  # credenciais no cofre do sistema (keyring)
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
node --test web/conta.test.mjs       # conta de INSS e IR do site
python scripts/montar_site.py        # site em dist/site (vai para a branch gh-pages)
```

A CI roda os testes em Linux e Windows, com Python 3.10, 3.12 e 3.13. Lint, bandit e pip-audit rodam uma vez, no Linux.

## Privacidade e segurança

Seus dados ficam só no seu computador. O TaxLens só acessa sites `*.gov.br` e, se você conectar o banco, a API do Meu Pluggy. Detalhes em [SECURITY.md](SECURITY.md).

## Limitações

- O imposto das compras é o **valor aproximado** que a nota informa (Lei 12.741/2012).
- Se a nota não informa o imposto, ela entra com R$ 0,00 e o TaxLens avisa na importação.
- O parser foi escrito para o layout padrão da página de consulta da NFC-e e testado com uma nota de exemplo. Se a SEFAZ do seu estado usar outro layout, salve a página em `tests/fixtures/` e ajuste `parsers/nfce.py`.

## Como foi feito

Programei com ajuda de IA (Claude Code), no código, nos testes e na documentação.

## Roadmap

- [x] MVP: QR Code, contracheque, resumo no terminal
- [x] Sincronizar automático pelo banco (Open Finance via Meu Pluggy)
- [x] Pasta de cupons (foto do celular via Drive/OneDrive)
- [ ] Coletor da Plataforma da Reforma Tributária, quando ela passar a mostrar notas para pessoa física (out/2026: ainda não mostra)
- [ ] Coletor de NF-e via web service da SEFAZ com e-CPF
- [x] Exportar CSV
- [ ] Relatório em PDF
- [ ] Dashboard web
