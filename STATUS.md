# STATUS — Estado verificável do Prometeu

- **Data desta revisão:** 2026-12-17
- **Repositório:** `resende-g/prometeu`
- **Branch de referência:** `main` em `917544d` (merge do PR #16, logo depois do PR #15 em `d7342ca`, que trouxe as regras G4–G8, o indexador e as consultas)
- **Versão do pacote:** 0.3.0 (`pyproject.toml`; gates F+G+H+I; sem tag até o merge)
- **Estado geral:** conversão PDF → EPUB e ingestão PDF/EPUB/DOCX → Markdown funcionam e estão testadas; o grafo (gate G) está concluído nesta branch e aguarda o merge do PR #18; o MCP (gate H) está na `main` e a interface web (gate I) está concluída na branch `feat/interface-grafo`, aguardando PR.
- **Limite desta revisão:** lê o repositório, o `git log` da `main` e o CI hospedado pelo GitHub. Não reexecuta a suíte de testes nem o smoke test manual no Obsidian. Os detalhes e as contagens de cada gate estão em [`docs/execution-status.md`](docs/execution-status.md) e [`docs/gates.md`](docs/gates.md), que continuam sendo os registros detalhados.

## 1. Estado por componente

| Componente | Estado | Evidência e limite |
|---|---|---|
| `prometeu convert` (PDF textual → EPUB 3) | Funciona; MVP fechado | Gates A–E em 2026-09-11; tag `v0.1.0`. Só PDF textual simples, em uma coluna; sem OCR, notas de rodapé, multicoluna nem imagens ([gates.md](docs/gates.md)) |
| `prometeu ingest` (PDF, EPUB, DOCX → Markdown no vault) | Funciona; gate F fechado | Versão 0.2.1; `--force` com backup em `.prometeu/backup/`; testes e2e em `tests/integration/test_ingest_e2e.py` ([execution-status.md](docs/execution-status.md), seção do gate F) |
| Supervisão do worker | Funciona em Linux, macOS e Windows | Limites POSIX no Linux/macOS; Job Objects no Windows, com prazo cooperativo entre etapas e diferenças descritas em [SECURITY.md](SECURITY.md) |
| Smoke test das notas no Obsidian | Pendente | Verificação manual de headings e âncoras ainda não feita |
| Grafo: parser, corpus, regras, store SQLite + FTS5, indexador incremental, consultas e notas de entidade (tarefas G0–G12) | Concluído nesta branch; aguarda merge do PR #18 | G0–G10 e G12 já estavam na `main` (PRs #13, #14 e #15); G11 em `aed3889`. Testes locais do commit `5cca560` (G14-r1): Windows 2687 passam, 43 pulados, 192 xfailed, 0 falhas; Linux 2711 passam, 21 pulados, 191 xfailed, 0 falhas. Nenhum `xfail` do gate G em `tests/security` |
| Comando `prometeu index` (`--watch`, `--rebuild`) e fechamento E2E (tarefas G13 e G14) | Concluído nesta branch; aguarda merge do PR #18 | G13 `2b7ecc1` e G14 `5319b07` (e2e `tests/integration/test_grafo_e2e.py`, 2 de 2 passam no Windows e no Linux); correções de segurança `5d260a7`. CI: checks do [PR #18](https://github.com/resende-g/prometeu/pull/18). Pendente: CI nos três sistemas neste PR e smoke test manual das notas de entidade no Obsidian |
| Servidor MCP somente leitura | Concluído (gate H) | `prometeu mcp serve`; 8 ferramentas de leitura e `ingerir` opcional; cliente real do SDK no teste; job `mcp` no CI ([execution-status.md](docs/execution-status.md), seção do gate H) |
| Interface web local | Concluída nesta branch (gate I); aguarda PR | `prometeu graph serve` em `127.0.0.1` com token; front React + sigma.js em `web/frontend`; 10 mil nós a 60 fps; zero `xfail` de segurança; job `web` no CI, ainda não executado no GitHub ([execution-status.md](docs/execution-status.md), seção do gate I) |
| Desktop (`apps/desktop`) | Alpha experimental | Tauri + React; testado em macOS arm64; só o caminho `convert` ([apps/desktop/README.md](apps/desktop/README.md)) |
| CI hospedado | Verde na `main` | Run [49606261439](https://github.com/resende-g/prometeu/actions/runs/49606261439) em `917544d` (merge do PR #16, que já contém o PR #15): 10 de 10 jobs com sucesso (ubuntu, macos e windows × Python 3.11–3.13, mais o job do desktop) |
| Identidade visual | Documentada | [`docs/brand/`](docs/brand/README.md); herói e marca desenhados por código; aprovação visual final pendente |
| Licença | Definida | Apache-2.0; nome, logotipo, marca e herói fora da concessão (§6) |

## 2. Falhas conhecidas

- **Causa do teste intermitente no Windows (2026-12-21, gate J):** o log do run do PR #25 mostrou o teste `test_concurrent_ingestions_of_the_same_document_never_corrupt_the_note` em `windows-latest / 3.12` com `PermissionError` ao abrir a nota no instante em que outra publicação a trocava (exclusão pendente do Windows). A abertura passou a recuar e tentar de novo, como a troca já fazia, e a virar `VAULT_NOTE_LOCKED` se o arquivo continuar preso (teste `test_windows_read_during_a_concurrent_replace_retries_then_locks`). A falha antiga descrita abaixo provavelmente é a mesma; só o CI hospedado confirma.
- **Teste intermitente no Windows:** o CI do merge do PR #11 (`e736dbb`, run [49201890299](https://github.com/resende-g/prometeu/actions/runs/49201890299)) falhou em `windows-latest / 3.12`; a mesma falha já tinha aparecido em `ee998d2` e não se reproduziu localmente ([execution-status.md](docs/execution-status.md), gate F). Depois dele, o run do merge do PR #12 (`731f8e8`) terminou com um job cancelado (`macos-latest / 3.11`), sem falha de teste, e os runs de `b99d3ce` e `7cab23e` passaram inteiros. No run do merge do PR #15 (`d7342ca`, [49606177445](https://github.com/resende-g/prometeu/actions/runs/49606177445)), conferido em 2026-12-15, os oito jobs de Python concluídos passaram, o job do desktop terminou cancelado e `macos-latest / 3.13` ainda não tinha terminado; o run seguinte (`917544d`) cobre o mesmo código e passou inteiro.
- **Dependências sem correção** no desktop (`glib 0.18.5` e crates sem manutenção), registradas no execution-status.
- **Windows:** prazo cooperativo, `export` não interrompível e corrida de substituição de diretório declarada ([SECURITY.md](SECURITY.md)).

## 3. O que este documento não afirma

- Que o MCP e a interface web funcionem em outros ambientes: os testes locais passaram no Windows; o CI hospedado do gate I ainda não rodou.
- Que o grafo extraia corretamente o conteúdo das obras citadas: ele liga obras, doutrina, normas e julgados **citados** nos documentos, não o conteúdo deles.
- Que os testes provem ausência de vulnerabilidades ([SECURITY.md](SECURITY.md)).
