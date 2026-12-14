# Prometeu

<img width="640" height="640" alt="prometeu-logo" src="https://github.com/user-attachments/assets/3e0734cd-9a5d-4431-abf5-ba3413eea5d3" />

Conversor local de PDF textual para EPUB 3 reflowable. Código original Apache-2.0.
Não há conta, serviço remoto, telemetria ou download durante conversão.

## Implemented

Conversão de PDF textual simples, em uma coluna, pelos modelos físico e semântico.
Inspeção e extração em subprocessos supervisionados; parágrafos reflowable,
continuidade conservadora entre páginas, headings H1/H2/H3, capítulos e TOC
hierárquico. A limpeza remove margens recorrentes e paginação simples ou decorada
sequenciada, desfaz hifenização ASCII corroborada e aplica NFC somente ao texto dos
runs semânticos. O EPUB 3 passa por validação interna antes da publicação atômica.

```sh
prometeu convert tests/fixtures/sample.pdf
prometeu convert entrada.pdf -o saida.epub --title "Título" --language pt-BR
```

Saída existente é recusada por padrão. `--force` permite substituí-la depois da
validação; entrada, seus hardlinks e destinos symlink são rejeitados. Em diretórios
com escritores concorrentes, prefira saída distinta: `--force` não oferece
comparação e troca atômica contra mudanças após a última verificação.

## Ingestão para o vault (0.2.0)

`prometeu ingest` lê PDF, EPUB e DOCX e publica uma nota Markdown por documento num
vault do Obsidian já existente, com frontmatter de proveniência (hash, formato,
origem) e âncoras `^p-...` por parágrafo. A leitura roda num worker supervisionado,
sem rede.

```sh
prometeu ingest livro.epub relatorio.docx artigo.pdf --vault ~/brain
prometeu ingest pasta_com_documentos --vault ~/brain
```

Reingerir o mesmo arquivo não muda nada. Nota cuja parte gerada foi editada à mão
não é sobrescrita (`VAULT_NOTE_EDITED`); o texto abaixo da linha-sentinela e as chaves
do frontmatter que você acrescentou são preservados. PDF digitalizado, EPUB com DRM e
DOCX corrompido são recusados com código de erro.

Para substituir mesmo assim a parte gerada de uma nota editada à mão, use `--force`:

```sh
prometeu ingest livro.epub --vault ~/brain --force
```

A nota antiga é copiada antes, byte a byte, para `.prometeu/backup/` (aviso
`VAULT_BACKUP_SAVED` com o caminho). O texto abaixo da linha-sentinela e as chaves de
frontmatter suas continuam preservados. Nota sem sentinela ou sem frontmatter segue
recusada, mesmo com `--force`.

No Windows, a supervisão usa Job Objects e o prazo é cooperativo entre etapas, com
diferenças documentadas em [SECURITY.md](SECURITY.md).

## Experimental

MVP verificado com dados sintéticos em macOS e Linux, Python 3.11–3.13, EPUBCheck
5.3.0 e Kindle Previewer 4.0.0. A matriz hospedada de seis jobs também passou no
GitHub Actions. As heurísticas são conservadoras e restritas a PDF textual simples
em uma coluna. A validação interna aceita somente o perfil produzido pelo builder;
EPUBCheck e Kindle continuam sendo verificações externas distintas. Consulte
[execução](docs/execution-status.md) e [gates](docs/gates.md).

## Escopo e limites

Gates A–E concluídos: 5/5; MVP: 100% do escopo definido. OCR, notas de rodapé,
layouts multicoluna, imagens, IA e associação de notas permanecem fora do
escopo. O Kindle Previewer registrou apenas o aviso não bloqueante de capa ausente;
capas e imagens não pertencem ao MVP.

## Desenvolvimento

Para começar a manter o projeto, leia o
[guia de arquitetura e manutenção](docs/guia-de-manutencao.md).

Python 3.11+. No ambiente inicial, intérpretes locais ficam em `.python/`.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -c constraints.txt -e '.[dev]'
python -m ruff check .
python -m ruff format --check .
python -m mypy src/prometeu
python -m pytest
python -m build
prometeu --help
prometeu convert --help
prometeu ingest --help
```

Consulte [contratos](docs/architecture.md), [dependências](docs/dependencies.md),
[segurança](SECURITY.md) e [contribuição](CONTRIBUTING.md).
Os documentos PDF preexistentes não são fixtures autorizadas para redistribuição.

## Desktop — prévia em desenvolvimento

Alpha em `apps/desktop`: seleção e inspeção nativas, edição de título, autor,
idioma e identificador, conversão pelo pipeline real, destino seguro, resultado
explícito e localização no Finder. Não persiste biblioteca. Frontend, bridges
Python e fluxos nativos foram testados em macOS arm64. Cargo.lock está versionado;
fechar durante inspeção ou conversão encerra somente os processos do aplicativo.

A CLI continua independente de Node/React/Rust. Consulte
[instruções desktop](apps/desktop/README.md), [arquitetura](docs/frontend/architecture.md)
e [handoff](docs/handoffs/frontend-desktop-handoff.md). O scorecard combinado está
em [prontidão de release](docs/release-readiness.md).
