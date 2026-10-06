# Segurança

## Como o TaxLens protege seus dados

- **Tudo fica no seu computador.** As notas e contracheques vão para um SQLite em `~/.taxlens/`. Não existe servidor, conta ou telemetria.
- **Só acessa sites do governo.** O único acesso à internet é o link do QR Code do cupom, e só se o endereço for `*.gov.br` (inclusive depois de redirecionamentos). IPs, portas diferentes e links com usuário/senha são bloqueados.
- **Nunca envia dados seus.** A consulta é um GET no próprio link do cupom; nada do seu banco sai da máquina.
- **Pasta de cupons.** O `sincronizar` só lê a pasta que você escolheu (sem entrar em subpastas), só arquivos de foto, `.html` e `.txt`, com os mesmos limites de tamanho, e guarda apenas a impressão digital (SHA-256) e o nome dos arquivos já lidos.
- **Entrada desconfiada.** Páginas e arquivos têm limite de tamanho (HTML 5 MB, imagem 20 MB / 60 MP), caracteres de controle são removidos (evita sequências de escape no terminal) e o texto vindo das notas nunca é interpretado como formatação.
- **Integridade.** A chave de acesso tem o dígito verificador conferido; nota com valores inconsistentes é recusada.
- **CSV seguro.** Na exportação, textos que começam com `=`, `+`, `-` ou `@` são neutralizados para não virarem fórmula no Excel.
- **Permissões.** No Linux/macOS a pasta fica `700` e o banco `600`.
- **SQL.** Todas as consultas são parametrizadas.

## Reportar uma vulnerabilidade

Abra uma [Security Advisory privada](https://github.com/GabrielArcanjo777/taxlens/security/advisories/new) em vez de uma issue pública.
