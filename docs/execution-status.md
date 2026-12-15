# Prometeu — estado de execução

Data: 2026-09-11. Branch `codex/gate-e-mvp`; código verificado no commit
`2582b4de371de859d7ac41b106d7eb480304ea2d`.

## Estado final

**Gates A–E: 5/5. MVP: 100% do escopo definido.**

| Gate | Estado | Evidência principal |
| --- | --- | --- |
| A | Concluído | Bootstrap, contratos e build fixado |
| B | Concluído | Pipeline textual, validação interna e publicação atômica |
| C | Concluído | Continuidade, H1/H2/H3, capítulos, anchors e TOC |
| D | Concluído | Margens, paginação, deshifenização e NFC semântico |
| E | Concluído | Revisão independente e toda a matriz local/externa |

## Evidência final

| Verificação | Numerador/denominador ou contagem | Exit code | Resultado |
| --- | ---: | ---: | --- |
| macOS/Python 3.11.16 | 109/109 testes | 0 | Passou |
| macOS/Python 3.12.14 | 109/109 testes | 0 | Passou |
| macOS/Python 3.13.15 | 109/109 testes | 0 | Passou |
| Ruff 0.16.6 | 44 arquivos; 0 achados | 0 | Passou |
| mypy 2.3.1 | 21 arquivos; 0 erros | 0 | Passou |
| Build 1.6.0/setuptools 84.0.0 | wheel + sdist | 0 | Passou |
| Wheel limpo/Python 3.13.15 | import + 2/2 helps | 0 | Passou |
| Linux/Python 3.12.13 | 109/109 testes + ferramentas | 0 | Passou |
| EPUBCheck 5.3.0 | 0 erros; 0 warnings | 0 | Passou |
| Kindle Previewer 4.0.0 | 0 erros; 0 problemas de qualidade | 0 | Passou |
| GitHub Actions | 6/6 jobs | 0 | Passou |
| Revisão independente | 7/7 contraprovas finais | — | Zero bloqueantes |

O Linux foi executado em Alpine 3.23.5/aarch64, container somente leitura e sem
rede, com cgroup de 2 GiB, 2 CPUs e 256 processos. O Kindle abriu o KPF e confirmou
capítulos, ordem, TOC H1/H2/H3, Unicode, negrito, itálico e conteúdo limpo. O aviso
W14016 de capa ausente é não bloqueante; capas e imagens estão fora do MVP.

O workflow hospedado
[34642131348](https://github.com/resende-g/prometeu/actions/runs/34642131348)
executou em Ubuntu e macOS com Python 3.11, 3.12 e 3.13, sobre exatamente o SHA
`2582b4de371de859d7ac41b106d7eb480304ea2d`. Os seis jobs concluíram com
`success`.

Comandos, versões, hashes dos artefatos e limites observados estão detalhados em
[gates.md](gates.md).

## Escopo encerrado

O MVP converte PDF textual simples, de uma coluna, em EPUB 3 reflowable. OCR, notas
de rodapé, layouts multicoluna, imagens, IA, GUI e associação de notas permanecem
fora do escopo. A validação do EPUB sintético não generaliza para todo PDF
arbitrário, e o adapter não constitui sandbox.

## Estado Git

O commit de código verificado foi enviado a `origin/codex/gate-e-mvp`; esta
consolidação documental registra as evidências obtidas depois dele.
`docs/handoff-next-slice.md` continua não rastreado e intacto por descrever o
estado anterior a `2582b4d`.


---

# Gate F — ingestão (branch `feat/grafo-mcp`, versão 0.2.1)

Estado: **concluído** no código, nos testes locais e no CI hospedado (ubuntu, macos e
windows × Python 3.11–3.13). Falta só o smoke test manual das notas no Obsidian.

## Evidência medida (2026-12-13, versão 0.2.1)

| Verificação | Contagem | Resultado |
| --- | --- | --- |
| Windows 11 / Python 3.13.17 (`.venv`) | 1386 passam, 0 falhas, 30 pulados, 1 desmarcado | Passou |
| Windows 11 / Python 3.12 e 3.11 (venvs `uv`) | 1386 / 1385 passam, 0 falhas | Passou |
| Linux (WSL Ubuntu 26.04) / Python 3.14.4 | 1402 passam, 0 falhas, 15 pulados | Passou |
| ruff (`check` e `format --check`) e mypy `--strict`, Windows e Linux | 46 arquivos, 0 erros | Passou |
| GitHub Actions, `2610679` (run 49186730265) | 10 de 10 jobs verdes | Passou |
| GitHub Actions, `ee998d2` (run 49193455412) | 9 de 10; `windows-latest/3.12` falhou no pytest | Ver abaixo |
| Smoke test das notas no Obsidian | não executado | Pendente (verificação manual) |

O CI de `0f2daa8` (0.2.0) falhava nos três jobs de Python 3.11: o `zipfile` do 3.11
ignora o extra Unicode Path (0x7075) e a recusa de nome divergente dependia dele
(corrigido em `2610679`). A falha de `windows-latest/3.12` em `ee998d2` não se reproduziu
localmente (3.12 em 4 rodadas, inclusive com três suítes em paralelo) e o log do job
exige login; o run do commit de fechamento é a evidência final.

## Checklist de aceite

- [x] e2e com arquivos gerados (PDF, EPUB, DOCX) e recusas com código:
  `tests/integration/test_ingest_e2e.py`.
- [x] Idempotência por hash, publicação atômica e proteção da edição do usuário
  (`test_ingest.py`, `test_vault_publish.py`, `test_vault_publish_review.py`).
- [x] Supervisão no Windows antes dos leitores (F2/F3 antes de F9).
- [x] Versão 0.2.1, `prometeu ingest` (com `--force`) no README, `SECURITY.md` e guia.
- [x] Nenhum documento real no repositório.
- [x] `ruff`, `mypy` e `pytest` verdes nos três sistemas **no CI**.
- [ ] Notas abertas no Obsidian (headings e âncoras), verificação manual.

## 0.2.1 — o que mudou desde 0.2.0

- `fix(zip)` `2610679`: checagem própria do extra Unicode Path (CI verde no 3.11).
- `fix(vault)` `9010d7e`: achados da revisão independente da F13b (linha neutra após
  chave gerada travava a nota; chave entre aspas duplicava; salvar por rename durante a
  publicação perdia texto).
- `feat(ingestao)` `c6b9c91`: `prometeu ingest --force`, com backup antes.
- `feat(ingestao)` `90e2b22`: `paginas` no frontmatter dos PDFs.
- `build(deps)` `ee998d2`: pillow 13.0.0; cross-spawn, zod, minimatch (npm); cookie,
  url, serde_json, tokio (Cargo).

## Pendências

- ~~**Nota com CRLF ou BOM** ficava recusada para sempre.~~ **Resolvida** (decisão do
  Gabriel, 2026-12-13): a parte gerada é lida em LF e sem BOM (a seção do usuário fica
  byte a byte); ao reescrever, o original vai antes para `.prometeu/backup/`; sem
  atualização, o arquivo fica intocado
  (`tests/unit/test_vault_publish_newlines.py`).
- **Dependências sem correção:** `glib 0.18.5` (GHSA-wrw7-89jp-8q8g só se corrige na 0.20,
  que o Tauri com GTK3 não aceita) e crates sem manutenção (chrono, proc-macro-error,
  unic-*). Os alertas da `main` somem quando esta branch for integrada.
- **Windows:** o prazo é cooperativo e o `export` não é interrompível; a publicação sem
  `dir_fd` tem corrida de substituição do diretório declarada (ver `SECURITY.md`).

---

# Gate G — grafo (branch `feat/grafo-sinapses`, versão 0.2.1)

Estado: **concluído** no código e nos testes locais (Windows e Linux), com o e2e G14
fechando a cadeia G0–G13. Falta o CI hospedado nos três sistemas, que só roda no PR, e o
smoke manual das notas de entidade no Obsidian. A versão continua 0.2.1: a 0.3.0 só sai com
os gates G, H e I.

O que existe: `prometeu index` (incremental, `--rebuild`, `--watch`) sobre um índice SQLite
com FTS5 em `.prometeu/indice.sqlite` (fora do git), as regras de normas, julgados, órgãos,
obras, pessoas, tags, links e URLs, as notas de entidade nas cinco pastas
(`normas`, `julgados`, `orgaos`, `obras`, `pessoas`) e as consultas somente leitura em
`src/prometeu/graph/consultas.py` (`ConsultasGrafo`).

## Evidência medida (2026-12-15, versão 0.2.1)

| Verificação | Contagem | Resultado |
| --- | --- | --- |
| Windows 11 / Python 3.13.17 (`.venv-win`), `pytest -q` | 2669 passam, 0 falhas, 41 pulados, 1 desmarcado, 199 xfailed, 0 xpassed | Passou |
| Linux (WSL Ubuntu, cópia fora de `/mnt/c`) / Python 3.14.4, `pytest -q` | 2691 passam, 0 falhas, 21 pulados, 198 xfailed, 0 xpassed | Passou |
| e2e `tests/integration/test_grafo_e2e.py`, Windows e Linux | 2 de 2 passam (Windows ~4 s; Linux ~2,5 s) | Passou |
| ruff 0.16.6 (`check` e `format --check`) e mypy 2.3.1 `--strict`, Windows | 206 arquivos formatados, 0 achados; 72 arquivos de `src`, 0 erros | Passou |
| ruff e mypy, Linux | 0 achados; 72 arquivos de `src`, 0 erros | Passou |
| Diferença para a base (Windows 2667 / Linux 2689) | +2 testes em cada sistema, os do e2e; xfailed e pulados iguais | Esperado |
| GitHub Actions (ubuntu, macos, windows × Python 3.11–3.13) | não executado nesta branch | Pendente (confirmar no PR) |
| Smoke test das notas de entidade no Obsidian | não executado | Pendente (verificação manual) |

O desmarcado (1) é o teste cujo identificador passa de 30.000 caracteres e que o
`conftest.py` tira da coleta no Windows; ele já era desmarcado antes do G14.

## O que o e2e (G14) prova

`tests/integration/test_grafo_e2e.py` gera um PDF, um EPUB e um DOCX com os geradores de
`tests/support/` (lei com artigo, REsp, súmula com tribunal, órgão, obra com ISBN válido,
autor, URL), escreve duas notas do usuário (wikilink e tag no frontmatter) e roda a CLI
de verdade, em subprocessos (`python -m prometeu ingest` e depois `index`), com a rede
bloqueada por um `sitecustomize` também nos processos filhos:

- **`test_ingestao_indice_consultas`**: códigos de saída 0 e `stderr` vazio; o índice nasce em
  `.prometeu/indice.sqlite`; as notas de entidade criadas pelo `index` ficam só nas cinco pastas
  (uma por entidade citada; tag e URL não têm nota); `buscar`, `ler_nota`, `vizinhanca`,
  `caminho` (entre documentos, passando pela norma, e entre as duas notas do usuário pelo
  wikilink), `relacionados`, `listar_entidades`, `listar_tags` e `estatisticas` encontram o
  que foi citado; toda aresta fora da estrutura tem arquivo, trecho, posição e regra, e o
  trecho citado confere com o texto da nota (`art. 7º da Lei 13.709/2018`,
  `REsp 1.234.567/SP`, `Súmula 123 do STJ`, `ISBN 978-85-472-0123-4`); nenhuma palavra-canário
  dos documentos aparece em `stdout`/`stderr`; o log de tentativas de rede fica vazio.
- **`test_reindexar_sem_mudanca_edicao_pontual_e_rebuild_equivalente`**: reindexar sem mudança
  não reescreve nada (mtime de toda nota igual, 0 novos, 0 alterados, dump canônico igual);
  editar uma nota do usuário altera só ela (1 alterado, o sha256 muda só nela, nenhuma nota
  de entidade é tocada); `--rebuild` dá o mesmo dump canônico (`tests/support/grafo_dump.py`)
  e não toca nas notas.

O e2e não revelou bug em `src/`: a cadeia G0–G13 já estava completa. Por isso o teste novo não
falhou por falta de código; a primeira execução falhou só por erro do próprio teste (uma busca
devolvia primeiro o nó de entidade da súmula, e não o trecho), corrigido no mesmo arquivo.

## Checklist de aceite

- [x] e2e ingestão → índice → consultas com arquivos gerados, pela CLI, sem rede
  (`tests/integration/test_grafo_e2e.py`).
- [x] Índice incremental igual ao do zero (`--rebuild`), sem reescrever nota sem mudança e com
  proteção da edição do usuário nas notas de entidade (G10, G11 e este e2e).
- [x] WAL e trava do índice passam no Windows e no Linux localmente
  (`test_seg_corrida_indice.py`, `test_cli_index.py` e o e2e).
- [x] Baseline de precisão e cobertura das regras versionado
  (`tests/fixtures/grafo/baseline.json`, commit `6d55be9`).
- [x] Nenhum documento real no repositório; documentos do e2e gerados em `tmp_path`.
- [x] Seção do gate G em `docs/execution-status.md` (esta).
- [ ] `ruff`, `mypy` e `pytest` verdes nos três sistemas **no CI** (só no PR).
- [ ] `docs/design/arquitetura.md` consolidado com as decisões aprovadas (fora desta tarefa).
- [ ] Nenhum `xfail` do gate G em `tests/security`: restam 8 casos (ver abaixo).
- [ ] Notas de entidade abertas no Obsidian (verificação manual).

## `xfail` de segurança que continuam

O e2e e a cadeia G0–G13 não liberaram nenhum `xfail` a mais: os 199 do Windows (198 no Linux)
são os mesmos da base. Conferência com `pytest --runxfail`: nenhum dos 8 casos do gate G
passa hoje.

| Casos | Tarefa | Por que continuam |
| ---: | --- | --- |
| 6 | G9/G12 (`test_seg_sql_injecao.py`: `buscar`, ids malformados e filtros livres, 2 payloads cada) | O comportamento de consulta está certo (payload é dado, ids ruins dão `QUERY_INVALID`), mas a asserção `_so_leitura(comandos) == []` conta o DDL do esquema-modelo em `:memory:` que `abrir_leitura` monta (`store.py`) e as instruções internas do FTS5 que o `set_trace_callback` registra. Precisa de decisão: filtrar o traço pela conexão do arquivo ou mudar a abertura. |
| 1 | G9 (`test_seg_indice_hostil.py::test_leitor_nao_dispara_gatilho_de_indice_adulterado`) | O leitor recusa o índice com gatilho estranho (`INDEX_CORRUPT`) em vez de abri-lo; o teste espera abrir sem disparar. Decisão já registrada no README de `tests/security`. |
| 1 | G12 (`test_seg_limites_consulta.py::test_mcp_devolve_isError_com_codigo_QUERY_TIMEOUT`) | Exige `prometeu.mcp` (gate H, H3): o `QUERY_TIMEOUT` já sai de `ConsultasSQLite`, falta a ferramenta MCP. |
| 35 | H (H2: 8, H3: 6, H3/H4: 2, H3/H4/H5: 1, H6: 3, H7: 13, H7/H8: 1, H8: 1) | MCP ainda não existe. |
| 156 | I (I5: 69, I5/I7: 28, I5/I11: 8, I6: 11, I7: 34, I9: 6) | Servidor web e anexos ainda não existem. |

Contagem por gate (`pytest -rx` em `tests/security`, Windows): G 8, H 35, I 156, total 199.

## Pendências

- **CI hospedado** (ubuntu, macos e windows × 3.11–3.13) a confirmar no PR; o plano exige o
  gate G verde nos três sistemas antes do merge na `main`.
- **Smoke manual no Obsidian** das notas de entidade (`## Citado em`, aliases e links entre
  as cinco pastas).
- **Os 8 `xfail` do gate G** acima: decisão do Gabriel/orquestrador sobre a instrumentação do
  traço do SQLite (6 casos) e sobre o leitor com gatilho (1); o de MCP é do gate H.
- **`docs/design/arquitetura.md`** consolidado com as decisões aprovadas (item do plano G14).
- **Revisão da branch inteira** pelo Kimi no fechamento (plano, seção 0).
