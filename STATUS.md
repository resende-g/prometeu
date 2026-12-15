# STATUS — Estado verificável do Prometeu

- **Data desta revisão:** 2026-12-15
- **Repositório:** `resende-g/prometeu`
- **Branch de referência:** `main` em `7cab23e` (merge do PR #14); trabalho do gate G em andamento na branch `feat/grafo-sinapses` (`83a3177`, sem PR aberto)
- **Versão do pacote:** 0.2.1 (`pyproject.toml`)
- **Estado geral:** conversão PDF → EPUB e ingestão PDF/EPUB/DOCX → Markdown funcionam e estão testadas; o grafo está sendo construído; MCP e interface web são planejados.
- **Limite desta revisão:** lê o repositório, o `git log` das duas branches e o CI hospedado pelo GitHub. Não reexecuta a suíte de testes nem o smoke test manual no Obsidian. Os detalhes e as contagens de cada gate estão em [`docs/execution-status.md`](docs/execution-status.md) e [`docs/gates.md`](docs/gates.md), que continuam sendo os registros detalhados.

## 1. Estado por componente

| Componente | Estado | Evidência e limite |
|---|---|---|
| `prometeu convert` (PDF textual → EPUB 3) | Funciona; MVP fechado | Gates A–E em 2026-09-11; tag `v0.1.0`. Só PDF textual simples, em uma coluna; sem OCR, notas de rodapé, multicoluna nem imagens ([gates.md](docs/gates.md)) |
| `prometeu ingest` (PDF, EPUB, DOCX → Markdown no vault) | Funciona; gate F fechado | Versão 0.2.1; `--force` com backup em `.prometeu/backup/`; testes e2e em `tests/integration/test_ingest_e2e.py` ([execution-status.md](docs/execution-status.md), seção do gate F) |
| Supervisão do worker | Funciona em Linux, macOS e Windows | Limites POSIX no Linux/macOS; Job Objects no Windows, com prazo cooperativo entre etapas e diferenças descritas em [SECURITY.md](SECURITY.md) |
| Smoke test das notas no Obsidian | Pendente | Verificação manual de headings e âncoras ainda não feita |
| Grafo: parser, corpus, regras de estrutura/links/tags/URLs, store SQLite + FTS5 | Na `main` | Tarefas G0–G3 e G9 do [plano](docs/plans/2026-12-14-gates-g-h-i.md), mergeadas pelos PRs #13 e #14 |
| Grafo: regras de normas, julgados, órgãos, obras e pessoas; indexador incremental; consultas | Em andamento, fora da `main` | Tarefas G4–G8, G10 e G12 commitadas na `feat/grafo-sinapses` (de `ccbb8e6` a `83a3177`) |
| Grafo: notas de entidade, comando `prometeu index`, fechamento E2E | Pendente | Tarefas G11, G13 e G14. **`prometeu index` ainda não existe** |
| Servidor MCP somente leitura | Planejado (gate H) | Começa depois do gate G; dependência do SDK `mcp` já aprovada ([arquitetura §10](docs/design/arquitetura.md)). Nenhum código |
| Interface web local | Planejada (gate I) | Design aprovado em [`docs/design/ui-ux.md`](docs/design/ui-ux.md). Nenhum código |
| Desktop (`apps/desktop`) | Alpha experimental | Tauri + React; testado em macOS arm64; só o caminho `convert` ([apps/desktop/README.md](apps/desktop/README.md)) |
| CI hospedado | Verde na `main` | Run [49446375377](https://github.com/resende-g/prometeu/actions/runs/49446375377) em `7cab23e`: 10 de 10 jobs (ubuntu, macos e windows × Python 3.11–3.13, mais o job do desktop) |
| Identidade visual | Documentada | [`docs/brand/`](docs/brand/README.md); herói e marca desenhados por código; aprovação visual final pendente |
| Licença | Definida | Apache-2.0; nome, logotipo, marca e herói fora da concessão (§6) |

## 2. Falhas conhecidas

- **Teste intermitente no Windows:** o CI do merge do PR #11 (`e736dbb`, run [49201890299](https://github.com/resende-g/prometeu/actions/runs/49201890299)) falhou em `windows-latest / 3.12`; a mesma falha já tinha aparecido em `ee998d2` e não se reproduziu localmente ([execution-status.md](docs/execution-status.md), gate F). Depois dele, o run do merge do PR #12 (`731f8e8`) terminou com um job cancelado (`macos-latest / 3.11`), sem falha de teste, e os runs de `b99d3ce` e `7cab23e` passaram inteiros.
- **Dependências sem correção** no desktop (`glib 0.18.5` e crates sem manutenção), registradas no execution-status.
- **Windows:** prazo cooperativo, `export` não interrompível e corrida de substituição de diretório declarada ([SECURITY.md](SECURITY.md)).

## 3. O que este documento não afirma

- Que o MCP ou a interface web funcionem: não existem ainda.
- Que o grafo extraia corretamente o conteúdo das obras citadas: ele liga obras, doutrina, normas e julgados **citados** nos documentos, não o conteúdo deles.
- Que os testes provem ausência de vulnerabilidades ([SECURITY.md](SECURITY.md)).
