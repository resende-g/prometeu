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
- [x] Notas abertas no Obsidian, verificação manual do mantenedor (informada em 2026-12-22).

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
| Windows 11 / Python 3.13.17 (`.venv-win`), `pytest -q` | 2687 passam, 0 falhas, 43 pulados, 1 desmarcado, 192 xfailed, 0 xpassed | Passou |
| Linux (WSL Ubuntu, cópia fora de `/mnt/c`) / Python 3.14.4, `pytest -q` | 2711 passam, 0 falhas, 21 pulados, 191 xfailed, 0 xpassed | Passou |
| e2e `tests/integration/test_grafo_e2e.py`, Windows e Linux | 2 de 2 passam (Windows ~4 s; Linux ~2,5 s) | Passou |
| ruff 0.16.6 (`check` e `format --check`) e mypy 2.3.1 `--strict`, Windows | 206 arquivos formatados, 0 achados; 72 arquivos de `src`, 0 erros | Passou |
| ruff e mypy, Linux | 0 achados; 72 arquivos de `src`, 0 erros | Passou |
| Diferença para a base do e2e (Windows 2667 / Linux 2689) | +2 testes do e2e e +7 dos `xfail` do gate G liberados (G14-r1); xfailed 199 → 192 (Windows) e 198 → 191 (Linux) | Esperado |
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
- [x] `docs/design/arquitetura.md` consolidado: seção "Consolidação do gate G (2026-12-15)"
  no fim do documento (G14-r1).
- [x] Nenhum `xfail` do gate G em `tests/security` (`grep 'reason="gate G'` sai vazio): 0
  restantes (G14-r1, ver abaixo).
- [x] Notas de entidade abertas no Obsidian, verificação manual do mantenedor (informada em 2026-12-22).

## `xfail` de segurança que continuam

Gate G: **0**. A G14-r1 liberou os 7 casos que restavam:

- 6 de `test_seg_sql_injecao.py` (`buscar`, ids malformados e filtros livres, 2 payloads cada):
  a falha era do próprio teste, cujo traço do SQLite captura também a conexão `:memory:` com
  que o store calcula a assinatura esperada do esquema (DDL em memória, uma vez por processo)
  e as sub-consultas internas do FTS5 (relatadas como `-- <SQL>`). O traço agora observa só
  as conexões do leitor ao arquivo do índice e lê o SQL após o prefixo `--`; todas as
  asserções ficaram. O código de produção não mudou (nem a forma de abrir a conexão).
- 1 de `test_seg_indice_hostil.py::test_leitor_nao_dispara_gatilho_de_indice_adulterado`: o
  leitor continua recusando índice com objeto de esquema inesperado (política do indexador; o
  índice é derivado e `prometeu index --rebuild` o refaz). O teste afirma `INDEX_CORRUPT`
  (saída 8), os bytes do arquivo iguais e que o efeito do gatilho nunca acontece.

O caso `test_seg_limites_consulta.py::test_mcp_devolve_isError_com_codigo_QUERY_TIMEOUT`
continua `xfail(strict=True)`, agora com o motivo do gate H (H3: erros do MCP viram `isError`).

| Casos | Tarefa | Por que continuam |
| ---: | --- | --- |
| 36 | H (H2: 8, H3: 7, H3/H4: 2, H3/H4/H5: 1, H6: 3, H7: 13, H7/H8: 1, H8: 1) | MCP ainda não existe. |
| 156 | I (I5: 69, I5/I7: 28, I5/I11: 8, I6: 11, I7: 34, I9: 6) | Servidor web e anexos ainda não existem. |

Contagem por gate (`pytest -rx` em `tests/security`, Windows): G 0, H 36, I 156, total 192.

## Pendências

- **CI hospedado** (ubuntu, macos e windows × 3.11–3.13) a confirmar no PR; o plano exige o
  gate G verde nos três sistemas antes do merge na `main`.
- **Smoke manual no Obsidian** das notas de entidade (`## Citado em`, aliases e links entre
  as cinco pastas).
- **Revisão da branch inteira** pelo Kimi no fechamento (plano, seção 0).


---

# Gate H — MCP local (branch `feat/mcp-local`, 2026-12-16)

Estado: **código e testes locais prontos; CI nos três sistemas pendente (é do Gabriel)**.
Nada foi enviado ao remoto.

| Tarefa | Entrega | Commit |
| --- | --- | --- |
| H0 | Extra opcional `[mcp]` (`mcp==2.3.0`) travado por hash em `requirements-mcp.lock` | `e35b187` |
| H2 | Servidor stdio com índice somente leitura (`prometeu mcp serve`) | `4a13551` |
| H3 | `buscar` e `ler_nota`; erros viram `isError` com código | `bc9e953` |
| H4 | `vizinhanca` e `caminho` | `126a83c` |
| H5 | `listar_entidades` e `listar_tags` | `4b43f97` |
| H6 | Teto de 32 KiB, `readOnlyHint`, `Pagina` uniforme | `d6db1f5` |
| H7 | `ingerir` só com `--permitir-ingestao`, nome simples em `_entrada/` | `79f0eb0` |
| H8 | Cliente real do SDK por stdio lista e chama cada ferramenta | `e982408` |
| H9 | README com Claude Code, Claude Desktop, Codex e Hermes | `74989b5` |
| H10 | Teste ponta a ponta, job `mcp` no CI, consolidação, zero `xfail` do gate H | este commit |

## Fechamento (H10)

- [x] `tests/integration/test_mcp_e2e.py::test_ingestao_indice_cliente_mcp`: DOCX sintético →
  `prometeu ingest` → `mcp serve` com cliente real do SDK → `buscar` e `ler_nota` devolvem a nota
  (`pytest.importorskip("mcp")` sem o extra). Visto falhar (ferramenta trocada por uma
  inexistente) e passar.
- [x] Job `mcp` em `.github/workflows/ci.yml` para ubuntu, macos e windows (Python 3.12,
  `requirements-mcp.lock` com hashes). **Não executou.**
- [x] `docs/design/arquitetura.md`: seção "Consolidação do gate H (2026-12-16)".
- [x] Zero `xfail` do gate H em `tests/security`: os 4 de `test_seg_caminhos.py::TestCaminhosMCP`
  (H7) foram liberados com `validar_nome_ingestao` em `mcp/tools/ingestao.py`; `test_seg_mcp_*.py`
  (T6, T7, T21) não tem nenhum do gate H.
- [ ] `ruff`, `mypy` e `pytest` verdes nos três sistemas **no CI** (só no PR).

Em `tests/security/test_seg_mcp_injecao.py` resta 1 `xfail` de **gate I** (I9: painel lateral
sanitiza HTML); ele pertence ao gate I, não ao H.

Contagem por gate (`pytest -rx` em `tests/security`, Windows): H 0, I 156, total 156.

## Pendências

- **CI hospedado**: rodar o job `mcp` e o `check` em ubuntu, macos e windows e conferir verde
  antes do merge na `main`.
- **Revisão da branch inteira** pelo Kimi (plano, seção 0).
- Push, PR e merge: do Gabriel.


---

# Gate I — interface web local (branch `feat/interface-grafo`, 2026-12-17, versão 0.3.0)

Estado: **código e testes locais prontos; CI hospedado (inclusive o job `web`) pendente, é do
Gabriel**. Nada foi enviado ao remoto e nenhuma tag foi criada. A release é a **0.3.0**
(gates F+G+H+I, decisão do Gabriel de 2026-12-17): `pyproject.toml`, `prometeu.__version__` e o
baseline do grafo foram de 0.2.1 para 0.3.0.

| Tarefa | Entrega | Commit |
| --- | --- | --- |
| I1/I2 | Kit Figma só como base, `NOTICE`; ícones `lucide-react` | `da4d475`, `3908cec` |
| I3/I4 | Projeto React + Vite + TS; grafo sigma.js + graphology com ForceAtlas2 em worker | `3a08db7`, `50668a5` |
| I5 | Servidor loopback com token, `Host` checado e cabeçalhos de segurança | `d6915ed8` |
| I6/I7 | API de leitura com tetos e prazo; upload com formato por conteúdo | `b953b2e`, `2376337` |
| I8/I9 | Páginas do wireframe; painel Markdown com HTML desligado | `9590c24`, `11e203d` |
| I10 | `web/static` empacotado no wheel, `build:prod` | `9d5298e` |
| I11 | CSRF por `Origin` e testes de segurança do servidor | `d1b8c66` |
| I12 | Vitest, Testing Library, MSW e Playwright (dev) | `57eec47` |
| I13 | 10 mil nós a 60 fps, sem reducers do sigma | `b32aa97` |
| I14 | Job `web` no CI, e2e Python, zero `xfail`, versão 0.3.0 | este commit |

## Evidência medida (2026-12-17, Windows 11 / Python 3.13, `.venv-win`)

| Verificação | Resultado |
| --- | --- |
| `pytest -q` | 2986 passam, 44 pulados, 1 desmarcado, **0 xfailed**, 0 falhas |
| `pytest tests/security -rx` | 427 passam, 11 pulados, 0 xfailed |
| `ruff check`, `ruff format --check` | 0 achados; 244 arquivos formatados |
| `mypy src/prometeu` (strict) | 88 arquivos, 0 erros |
| `web/frontend`: `npm run lint`, `typecheck`, `test`, `build` | limpos; Vitest 169 passam; build ok |
| `test_web_e2e.py` | upload DOCX → ingestão → índice → `/api/buscar` e `/api/no`, e app em `127.0.0.1` sem conexão externa (3 testes + 2 parametrizados de token) |
| `npm run perf:10k` (I13, GTX 1050 Ti, Ryzen 3 3300X) | avgFps 60 com 10 mil nós e 19.998 arestas |

## Fechamento (I14)

- [x] Job `web` em `.github/workflows/ci.yml` (Node 22, `npm ci`, lint, typecheck, test, build em
  `web/frontend`; actions fixadas por SHA, as mesmas do job `desktop`). **Não executou.**
  `tests/unit/test_fechamento_gate_i.py` confere o job e que todo `uses:` tem SHA.
- [x] Zero `xfail` de segurança em `tests/security` (eram 6, todos do gate I, I9). Cinco esperavam
  `sanitizar_para_frontend`, `sanitizar_links` e `obter_nota_para_frontend` em `prometeu.web.api`,
  funções que o design nunca previu (a sanitização é do front). Foram trocados por
  `test_seg_web_frontend_xss.py`, que trava o contrato no repositório (nenhum canal de HTML bruto
  no front, `rel="noopener noreferrer"` só nos links externos, casos do Vitest, corpus XSS); o
  comportamento em si é medido pelo Vitest. O sexto, `test_titulo_hostil_sai_em_json_com_nosniff`,
  foi corrigido e passa. Decisão a confirmar pelo Gabriel: ver o relatório da tarefa.
- [x] App em `127.0.0.1` sem requisição externa: `test_web_e2e.py` (Python, conexões não
  loopback registradas e recusadas; estáticos sem URL externa) e `rede_externa.spec.ts` (Playwright).
- [x] Atribuição `NOTICE` presente (I1).
- [x] `ROADMAP.md`, `STATUS.md`, `README.md` e `CHANGELOG.md` (entrada 0.3.0): gates H e I concluídos.
- [ ] `ruff`, `mypy`, `pytest` e o job `web` verdes nos três sistemas **no CI** (só no PR).
- [ ] Revisão da branch inteira pelo Kimi (plano, seção 0).

Contagem por gate (`pytest -rx` em `tests/security`, Windows): G 0, H 0, I 0, total 0.

## Pendências

- **CI hospedado** (job `web` e `check`/`mcp` nos três sistemas) a conferir no PR.
- Q7 (orçamento de quadros) segue como suposição a confirmar pelo Gabriel; licença do kit Figma
  desconhecida (ele é só base, nenhum ativo copiado).
- Push, PR, merge e a tag `v0.3.0`: do Gabriel.
