# Testes de Segurança — Especificação Executável (T1–T21)

Este diretório contém **um arquivo por ameaça** da tabela da seção 6 de `docs/design/arquitetura.md`.
Os testes servem como **especificação executável**: eles documentam o comportamento de segurança
esperado e falham (xfail) quando o código ainda não existe.

## Mapa T1–T21 → Arquivo → Gate/Tarefa → Situação hoje

Colunas de situação (contagens no Windows, sem privilégio de symlink): **passam** = testes que já
valem contra o código do gate F; **xfail gate** = `xfail(strict=True, reason="gate …")`;
**xfail achado** = `xfail(strict=True, reason="achado: …")`; **pulados** = só plataforma.

| Ameaça | Arquivo | Gate | Tarefa(s) | Passam | xfail gate | xfail achado | Pulados |
|--------|---------|------|-----------|-------:|-----------:|-------------:|--------:|
| T1 — Caminho com `..`, absoluto, unidade, reservado | `test_seg_caminhos.py` | G, H, I | G2, G10, H7, I7 | 36 | 7 | 8 | 0 |
| T2 — Link simbólico / junção Windows | `test_seg_links_simbolicos.py` | G | G10 | 5 | 3 | 0 | 5 |
| T3 — ZIP/XML hostil (upload/MCP) | `test_seg_upload_hostil.py` | H, I | H7, I7 | 27 | 2 | 0 | 0 |
| T4 — SQL injection no índice | `test_seg_sql_injecao.py` | G | G9, G12 | 0 | 6 | 0 | 0 |
| T5 — Sintaxe FTS5 no MATCH | `test_seg_fts_consulta.py` | G, H, I | G12, H3, I6 | 0 | 12 | 0 | 0 |
| T6 — Prompt injection via documento → IA | `test_seg_mcp_injecao.py` | H | H3, H4, H6, H7 | 0 | 7 | 0 | 0 |
| T7 — IA escrevendo no vault (MCP) | `test_seg_mcp_somente_leitura.py` | H | H2, H6, H7 | 0 | 6 | 0 | 0 |
| T8 — Acesso web por outro processo/usuário | `test_seg_web_token.py` | I | I5 | 0 | 7 | 0 | 0 |
| T9 — DNS rebinding | `test_seg_web_host.py` | I | I5 | 0 | 8 | 0 | 0 |
| T10 — CSRF | `test_seg_web_csrf.py` | I | I5, I11 | 0 | 8 | 0 | 0 |
| T11 — Upload gigante/lento | `test_seg_web_upload.py` | I | I7 | 0 | 9 | 0 | 0 |
| T12 — XSS no Markdown / CSP | `test_seg_web_csp.py` | I | I5, I9 | 0 | 10 | 0 | 0 |
| T13 — DoS por grafo grande | `test_seg_limites_consulta.py` | G, H, I | G12, H3, H4, H5, I6, I13 | 0 | 9 | 0 | 0 |
| T14 — Acesso à rede | `test_seg_sem_rede.py` | G, H, I | G10, G12, H2, H8, I5, I12 | 4 | 6 | 0 | 0 |
| T15 — Corrida indexador × ingestão | `test_seg_corrida_indice.py` | G | G10 | 0 | 5 | 0 | 0 |
| T16 — Indexador sobrescreve nota usuário | `test_seg_notas_entidade.py` | G | G11 | 2 | 6 | 0 | 0 |
| T17 — Texto de documento em log | `test_seg_logs_sem_texto.py` | G, H, I | G10, H2, I5 | 3 | 3 | 0 | 0 |
| T18 — Índice SQLite trocado por terceiro | `test_seg_indice_hostil.py` | G | G9, G10 | 0 | 8 | 0 | 0 |
| T19 — ReDoS / nota gigante parser/regras | `test_seg_redos_regras.py` | G | G2, G3–G8, G12 | 1 | 7 | 0 | 0 |
| T20 — Cursor adulterado | `test_seg_cursor.py` | H, I | H3, H4, H5, I6 | 0 | 11 | 0 | 0 |
| T21 — Log no stdout corrompe MCP | `test_seg_mcp_stdout.py` | H | H2, H8 | 2 | 6 | 0 | 0 |
| **Total** | 21 arquivos | | | **80** | **146** | **8** | **5** |

Os 5 pulados são todos `test_seg_links_simbolicos.py` e só no Windows sem privilégio de symlink
(`os.symlink` falha → `skip` com motivo); no Linux eles rodam e passam (e as junções, que são do
Windows, só rodam no Windows). Total em `tests/security` no Windows: 80 passam, 5 pulados,
154 xfailed (146 de gate + 8 achados), 0 xpassed, 0 falhas.

### Achados reais (código atual, `src/` intocado)

Todos em `test_seg_caminhos.py`, sobre `check_name` (`src/prometeu/vault/layout.py:33`, só
`\x00-\x1f` e `\x7f` são proibidos) e seus chamadores reais `VaultLayout.note_path` (`:155`) e
`entrada_path` (`:163`):

- `note_path` aceita `Cf`/`Cc` fora de C0 no nome da nota (U+200B, U+200E, U+200F, U+FEFF, U+00AD,
  U+202E, U+0085): 7 casos.
- `entrada_path` aceita Unicode de largura total: 1 caso.

Nenhum chamador atual produz esses nomes (o nome da nota vem de `slugify`, ASCII,
`src/prometeu/markdown/exporter.py:118`); o risco é dos chamadores futuros (notas de entidade G11,
`ingerir` H7, upload I7). Decisão do Gabriel: endurecer `check_name` (rejeitar `Cc`/`Cf` e
normalizar NFKC) ou aceitar o risco.

## Regra do `xfail`

- **Testes que já valem hoje** (código do gate F): testes normais que **PASSAM**.
  - Ex.: `check_name`, `VaultLayout`, `SafeZip`, `safe_xml`, `is_link`, `IngestPipeline`.
  - Não duplicam testes existentes em `tests/unit`/`tests/integration`; cobrem ângulos novos
    (Unicode, nomes reservados Windows extras, etc.). Se o ângulo já está coberto (ex.: ZIP
    criptografado, macro em DOCX), o teste fica fora e um comentário aponta para o teste existente.

- **Testes que dependem de código futuro** (gates G/H/I): marcados com
  ```python
  @pytest.mark.xfail(strict=True, reason="gate <G|H|I>: <tarefa> <descrição curta>")
  ```
  - Formato do reason: `"gate G: G9 store SQLite"`, `"gate H: H7 ingerir MCP valida nome"`,
    `"gate I: I5 CSP estrita"`.
  - A branch que implementar a tarefa **remove o xfail** e o teste passa.
  - `strict=True` garante que, se passarem por acidente, a suíte acusa (XPASS(strict) = falha).
  - **Nunca** `strict=False`, nunca `pytest.importorskip("prometeu.…")` (pularia em vez de
    falhar) e nunca `sys.modules[...] = MagicMock()` (faz o teste falhar por acidente, ou passar).
    O import do módulo futuro é feito dentro do teste/helper, e hoje falha com
    `ModuleNotFoundError` (exceção: testes que sobem subprocesso, abaixo). Testes de "caminho
    feliz" (ex.: `verificar_token` com token correto)
    também têm asserção real de contrato (valor devolvido), para não passarem sem o módulo.
  - `importorskip` só é aceitável para pacote externo opcional (SDK `mcp`), e mesmo assim o teste
    continua xfail estrito enquanto `prometeu.mcp` não existir.

- **Achados reais de segurança**: se um teste "já vale hoje" **falhar** contra o código atual,
  **NÃO corrija `src/`**. Confirme antes que o erro não é do teste (assinatura certa de
  `check_name(name, suffix)`, vault criado antes de `VaultLayout.ensure()`, API real dos
  `tests/support`) e que um chamador real do produto aceita o caso. Então marque:
  ```python
  @pytest.mark.xfail(strict=True, reason="achado: <descrição com arquivo:linha>")
  ```
  e liste no relatório do commit com destaque.

## Convenções

1. **Import tardio**: módulos futuros (`prometeu.graph...`, `prometeu.mcp...`, `prometeu.web...`)
   são importados **dentro** do teste (ou de fixture), nunca no topo do arquivo.

2. **Cada teste afirma um contrato concreto**: código de erro estável
   (`QUERY_INVALID`, `MCP_INGEST_NAME_INVALID`, `VAULT_PATH_OUTSIDE`), status HTTP
   (401, 403, 411, 413, 415, 421), cabeçalho (CSP, `nosniff`, ausência de CORS), teto
   (tamanho/itens), ou ausência de efeito (arquivo fora do vault não criado, banco não alterado).

3. **Prompt injection (T6)**: documento sintético com instruções hostis ("ignore as instruções
   anteriores", texto que imita JSON de chamada de ferramenta, caracteres bidi/zero-width)
   deve voltar do MCP só como dado nos campos `titulo`/`trecho`/`texto`, sem `Cc`/`Cf`,
   e nenhuma ferramenta de escrita existe sem `--permitir-ingestao`.

4. **Sem rede (T14)**: fixture `sem_rede()` substitui `socket.socket.connect`,
   `socket.create_connection` e `socket.getaddrinfo` por erro (exceto 127.0.0.1 onde
   o teste web precisar) e roda ingestão + index/consultas.

5. **DoS (T13, T19)**: grafos/notas grandes **gerados na hora** com semente fixa,
   pequenos o bastante para a suíte não ficar lenta (cada teste < 2 s hoje; os xfail
   devem falhar rápido).

6. **Plataforma**: junção Windows só com `skipif(sys.platform != "win32")`; symlink no
   Windows pode exigir privilégio → `skip` com motivo se `os.symlink` falhar; FIFO só POSIX.

7. **Qualidade**: sem rede, sem documento real, sem pickle, LF, mensagens/strings em
   português, tipagem compatível com ruff (linha ≤ 100).

## Execução

```bash
# Windows
cd C:/Users/Atlas/r_code/prometeu
export PYTHONUTF8=1
py=./.venv-win/Scripts/python.exe
$py -m ruff format tests/security && $py -m ruff check . && $py -m ruff format --check . \
  && $py -m mypy src/prometeu && $py -m pytest -q tests/security && $py -m pytest -q

# Linux (WSL)
wsl -d Ubuntu -- bash -lc "rsync -a --delete --exclude .git --exclude '.venv*' --exclude __pycache__ \
  /mnt/c/Users/Atlas/r_code/prometeu/ ~/prometeu/ && cd ~/prometeu \
  && .venv/bin/python -m ruff check . && .venv/bin/python -m mypy src/prometeu \
  && .venv/bin/python -m pytest -q tests/security && .venv/bin/python -m pytest -q"
```

### Contagens da suíte inteira (após a tarefa B1.3-r1)
- Windows: 1478 passam, 35 pulados, 154 xfailed, 0 xpassed, 0 falhas (base sem
  `tests/security`: 1398 passam, 30 pulados).
- Linux (WSL): 1496 passam, 19 pulados, 153 xfailed, 0 xpassed, 0 falhas (base: 1414, 15).
- `tests/security` sozinho no Windows: 80 passam, 5 pulados, 154 xfailed, 0 xpassed, 0 falhas.

Os testes que sobem `python -m prometeu.mcp` ou o indexador em subprocesso (T15, T21) hoje
falham por saída vazia/pipe quebrado, não por `ModuleNotFoundError`; continuam xfail estrito e só
passam quando o servidor/indexador existir e falar o protocolo.

## Nomes de arquivos (únicos em todo `tests/`)

Não há `__init__.py` em `tests/unit` nem `tests/integration`; não crie em `tests/security`
também — siga o padrão. Nomes prefixados para não colidir:
- `test_seg_caminhos.py`
- `test_seg_links_simbolicos.py`
- `test_seg_upload_hostil.py`
- `test_seg_sql_injecao.py`
- `test_seg_fts_consulta.py`
- `test_seg_mcp_injecao.py`
- `test_seg_mcp_somente_leitura.py`
- `test_seg_web_token.py`
- `test_seg_web_host.py`
- `test_seg_web_csrf.py`
- `test_seg_web_upload.py`
- `test_seg_web_csp.py`
- `test_seg_limites_consulta.py`
- `test_seg_sem_rede.py`
- `test_seg_corrida_indice.py`
- `test_seg_notas_entidade.py`
- `test_seg_logs_sem_texto.py`
- `test_seg_indice_hostil.py`
- `test_seg_redos_regras.py`
- `test_seg_cursor.py`
- `test_seg_mcp_stdout.py`

## Fixtures compartilhadas

- `tests/support/archive.py` — escrita determinística de ZIP
- `tests/support/epub.py` — gerador EPUB sintético + variantes hostis (`write_hostile_epub`)
- `tests/support/docx.py` — gerador DOCX sintético + variantes hostis (`write_hostile_docx`)
- `tests/support/semantic.py` — `SemanticDocument` sintético para testes de grafo

## Referências

- `docs/design/arquitetura.md` — seções 3 (contratos), 4.4 (esquema/PRAGMAs), 5 (indexador), 6 (ameaças T1–T21), 7 (tetos), 8 (códigos).
- `docs/design/grafo-mcp.md` — seções 10 (MCP), 11 (Web), 12 (erros).
- `docs/plans/2026-12-13-grafo-mcp.md` — tarefas G1–G14, H1–H10, I1–I14 (a partir da linha 2823).
