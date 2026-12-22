# Testes de Segurança — Especificação Executável (T1–T23)

Este diretório contém **um arquivo por ameaça** da tabela da seção 6 de `docs/design/arquitetura.md`.
Os testes servem como **especificação executável**: eles documentam o comportamento de segurança
esperado e falham (xfail) quando o código ainda não existe.

`seg_apoio.py` **não é teste**: reúne os helpers compartilhados (vault sintético com o canário,
índice semeado pelas colunas da seção 4.4, `ServidorWeb` em porta livre + requisição HTTP real,
conversa JSON-RPC com o servidor MCP em subprocesso, encerramento de processos). Os módulos
futuros são importados **dentro** das funções dele.

## Mapa T1–T23 → Arquivo → Gate/Tarefa → Situação hoje

Colunas de situação (contagens no Windows, sem privilégio de symlink): **passam** = testes que já
valem contra o código do gate F; **xfail gate** = `xfail(strict=True, reason="gate …")`;
**xfail achado** = `xfail(strict=True, reason="achado: …")`; **pulados** = só plataforma (ou falta
do SDK `mcp`).

| Ameaça | Arquivo | Gate | Tarefa(s) | Passam | xfail gate | xfail achado | Pulados |
|--------|---------|------|-----------|-------:|-----------:|-------------:|--------:|
| T1 — Caminho com `..`, absoluto, unidade, reservado | `test_seg_caminhos.py` | G, H, I | G2, G10, H7, I7 | 50 | 7 | 0 | 0 |
| T2 — Link simbólico / junção Windows | `test_seg_links_simbolicos.py` | G | G10 | 6 | 0 | 0 | 7 |
| T3 — ZIP/XML hostil (upload/MCP) | `test_seg_upload_hostil.py` | H, I | H7, I7 | 31 | 4 | 0 | 0 |
| T4 — SQL injection no índice | `test_seg_sql_injecao.py` | G, H, I | G9, G12, H3, I6 | 25 | 12 | 0 | 0 |
| T5 — Sintaxe FTS5 no MATCH | `test_seg_fts_consulta.py` | G, H, I | G12, H3, I6 | 28 | 2 | 0 | 0 |
| T6 — Prompt injection via documento → IA | `test_seg_mcp_injecao.py` | H, I | H3, H4, H6, H7, I9 | 0 | 7 | 0 | 0 |
| T7 — IA escrevendo no vault (MCP) | `test_seg_mcp_somente_leitura.py` | H | H2, H6, H7 | 0 | 8 | 0 | 0 |
| T8 — Acesso web por outro processo/usuário | `test_seg_web_token.py` | I | I5 | 0 | 17 | 0 | 0 |
| T9 — DNS rebinding | `test_seg_web_host.py` | I | I5 | 0 | 24 | 0 | 0 |
| T10 — CSRF | `test_seg_web_csrf.py` | I | I5, I7, I11 | 0 | 16 | 0 | 0 |
| T11 — Upload gigante/lento | `test_seg_web_upload.py` | I | I7 | 0 | 24 | 0 | 0 |
| T12 — XSS no Markdown / CSP | `test_seg_web_csp.py` | I | I5, I9 | 0 | 10 | 0 | 0 |
| T13 — DoS por grafo grande | `test_seg_limites_consulta.py` | G, H, I | G12, H6, I6 | 9 | 6 | 0 | 0 |
| T14 — Acesso à rede | `test_seg_sem_rede.py` | G, H, I | G10, G12, H2, I5 | 12 | 2 | 0 | 0 |
| T15 — Corrida indexador × ingestão | `test_seg_corrida_indice.py` | G | G10 | 5 | 0 | 0 | 0 |
| T16 — Indexador sobrescreve nota usuário | `test_seg_notas_entidade.py` | G | G11 | 9 | 0 | 0 | 0 |
| T17 — Texto de documento em log | `test_seg_logs_sem_texto.py` | G, H, I | G10, G12, H2, I5 | 5 | 2 | 0 | 0 |
| T18 — Índice SQLite trocado por terceiro | `test_seg_indice_hostil.py` | G | G9, G10 | 15 | 1 | 0 | 0 |
| T19 — ReDoS / nota gigante parser/regras | `test_seg_redos_regras.py` | G | G2, G3–G8, G12 | 9 | 0 | 0 | 0 |
| T20 — Cursor adulterado | `test_seg_cursor.py` | G, H, I | G12, H3, I6 | 17 | 2 | 0 | 0 |
| T21 — Log no stdout corrompe MCP | `test_seg_mcp_stdout.py` | H | H2, H3, H7, H8 | 3 | 7 | 0 | 1 |
| T22 — Travessia/link em `/assets` e `/api/anexo` | `test_seg_web_estaticos.py` | I | I5, I7 | 1 | 34 | 0 | 0 |
| T23 — Esgotar o servidor web local | `test_seg_web_conexoes.py` | I | I5 | 0 | 14 | 0 | 0 |
| **Total** | 23 arquivos | | | **225** | **199** | **0** | **8** |

Os 8 pulados: 7 de `test_seg_links_simbolicos.py` (só no Windows sem privilégio de symlink:
`os.symlink` falha → `skip` com motivo; no Linux eles rodam e passam, e as junções, que são do
Windows, só rodam no Windows) e 1 de `test_seg_mcp_stdout.py` (`pytest.importorskip("mcp")`: o SDK
externo não está instalado; sem ele o teste do `ClientSession` real é pulado). Total em
`tests/security` no Windows (G11 e G12 concluídas): 225 passam, 8 pulados, 199 xfailed (todos de gate:
H e I, mais 1 de G9), 0 xpassed, 0 falhas.

A G11 liberou os 6 `xfail` de T16 (`test_seg_notas_entidade.py`). Um deles foi **corrigido**, não só
liberado: `test_nota_entidade_editada_nao_reescrita_avisa` editava a seção `## Notas` (que é do
usuário e, pela arquitetura, passo 8, não conta como edição da parte gerada) e gravava com
`write_text` (CRLF no Windows). Agora ele edita a parte gerada (`## Citado em`) e grava bytes LF,
com a mesma asserção (`INDEX_ENTITY_NOTE_EDITED`) mais a conferência de que a nota não mudou.

A G12 liberou 62 `xfail`, e a correção de um teste liberou mais 1 (63 no total): os 17 de T20
(`test_seg_cursor.py`; restam 2, do MCP, da H3), os 28 de T5 (`test_seg_fts_consulta.py`), os
9 de T13 (`test_seg_limites_consulta.py`: tetos, BFS de 50.000 nós e prazo; restam os do MCP e do
web), T17 (consultas sem texto em log), T19 (compilador FTS5 sem ReDoS), T14 (consultas sem rede e
URLs do índice), T4 (varredura AST de `store` e `consultas`, `QUERY_NOT_FOUND`) e T18 (leitores
`mode=ro` + `query_only`, `INDEX_MISSING`, `INDEX_OUTDATED`: abertura da G9 que a H2 também
exigia). Os que continuam xfail por G9/G12 dependem de `prometeu.mcp` ou `prometeu.web`. O
`test_leitor_nao_dispara_gatilho_de_indice_adulterado` (G9) passa a afirmar a decisão: o leitor
recusa o índice com gatilho estranho (`INDEX_CORRUPT`), sem tocar no arquivo.

### T14 no navegador: Playwright (gate I, I12)

O teste "o front não faz nenhuma requisição fora de 127.0.0.1" **não é do pytest**: é o Playwright
de `web/frontend/e2e/rede_externa.spec.ts` (tarefa I12), que falha em qualquer requisição externa.
Um teste Python que só conferisse `servidor.host` fingiria cobrir isso e foi removido. Aqui, T14 cobre
o lado Python: ingestão, indexador, consultas, MCP e servidor web **sem tentativa de conexão**.

### Rede bloqueada no processo e no filho (`sitecustomize`)

- `sem_rede(permitir_loopback=False)` (em `test_seg_sem_rede.py`): troca `socket.socket.connect`/
  `connect_ex`, `socket.create_connection` e `socket.getaddrinfo` no **processo do teste** e
  **registra** cada tentativa (o código testado pode engolir o `OSError`; a lista não mente). Libera
  só o literal `127.0.0.1` (nunca `localhost` nem `::1`), e só para o teste do servidor web.
- Subprocessos (indexador, MCP): o bloqueio tem de valer **no filho**. `ambiente_sem_rede(pasta)`
  escreve um `sitecustomize.py` num diretório temporário, posto no `PYTHONPATH` do filho; ele troca as
  mesmas funções por erro e **anota as tentativas** num arquivo que o teste confere (`== ""`). O MCP
  precisa de `permitir_loopback=True` porque, no Windows, o laço de eventos do `asyncio` cria o
  `socketpair` por uma conexão em 127.0.0.1. O próprio harness é testado (passa hoje).
- O worker de ingestão (filho supervisionado do gate F) não é coberto por `sem_rede()`; ele não tem
  nenhum módulo de rede, e a ingestão confere `tentativas == []` no processo do teste.

### Achados reais (resolvidos na G0)

Os 8 achados de `test_seg_caminhos.py` (A1) apontavam `check_name`
(`src/prometeu/vault/layout.py`) e seus chamadores reais `VaultLayout.note_path` e `entrada_path`:

- `note_path` aceitava `Cf`/`Cc` fora de C0 no nome da nota (U+200B, U+200E, U+200F, U+FEFF,
  U+00AD, U+202E, U+0085): 7 casos.
- `entrada_path` aceitava Unicode de largura total: 1 caso.

**Resolvido na tarefa G0** (commit `fix(vault): check_name recusa controle, formato e Unicode de
compatibilidade`, na branch `feat/grafo-sinapses`; `git log --grep "check_name recusa"` dá o
hash): `check_name` agora recusa qualquer caractere de categoria `C*` e `Zl`/`Zp`, recusa nomes com
caracteres das formas de largura total/meia largura (U+FF00–U+FFEF) ou U+3000/U+3002 (acento em
NFD, `º`/`ª`, ligaduras e sobrescritos continuam aceitos; tarefa G0-r1) e aplica as regras antigas também à
forma NFKC. O nome nunca é normalizado nem renomeado; mesmo código (`VAULT_PATH_OUTSIDE`) e mesma
mensagem. Os 8 `xfail` de achado foram removidos e os testes passam como normais; a cobertura nova
está em `tests/unit/test_vault_nomes_unicode.py`.

## Regra do `xfail`

- **Testes que já valem hoje** (código do gate F): testes normais que **PASSAM**.
  - Ex.: `check_name`, `VaultLayout`, `SafeZip`, `safe_xml`, `is_link`, `IngestPipeline` (inclusive
    EPUB/DOCX hostis e `.zip` cru → `INPUT_FORMAT_UNKNOWN`).
  - Também passam os testes **dos próprios helpers de teste**: o verificador AST de SQL (T4), a
    fixture `sem_rede` e o `sitecustomize` (T14), o cliente que acusa lixo no stdout e não trava
    com servidor mudo (T21), o detector de `print()` (T21) e o guarda de prazo dos subprocessos
    (T19). Sem eles, um xfail poderia "passar a falhar" por erro do próprio teste.
  - Não duplicam testes existentes em `tests/unit`/`tests/integration`; cobrem ângulos novos
    (Unicode, nomes reservados Windows extras, etc.). Se o ângulo já está coberto (ex.: ZIP
    criptografado, macro em DOCX), o teste fica fora e um comentário aponta para o teste existente.

- **Testes que dependem de código futuro** (gates G/H/I): marcados com
  ```python
  @pytest.mark.xfail(strict=True, reason="gate <G|H|I>: <tarefa> <descrição curta>")
  ```
  - Formato do reason: `"gate G: G9 store SQLite"`, `"gate H: H7 ingerir MCP valida nome"`,
    `"gate I: I5 CSP estrita"`. Um gate por reason; a tarefa é a que **entrega** o comportamento
    (prazo de consulta = G12; teto de resposta MCP = H6; teto web = I6).
  - A branch que implementar a tarefa **remove o xfail** e o teste passa.
  - `strict=True` garante que, se passarem por acidente, a suíte acusa (XPASS(strict) = falha).
  - **Nunca** xfail frouxo (`strict` falso), nunca `importorskip` de módulo do próprio Prometeu
    (pularia em vez de falhar) e nunca `sys.modules[...] = MagicMock()` (faz o teste falhar por
    acidente, ou passar).
    O import do módulo futuro é feito dentro do teste/helper, e hoje falha com
    `ModuleNotFoundError` (exceção: testes que sobem subprocesso, abaixo). Testes de "caminho
    feliz" (ex.: `verificar_token` com token correto) também têm asserção real de contrato (valor
    devolvido), para não passarem sem o módulo.
  - `importorskip` só é aceitável para pacote externo opcional (SDK `mcp`), e mesmo assim o teste
    continua xfail estrito enquanto `prometeu.mcp` não existir (o import de `prometeu.mcp` vem
    dentro do teste, depois do `importorskip("mcp")`).
  - Para conferir que um xfail falha **pelo motivo certo** (e não por erro de digitação do teste),
    rode `pytest tests/security --runxfail --tb=line`: as falhas devem ser `ModuleNotFoundError`
    de `prometeu.graph|mcp|web`, "servidor fechou o stdout (EOF)" (subprocesso MCP sem o comando) ou
    (os 8 achados da G0 já foram resolvidos e não aparecem mais).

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
   são importados **dentro** do teste (ou de fixture/helper), nunca no topo do arquivo.

2. **Cada teste afirma um contrato concreto**: classe de exceção e `.code` **exatos**
   (`InputError`/`QUERY_CURSOR_INVALID`, `GraphIndexError`/`QUERY_TIMEOUT`), status HTTP (400, 401,
   403, 404, 411, 413, 415, 421, 431, 504), cabeçalho (CSP exata, `nosniff`, ausência de CORS), teto
   (tamanho/itens), string exata (o `MATCH` do FTS5) ou ausência de efeito (contagens de linhas
   iguais antes/depois, arquivo fora do vault não criado, banco não alterado). Proibidos: `assert
   True`, "qualquer erro", `len(a) >= len(b)`, "ou o banco não existe", consulta sem prazo aceita.

3. **Códigos de erro (arquitetura, seção 8)**: cada código tem ao menos um teste, na camada que o
   produz e no mapeamento: HTTP (`QUERY_INVALID`/`QUERY_CURSOR_*` → 400; `QUERY_NOT_FOUND` → 404;
   `QUERY_TIMEOUT` → 504; `WEB_HOST_INVALID` → 421; `WEB_ORIGIN_INVALID` → 403; `WEB_TOKEN_INVALID`
   → 401; `WEB_BUSY` → 429) e MCP (`isError: true` com `codigo`). Onde estão: `INDEX_OUTDATED`,
   `INDEX_MISSING`, `INDEX_FTS5_MISSING`, `INDEX_CORRUPT` e `INDEX_SCHEMA_REBUILT` em
   `test_seg_indice_hostil.py`; `QUERY_NOT_FOUND` em `test_seg_sql_injecao.py`; `QUERY_TIMEOUT`
   em `test_seg_limites_consulta.py`; `QUERY_CURSOR_*` em `test_seg_cursor.py`; `QUERY_INVALID` em
   `test_seg_fts_consulta.py`/`test_seg_sql_injecao.py`; `MCP_INGEST_DISABLED` e `MCP_UNAVAILABLE`
   em `test_seg_mcp_somente_leitura.py`; `MCP_INGEST_NAME_INVALID` em `test_seg_caminhos.py`;
   `WEB_UNAVAILABLE` em `test_seg_web_estaticos.py`; `WEB_*` nos arquivos de T8–T11, T22 e T23;
   `INDEX_NOTE_SKIPPED`, `INDEX_FILE_CHANGED` e `INDEX_LIMIT` em T2, T15 e T19;
   `INDEX_ID_DUPLICATE`, `INDEX_ENTITY_NOTE_EDITED` e `INDEX_ENTITY_ORPHAN` em T16;
   `LINK_TARGET_AMBIGUOUS` em T1.

4. **Prompt injection (T6)**: documento sintético com instruções hostis ("ignore as instruções
   anteriores", texto que imita JSON de chamada de ferramenta, caracteres bidi/zero-width)
   deve voltar do MCP só como dado nos campos `titulo`/`trecho`/`texto`, sem `Cc`/`Cf`,
   e nenhuma ferramenta de escrita existe sem `--permitir-ingestao`.

5. **Sem rede (T14)**: ver acima (`sem_rede()` no processo, `sitecustomize` no filho).

6. **DoS (T13, T19, T23)**: grafos/notas grandes **gerados na hora** com semente fixa. Payload ReDoS
   roda em **subprocesso com `timeout`** e o teste falha se estourar; o tempo também é medido no
   filho. Prazos do servidor web são configuráveis no construtor para os testes não esperarem 10 s.

7. **Subprocessos (T15, T19, T21, T14)**: toda interação tem prazo (`communicate(timeout=…)`, ou
   leitura por linha com prazo em `seg_apoio.ler_linha`; nunca `stdout.read()` de servidor vivo) e o
   filho é encerrado em `finally` (`terminate`, depois `kill`). Scripts de filho nascem de
   `textwrap.dedent` com o caminho em `sys.argv` (nada de caminho interpolado em aspas) e são
   conferidos com `compile()` antes de rodar.

8. **Plataforma**: junção Windows só com `skipif(sys.platform != "win32")`; symlink no
   Windows pode exigir privilégio → `skip` com motivo se `os.symlink` falha; FIFO só POSIX.

9. **Qualidade**: sem rede, sem documento real, sem pickle, LF, mensagens/strings em
   português, tipagem compatível com ruff (linha ≤ 100). Cada teste é pequeno; os xfail falham
   depressa (o import tardio falha primeiro).

## Nomes de código futuro a confirmar (a tarefa dona decide e ajusta o teste)

Os testes fixam **contratos** da arquitetura; os identificadores abaixo são a melhor leitura dela e
não estão em nenhum documento — quem implementa a tarefa confirma ou corrige o nome no teste.

| Tarefa | Nome usado nos testes |
|--------|-----------------------|
| G2 | `prometeu.graph.parser.LeitorMarkdown` (implementação concreta do Protocol `LeitorNota`, que a arquitetura 3.2 não instancia); `LimitesIndice`, `NotaLida`, `Origem`, `Secao`, `Trecho` em `prometeu.graph.modelo`; `ler(caminho, dados, limites)`. Nota acima de `max_nota_bytes`/`max_trechos`: `ExtractionError` `INDEX_LIMIT`; `max_links` acima: primeiros N + `Diagnostic` `INDEX_LIMIT` (tabela 3.2) |
| G3–G8 | `prometeu.graph.regras`: `Extracao`, `RegraEstrutura`, `RegraLinks`, `RegraTags`, `RegraUrls`, `RegraNormas`, `RegraJulgados`, `RegraOrgaos`, `RegraObras`, `RegraPessoas`; atributos `nome` e `versao` |
| G9 | `prometeu.graph.store.criar_esquema(caminho)`, `verificar_fts5_disponivel()` (confirmados na G9); também `abrir_escrita(caminho)` → `IndiceEscrita`, `abrir_leitura(caminho)` → conexão `mode=ro` |
| G10 | `prometeu.graph.indexer.indexar_vault(vault, *, reconstruir=False)` devolve `Diagnostic` (`.code`); `TravaIndice(vault).adquirir()/liberar()`; `python -m prometeu mcp serve --vault V [--permitir-ingestao]` |
| G12 | `prometeu.graph.consultas`: `ConsultasSQLite(db, prazo_s=…)`, `_compilar_fts5`, `codificar_cursor(consulta_sha256=, geracao=, chave=)`, `decodificar_cursor(cursor, consulta_sha256, geracao_atual=)`; `Pagina.limite_aplicado`; `Subgrafo.visitados`; `prometeu.graph.limites`: `PRAZO_CONSULTA_MCP_S`, `PRAZO_CONSULTA_WEB_S`, `TETO_BFS_NOS`, `TETO_RESPOSTA_MCP_BYTES`, `TETO_RESPOSTA_WEB_BYTES`; `prometeu.graph.modelo.TipoNo` |
| H3 | `prometeu.mcp.ferramentas.chamar_ferramenta(consultas, nome, argumentos)` → resultado com `isError` e `conteudo` (JSON compacto); `ingerir` sem `--permitir-ingestao` responde `isError` com `MCP_INGEST_DISABLED` |
| I5 | `prometeu.web.server.ServidorWeb(porta=0, vault=…, prazo_cabecalho=10.0, prazo_corpo=30.0, max_conexoes=8, prazo_consulta_s=…)` com `iniciar()` (fundo), `parar()`, `host`, `porta`, `token`; `gerar_token`, `construir_url_inicial`; estático sem `web/static/` → `WEB_UNAVAILABLE` |
| I6/I7 | `prometeu.web.api`: `verificar_token`, `verificar_host`, `verificar_csrf`, `validar_upload`, `ler_corpo_upload`, `IngestaoManager`, `detectar_formato_upload`; exceção com `status` e `codigo`; prazo estourado na leitura do corpo = **408** (a arquitetura 3.6 não o lista) |

Decisões de contrato que os testes assumem e a revisão pode contestar: `QUERY_CURSOR_STALE` →
HTTP 400; `INDEX_OUTDATED`/`INDEX_MISSING` → `GraphIndexError` (exit 8); a compilação FTS5 divide a
consulta em termos por espaço em branco (`a" OR "b` → `"a""" "OR" """b"`, três termos citados).

## Execução

```bash
# Windows
cd C:/Users/Atlas/r_code/prometeu
export PYTHONUTF8=1
py=./.venv-win/Scripts/python.exe
$py -m ruff format tests/security && $py -m ruff check . && $py -m ruff format --check . \
  && $py -m mypy src/prometeu && $py -m pytest -q tests/security -rsxX && $py -m pytest -q

# Linux (WSL)
wsl -d Ubuntu -- bash -lc "rsync -a --delete --exclude .git --exclude '.venv*' --exclude __pycache__ \
  /mnt/c/Users/Atlas/r_code/prometeu/ ~/prometeu/ && cd ~/prometeu \
  && .venv/bin/python -m ruff check . && .venv/bin/python -m mypy src/prometeu \
  && .venv/bin/python -m pytest -q tests/security && .venv/bin/python -m pytest -q"
```

### Contagens da suíte inteira (após a tarefa G0)
- Windows: 1558 passam, 36 pulados, 303 xfailed (todos de gate), 0 xpassed, 0 falhas
  (antes da G0: 1513 passam e 311 xfailed, 8 deles achados; a G0 somou 37 testes novos em
  `tests/unit/test_vault_nomes_unicode.py` e converteu os 8 achados em testes normais).
- Linux (WSL): 1576 passam, 21 pulados, 301 xfailed, 0 xpassed, 0 falhas (antes da G0: 1531, 21,
  309). Os 2 xfailed a menos que no Windows são as duas junções (`test_seg_links_simbolicos.py` e
  `test_seg_web_estaticos.py`), que só rodam no Windows.
- `tests/security` sozinho: Windows 123 passam, 6 pulados, 303 xfailed; Linux 125 passam,
  6 pulados (4 junções do T2, 1 do T22, 1 do SDK `mcp`), 301 xfailed.

Os testes que sobem `python -m prometeu mcp serve`, o indexador ou o servidor web em subprocesso
hoje falham (o `--runxfail` mostra) por "servidor fechou o stdout (EOF)" ou `ModuleNotFoundError` no
filho, não por erro do teste; continuam xfail estrito e só passam quando o servidor/indexador existir
e falar o protocolo.

## Nomes de arquivos (únicos em todo `tests/`)

Não há `__init__.py` em `tests/unit` nem `tests/integration`; não crie em `tests/security`
também — siga o padrão (`seg_apoio.py` é importado como módulo de topo: a pasta entra no
`sys.path` pelo modo `prepend` do pytest). Nomes prefixados para não colidir:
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
- `test_seg_web_estaticos.py` (T22)
- `test_seg_web_conexoes.py` (T23)
- `test_seg_web_entrada_automatica.py` (leitura automática de `_entrada/`: token, origem e links; T2 e T10)
- `seg_apoio.py` (helpers, sem testes)

## Fixtures compartilhadas

- `tests/support/archive.py` — escrita determinística de ZIP
- `tests/support/epub.py` — gerador EPUB sintético + variantes hostis (`write_hostile_epub`)
- `tests/support/docx.py` — gerador DOCX sintético + variantes hostis (`write_hostile_docx`)
- `tests/support/pdf.py` — PDF sintético (`write_pdf`)
- `tests/support/semantic.py` — `SemanticDocument` sintético para testes de grafo

## Referências

- `docs/design/arquitetura.md` — seções 3 (contratos), 4.4 (esquema/PRAGMAs), 5 (indexador), 6 (ameaças T1–T23), 7 (tetos), 8 (códigos).
- `docs/design/grafo-mcp.md` — seções 10 (MCP), 11 (Web), 12 (erros).
- `docs/plans/2026-12-13-grafo-mcp.md` — tarefas G1–G14, H1–H10, I1–I14 (a partir da linha 2823).

## Fechamento do gate I (I14, 2026-12-17)

`pytest tests/security -rx` no Windows: 427 passam, 11 pulados, **0 xfailed**. Os 6 últimos `xfail`
eram do gate I (I9): `test_titulo_hostil_sai_em_json_com_nosniff` (corrigido: o frontmatter só
aceita um subconjunto de YAML, então o título hostil vai entre aspas, e a resposta de
`/api/no/<id>` é o nó, não `{"no": ...}`) e cinco que importavam `sanitizar_para_frontend`,
`sanitizar_links` e `obter_nota_para_frontend` de `prometeu.web.api`. Essas funções nunca foram
do design: a sanitização é do front (Markdown vira elementos React, sem HTML bruto). Os cinco
foram trocados por `test_seg_web_frontend_xss.py`, que trava esse contrato no repositório.
