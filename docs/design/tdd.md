# Prometeu — Estratégia de TDD para os Gates G, H e I

Data: 2026-12-14. Status: **proposta do designer**, aguardando revisão do Gabriel.
Base: `docs/design/arquitetura.md`, `docs/design/grafo-mcp.md`, `docs/plans/2026-12-13-grafo-mcp.md` (linhas 2823+).

---

## 1. Regras do Ciclo TDD do Projeto

### 1.1 Ciclo Obrigatório (RED–GREEN–REFACTOR)

1. **Teste primeiro** — escreva o teste que falha *pelo motivo certo* (ex.: `AssertionError` no
   campo exato ou o código de erro esperado). `ModuleNotFoundError` só é aceitável no primeiro
   teste de um módulo que ainda não existe; a partir do segundo teste, a falha tem de ser a
   asserção ou o código esperado, nunca `ImportError`/`AttributeError`.
2. **Ver falhar** — rode só o teste novo; confira a mensagem de erro.
3. **Mínimo para passar** — implemente o menor código que faz o teste passar.
4. **Veja passar** — rode o teste novo de novo.
5. **Suíte completa** — rode `pytest -q`; todos os testes (incluindo os 130 originais) devem passar.
6. **Refatore** — se houver duplicação ou cheiro, refatore com a suíte verde.

### 1.2 Registro do "Motivo Certo" no Commit

O corpo da mensagem de commit **deve** conter uma linha `Test-Failure:` descrevendo o que o teste afirmava e por que falhou *antes* do código:

```
feat(grafo): parser de nota com trechos e posições

Test-Failure: tests/unit/test_grafo_parser.py::test_parser_extrai_trechos_com_posicao
  assert nota.trechos[0].inicio == 0  # falhou: inicio vinha 1 (contava o BOM)

Co-Authored-By: Nemotron Ultra 550B <noreply@nvidia.com>
```

### 1.3 Restrições Rígidas

| Regra | Descrição |
|-------|-----------|
| **130 testes originais** | Nunca editados. Se um teste antigo falhar, o *refactor* está errado. |
| **Testes novos em arquivos novos** | Um arquivo por unidade lógica; nomes **únicos em todo `tests/`** (não há `__init__.py` em `tests/unit` nem `tests/integration`). `tests/unit` e `tests/integration` continuam **planos** (sem subpastas novas), com prefixo por camada: `test_grafo_*`, `test_mcp_*`, `test_web_*`, `test_cli_*`. Exceções: `tests/security/` (`test_seg_*`) e `tests/desempenho/` (`test_desempenho_*`). |
| **`xfail(strict=True, reason="gate G/H/I: <tarefa>")`** | Para especificação executável de código futuro. Quem remove o `xfail` é quem implementa a tarefa citada. O `reason` **deve** citar a tarefa (ex.: `gate G: G4 regra de normas`). |
| **Import tardio** | Em testes de segurança e MCP/web: `from prometeu.mcp.tools... import ...` **dentro** do teste (não no topo do módulo), para que a coleta não quebre se o módulo não existe ainda. |
| **Sem rede, sem pickle, LF sempre** | Fixtures sintéticas, `tmp_path`, `monkeypatch`. |

---

## 2. Estratégia por Camada

| Camada | Tipo | Diretório / Arquivo Sugerido | Dublês | Real | Proibido |
|--------|------|------------------------------|--------|------|----------|
| **Parser de nota** (`graph/parser.py`) | Unitário | `tests/unit/test_grafo_parser.py` | `NotaLida` esperada construída à mão; bytes de Markdown sintético | `markdown.frontmatter.parse_tolerant` (reuso de F) | Abrir arquivo; rede; `sleep` |
| **Regras do grafo** (cada uma) | Unitário | `tests/unit/test_grafo_rules_<nome>.py` | `NotaLida` fixa por teste; `Extracao` esperada | Código da regra pura (sem E/S) | Estado entre notas; E/S; `random` sem semente |
| **Store / Esquema SQLite** (`graph/store.py`) | Unitário + Integração | `tests/unit/test_grafo_store.py`, `tests/integration/test_grafo_store_integracao.py` | Conexão `:memory:` para unitário; arquivo temp para integração | `sqlite3` stdlib; PRAGMA WAL, `query_only` | Rede; arquivos fora de `tmp_path`; ordem dependente |
| **Indexador Incremental** (`graph/indexer.py`) | Integração | `tests/integration/test_grafo_indexer_incremental.py` | Vault temporário com `tmp_path`; gerador determinístico | `os.scandir`, `hashlib`, trava de arquivo real | `sleep` longo; rede; documento real |
| **Notas de Entidade** (`graph/entidades.py`) | Unitário + Integração | `tests/unit/test_grafo_entidades.py`, `tests/integration/test_grafo_entidades_integracao.py` | `VaultLayout` real em `tmp_path`; notas esperadas em string | `publish_document` (reuso de F) | Escrita fora de `prometeu/{normas,julgados,orgaos,obras,pessoas}/` |
| **Consultas** (`graph/consultas.py`) | Unitário + Integração | `tests/unit/test_grafo_consultas.py`, `tests/integration/test_grafo_consultas_integracao.py` | Banco pré-povoado (fixture `banco_com_grafo`) | `ConsultasSQLite` real; `progress_handler` | `OFFSET`; cursores não opacos; `LIMIT` > teto |
| **MCP — Unidade** (`pytest.importorskip("mcp")` quando precisar do SDK: sem o extra `[mcp]` o teste é pulado, nunca falha) | Unitário | `tests/unit/test_mcp_tools_*.py` | `ConsultasGrafo` mock (Protocol); `FastMCP` não instanciado | Lógica de paginação, validação, códigos de erro | `stdio` real; SDK `mcp` importado no topo |
| **MCP — Cliente Real (stdio)** | Integração | `tests/integration/test_mcp_stdio.py` | Vault + índice real em `tmp_path` | Processo filho `prometeu mcp serve`; `ClientSession` do SDK | Rede; `print` no stdout (testa `T21`) |
| **Servidor Web (Python)** | Unitário + Integração | `tests/unit/test_web_server.py`, `tests/integration/test_web_api.py` | `ConsultasGrafo` mock; `http.server` em thread | `http.server`, `hmac`, `secrets` | Bind fora de `127.0.0.1`; CORS; CDN |
| **Front (Vitest + Testing Library)** | Unitário (JS) | `web/frontend/src/**/*.test.tsx` | MSW para API; `graphology`/`sigma.js` mockados | React, Vite, Testing Library | Requisição fora de `127.0.0.1`; `fetch` real no teste unitário |
| **E2E (Playwright — só dev)** | E2E | `web/frontend/e2e/**/*.spec.ts` | Servidor real em `127.0.0.1:porta`; vault temp | Navegador real; upload real | Rede externa (falha se houver); CI **não roda** |
| **Desempenho** | Benchmark | `tests/desempenho/test_grafo_perf.py` (marcado `@pytest.mark.desempenho`) | Vault sintético 10⁴/10⁵ nós gerado na hora | Indexador, consultas reais | Flakiness: tolerância relativa, não absoluta |

---

## 3. Critérios de Aceite por Tarefa (G1–G14, H1–H10, I1–I14)

> **Convenção**: cada linha = "arquivo::teste — o que afirma" → critério objetivo.
> Quando depende de proposta **Pn**, marcado `(depende de Pn)`.
> Códigos e tetos vêm de `arquitetura.md` seções 8 e 7.

### Gate G — Grafo

| Tarefa | Teste(s) que Falham Primeiro | Critério de Aceite |
|--------|------------------------------|-------------------|
| **G1** Corpus anotado + medidor | `tests/unit/test_grafo_medidor.py::test_medidor_conta_tp_fp_fn`<br>`tests/unit/test_grafo_medidor.py::test_precisao_nao_cai` | Arquivo `tests/fixtures/grafo/baseline.json` versionado; `precisao_atual >= precisao_baseline` por regra (falha CI se cair); metas ≥ 98% precisão por regra, ≥ 90% cobertura normas/julgados. O medidor fica em `tests/support/grafo_medidor.py` (não é arquivo de teste). |
| **G2** Parser de nota | `tests/unit/test_grafo_parser.py::test_parser_extrai_trechos_com_posicao`<br>`tests/unit/test_grafo_parser.py::test_parser_valida_limites` | `NotaLida` com `trechos` (âncora, bloco, texto plano, seção, linha), `links` (alvo cru, ancora_alvo, trecho, inicio, fim, forma), `secoes`, `diagnosticos`; falha se `inicio >= fim` ou `fim > len(texto)`; `LimitesIndice` respeitado (código `INDEX_LIMIT`). |
| **G3** Regras: estrutura, links, tags, URLs | `tests/unit/test_grafo_rules_estrutura.py::test_estrutura_gera_contem`<br>`tests/unit/test_grafo_rules_links.py::test_linka_alvo_cru`<br>`tests/unit/test_grafo_rules_tags.py::test_marcado_com_so_frontmatter`<br>`tests/unit/test_grafo_rules_urls.py::test_url_nunca_acessada` | `contem` hierárquico (documento→seção→trecho); `linka` com alvo **cru** (resolução depois); `marcado_com` só de `tags` do frontmatter; `url` nó criado, nunca acessada (testa `T14`). |
| **G4** Regra de normas | `tests/unit/test_grafo_rules_normas.py::test_artigo_so_mesma_frase`<br>`tests/unit/test_grafo_rules_normas.py::test_sigla_tabela_fechada` | Artigo só liga à norma citada **na mesma frase**; "desta Lei" sozinho não liga; siglas pela tabela fechada (LGPD, CF/88, CDC, CLT, CPC, CC, Marco Civil…). `cite` + `parte_de` agregados em sinapse (depende de P1). |
| **G5** Regra de julgados | `tests/unit/test_grafo_rules_julgados.py::test_tribunal_por_classe_inequivoco`<br>`tests/unit/test_grafo_rules_julgados.py::test_sumula_sem_tribunal_nao_liga` | Tribunal pela classe só se inequívoco (REsp→STJ, ADI→STF); súmula sem tribunal explícito não liga. `cite` + `julgado_por` agregados (depende de P1). |
| **G6** Regra de órgãos | `tests/unit/test_grafo_rules_orgaos.py::test_sigla_ambigua_ignorada` | Lista fechada; sigla ambígua sozinha (ex.: TRF sem região) é ignorada. `emitida_por` agregado (depende de P1). |
| **G7** Regra de obras | `tests/unit/test_grafo_rules_obras.py::test_abnt_apenas_secoes_referencias`<br>`tests/unit/test_grafo_rules_obras.py::test_isbn_digito_verificador` | Só em seções Referências/Bibliografia/Obras citadas; ISBN com dígito verificador válido. `cite` + `exemplar_de` agregados (depende de P1). |
| **G8** Regra de pessoas | `tests/unit/test_grafo_rules_pessoas.py::test_sem_fusao_homonimos` | Autores do frontmatter e referências; homônimos **não** fundidos sem ISBN/obra em comum. `autor_de` agregado (depende de P1). |
| **G9** Esquema SQLite + FTS5 | `tests/unit/test_grafo_store.py::test_esquema_completo`<br>`tests/unit/test_grafo_store.py::test_fts5_existe_ou_erro` | Tabelas `meta`, `arquivos`, `nos`, `arestas`, `trechos_fts`, `diagnosticos`, `sinapses` (P1), `links`; índices; `PRAGMA` WAL, `query_only`, `trusted_schema=OFF`; checagem FTS5 na abertura → `INDEX_FTS5_MISSING` (exit 8). |
| **G10** Indexação incremental + equivalência | `tests/integration/test_grafo_indexer_incremental.py::test_incremental_igual_do_zero`<br>`tests/integration/test_grafo_indexer_incremental.py::test_rebuild_muda_geracao` | Trava SO (`fcntl.flock`/`msvcrt.locking`); `mtime`+`tamanho`→hash; transação por arquivo; recálculo sinapses afetadas; `--rebuild` troca arquivo inteiro; **dump canônico idêntico** (JSON canônico, ordenado, sem `rid`, `id` auto, `atualizado_em`). |
| **G11** Notas de entidade | `tests/integration/test_grafo_entidades_integracao.py::test_entidade_nao_sobrescreve_editada`<br>`tests/integration/test_grafo_entidades_integracao.py::test_citado_em_ordenado` | Proteção por hash (reuso `publish_document`); seção "Citado em" ordenada por documento+âncora; teto de itens; aviso `INDEX_ENTITY_NOTE_EDITED` se editada à mão; pasta correta por tipo. |
| **G12** Consultas | `tests/integration/test_grafo_consultas_integracao.py::test_buscar_bm25_snippet`<br>`tests/integration/test_grafo_consultas_integracao.py::test_vizinhanca_cte_3_saltos`<br>`tests/integration/test_grafo_consultas_integracao.py::test_caminho_bfs_bidirecional_6`<br>`tests/integration/test_grafo_consultas_integracao.py::test_relacionados_jaccard` | `buscar`: BM25 + `snippet`, filtros tipo/tag, paginação keyset (cursor opaco base64url JSON ≤ 512 B); `vizinhanca`: CTE recursiva 3 saltos, limite nós; `caminho`: BFS bidirecional 6 saltos, origem de cada aresta; `relacionados`: Jaccard 4 casas, desempate id, candidatos ≤ 1000. Tetos de `limites.py` (QUERY_TIMEOUT, QUERY_INVALID, QUERY_CURSOR_*). |
| **G13** CLI `prometeu index` | `tests/integration/test_cli_index.py::test_index_watch_varredura_2s`<br>`tests/integration/test_cli_index.py::test_index_rebuild_forca` | `--vault`, `--watch` (varredura 2 s configurável 1–60, trava por passada), `--rebuild`; índice em `.prometeu/indice.sqlite` fora do git; exit 0 com avisos, 8 em falha. |
| **G14** Fechamento E2E | `tests/integration/test_grafo_e2e.py::test_ingestao_indice_consultas` | Ingestão (gate F) → índice → consultas sobre arquivos gerados; CI nos 3 sistemas (WAL + trava Windows); `docs/execution-status.md` atualizado. |

### Gate H — MCP

| Tarefa | Teste(s) que Falham Primeiro | Critério de Aceite |
|--------|------------------------------|-------------------|
| **H1** Extra `[mcp]` travado por hash | `tests/unit/test_mcp_extra_mcp.py::test_requirements_mcp_lock_existe` | `requirements-mcp.lock` gerado como locks atuais; instalação opcional no CI; `import prometeu` sem extra funciona. |
| **H2** Servidor FastMCP stdio | `tests/integration/test_mcp_stdio.py::test_servidor_inicia_indexa_le`<br>`tests/unit/test_mcp_server.py::test_logs_so_stderr` | `stdio`; logs **só stderr**; indexação incremental ao iniciar; depois só leitura (`mode=ro`); ferramenta `estatisticas`. |
| **H3** `buscar` + `ler_nota` | `tests/integration/test_mcp_stdio.py::test_buscar_paginado_20_50`<br>`tests/integration/test_mcp_stdio.py::test_ler_nota_4000_cursor` | `buscar`: 20/página (máx. 50), trecho ≤ 200 chars; `ler_nota`: 4000 chars/página, cursor; `proxima_pagina` uniforme; JSON compacto. |
| **H4** `vizinhanca` + `caminho` | `tests/integration/test_mcp_stdio.py::test_vizinhanca_3_saltos_100`<br>`tests/integration/test_mcp_stdio.py::test_caminho_6_saltos` | `vizinhanca`: ≤ 3 saltos, ≤ 100 nós; `caminho`: ≤ 6 saltos; tetos de `limites.py`. |
| **H5** `listar_entidades` + `listar_tags` | `tests/integration/test_mcp_stdio.py::test_listar_entidades_paginado`<br>`tests/integration/test_mcp_stdio.py::test_listar_tags_paginado` | Paginadas (cursor), ordem `peso` ou `nome`, limite 50 (máx. 100). |
| **H6** Limites fixos + `readOnlyHint` | `tests/unit/test_mcp_paginas.py::test_teto_resposta_32kib`<br>`tests/unit/test_mcp_tools_leitura.py::test_readonly_hint_todas` | Resposta ≤ 32 KiB serializados (P9); todas `readOnlyHint: true` (exceto `ingerir`); `proxima_pagina` sempre presente (`null` se fim). |
| **H7** `ingerir` só com `--permitir-ingestao` | `tests/integration/test_mcp_stdio.py::test_ingerir_so_com_flag`<br>`tests/unit/test_mcp_tools_ingestao.py::test_validar_nome_recusa_barra_pontos` | `--permitir-ingestao` habilita; aceita **um nome** em `_entrada/`; barra/`..` → `MCP_INGEST_NAME_INVALID`; desligado → `MCP_INGEST_DISABLED`; reaproveita `IngestPipeline`. |
| **H8** Teste com cliente real SDK stdio | `tests/integration/test_mcp_stdio.py::test_cliente_real_lista_ferramentas`<br>`tests/integration/test_mcp_stdio.py::test_cliente_real_chama_cada_uma` | Processo filho `prometeu mcp serve`; `ClientSession` lista ferramentas, chama cada uma, confere tetos, paginação, recusa fora de `_entrada/`. |
| **H9** README 4 clientes | `tests/unit/test_mcp_readme.py::test_readme_tem_config_claude_code`<br>`tests/unit/test_mcp_readme.py::test_readme_tem_config_claude_desktop`<br>`tests/unit/test_mcp_readme.py::test_readme_tem_config_codex`<br>`tests/unit/test_mcp_readme.py::test_readme_tem_config_hermes` | Sintaxe de cada cliente verificada na doc oficial no momento do gate; testada na prática onde possível. |
| **H10** Fechamento | `tests/integration/test_mcp_e2e.py::test_ci_tres_sistemas_com_extra` | CI com job `[mcp]` nos 3 sistemas; `docs/`, `execution-status.md`. |

### Gate I — Interface

| Tarefa | Teste(s) que Falham Primeiro | Critério de Aceite |
|--------|------------------------------|-------------------|
| **I1** Licença Figma + atribuição | `tests/unit/test_web_assets.py::test_notice_tem_atribuicao_figma` | Licença conferida (provável CC BY 4.0); atribuição em `NOTICE` **antes** de exportar ativos; URL portfólio e ícone Gabriel confirmados. |
| **I2** Ícones SVG exportados | `tests/unit/test_web_assets.py::test_icones_svg_em_assets` | Ícones do frame `Icons` (nó `2:587`): `Document add`, `Layers`, `Link`, `Settings`, `Lock check`, `Search`, `Filter`, `Eye`/`Hide`, `Expand`, `Danger`, `Loading`, `Check`; logo GitHub oficial. |
| **I3** Projeto frontend (React + Vite + TS) | `web/frontend/` — `npm run lint`, `typecheck`, `test` verdes | Estrutura, tokens do kit (verdes) + glassmorphism (branco translúcido, desfoque, borda clara, sombra); `prefers-reduced-transparency` → painéis sólidos; contraste WCAG AA. |
| **I4** Grafo sigma.js + graphology | `web/frontend/src/components/Grafo.test.tsx` (Vitest) | ForceAtlas2 em worker; hover destaca vizinhos; filtros tipo/tag; busca. |
| **I5** Servidor `http.server` | `tests/integration/test_web_servidor.py::test_bind_127_0_0_1_token`<br>`tests/integration/test_web_servidor.py::test_csp_estrita` | Só `127.0.0.1`, porta livre; token 32 bytes no fragmento `#t=`; cabeçalho `X-Prometeu-Token` + `hmac.compare_digest`; checagem `Host`; sem CORS; CSP estrita (`default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'none'`). |
| **I6** API de leitura | `tests/integration/test_web_api.py::test_api_grafo_filtros`<br>`tests/integration/test_web_api.py::test_api_no_id`<br>`tests/integration/test_web_api.py::test_api_buscar`<br>`tests/integration/test_web_api.py::test_api_estatisticas_config` | Rotas `/api/grafo`, `/api/no/<id>`, `/api/buscar`, `/api/estatisticas`, `/api/config`; tetos: `limite_nos` padrão 2000 (máx. 10000), resposta ≤ 8 MiB, prazo 5 s (`QUERY_TIMEOUT`). |
| **I7** Upload `POST /api/upload` | `tests/integration/test_web_upload.py::test_upload_50mib_formato_conteudo`<br>`tests/integration/test_web_upload.py::test_upload_deposita_entrada_ingestao` | ≤ 50 MiB; formato por **conteúdo** (`%PDF-`; ZIP `mimetype` EPUB; ZIP `word/document.xml`); grava em `_entrada/`; ingestão supervisionada; `/api/ingestoes/<id>` status. Códigos: 400, 401, 403, 404, 405, 411, 413 (antes de ler), 415, 421, 429, 503, 504. |
| **I8** Páginas (wireframe) | `web/frontend/src/pages/*.test.tsx` (Vitest) | Início, Conhecimento, Conectar com IA (trechos do README H), Configurações (vault exibição, `--watch`, limite upload, reduzir transparência), Termos (local, sem conta/telemetria/cookies; LGPD; sem ISO). |
| **I9** Painel lateral Markdown + XSS | `web/frontend/src/components/PainelMarkdown.test.tsx` (Vitest + corpus `tests/fixtures/xss/`) | **HTML bruto desligado + sanitização**; links externos `target="_blank" rel="noopener noreferrer"`; corpus XSS testado. |
| **I10** Empacotar build no pacote Python | `tests/unit/test_web_packaging.py::test_wheel_contem_assets` | `package-data` em `pyproject.toml`; `npm ci` + lock; build reprodutível; wheel contém `web/static/`. |
| **I11** Testes Python servidor (segurança) | `tests/integration/test_web_seguranca.py::test_token_host_csrf_csp_upload` | Token, `Host`, CSRF (cabeçalho próprio força preflight, sem CORS), CSP, upload hostil (T3, T11, T12). |
| **I12** Vitest + Testing Library + Playwright (dev) | `web/frontend/e2e/*.spec.ts` (Playwright) | **Falha com qualquer requisição fora de `127.0.0.1`**; `npm test` roda Vitest; Playwright só em dev (não no CI). |
| **I13** Desempenho 10 mil nós | `web/frontend/perf/fps.mjs` (Playwright, só em dev; `npm run perf:10k`) | Orçamento de quadros fixado no início do gate I (questão Q7 da arquitetura); proposta do `ui-ux.md` §9.1: ≥ 30 fps com 10⁴ nós e painéis abertos. |
| **I14** Fechamento | `tests/integration/test_web_e2e.py::test_ci_npm_lint_typecheck_test_build` | CI: `npm` lint, typecheck, test, build (job Node); `docs/`, `execution-status.md`, atribuição `NOTICE`. |

---

## 4. Fixtures sem Documento Real

### 4.1 Gerador de Vault Sintético (`tests/support/vault.py`)

```python
# Determinístico, com semente (seed=42 por padrão).
# Gera:
# - Notas Prometeu (documentos) com frontmatter válido, âncoras ^p-^t-^i-, sentinela, seção usuário.
# - Notas de entidade (normas, julgados, órgãos, obras, pessoas) com "Citado em".
# - Notas do usuário (qualquer .md fora de prometeu/).
# - Arquivos grandes (10⁴/10⁵ nós) gerados na hora, **nunca versionados**.
# - Texto "canário" (ex.: "CANARIO_PROMETEU_NAO_VAZA") injetado em trechos para provar que logs não vazam texto.
```

**Armadilhas por regra (exemplos injetados no corpus sintético):**

| Regra | Armadilha |
|-------|-----------|
| Normas | "art. 7º da Lei 13.709/2018" (liga) vs. "conforme esta Lei" (não liga); sigla "LGPD" em meio a palavra ("xLGPDy"); múltiplas normas na mesma frase. |
| Julgados | "REsp 1.234.567" (liga STJ) vs. "REsp" sozinho; "ADI 1234" (liga STF) vs. "súmula 123" sem tribunal; classe ambígua ("AI" pode ser STF ou STJ). |
| Órgãos | "TRF" sem região (ignorado); "CNJ" vs. "CNJ/STF"; sigla dentro de palavra. |
| Obras | Referência ABNT fora de seção Referências (ignorado); ISBN inválido (dígito verificador errado); ISBN-10 vs ISBN-13. |
| Pessoas | "Maria Souza" em dois documentos sem obra/ISBN comum (duas pessoas); "M. Souza" abreviado. |
| Links | Wikilink para nota inexistente (`[[nao-existe]]`); link Markdown com título; embed `![[imagem.png]]`; alvo ambíguo (dois arquivos com mesmo nome). |
| URLs | `http://exemplo.com` (escapado no texto, vira nó `url`); `www.exemplo.com`; e-mail `a@b` (escapado). |
| Estrutura | Heading nível 7 (virar parágrafo); lista com 33 níveis (recusa `MARKDOWN_UNSUPPORTED_BLOCK`); tabela com célula mesclada (HTML + aviso `TABLE_AS_HTML`). |

### 4.2 Corpus Anotado do Grafo (`tests/fixtures/grafo/`)

**Formato do arquivo de anotação (JSON Lines, um por documento):**

```json
{
  "arquivo": "lei-13709-2018.md",
  "texto": "O tratamento de dados pessoais somente poderá ser realizado nas hipóteses do art. 7º da Lei 13.709/2018.",
  "esperado": {
    "normas": [
      {"regra": "normas", "trecho": "art. 7º da Lei 13.709/2018", "alvo": "norma-lei-13709-2018-art-7", "tipo": "cita"}
    ],
    "julgados": [],
    "orgaos": [],
    "obras": [],
    "pessoas": [],
    "urls": [],
    "tags": []
  }
}
```

A anotação só marca o que está **no texto** do trecho, nada inferido (o exemplo não liga a
norma ao Congresso porque o órgão não aparece no trecho).

**Textos de atos oficiais sem proteção autoral (Lei 9.610/1998, art. 8º, IV):**
- Constituição Federal de 1988 (textos oficiais)
- Leis ordinárias, decretos, MPs publicadas no DOU
- Decisões do STF, STJ, TST, TRFs (textos das decisões)
- Súmulas e jurisprudência

**Textos sintéticos com armadilhas** — gerados por `tests/support/vault.py` com seed fixa.

### 4.3 Corpus XSS (`tests/fixtures/xss/`)

Arquivos `.md` com payloads:
- `<script>alert(1)</script>`
- `<img src=x onerror=alert(1)>`
- `javascript:alert(1)` em link
- `<svg onload=alert(1)>`
- Unicode bidi overrides (`\u202e`, `\u202d`)
- CSS `expression()` (IE legacy)
- `data:` URIs

Testes Vitest/Playwright confirmam que **não executam** no painel lateral (sanitização + CSP).

### 4.4 Grafos Grandes Sintéticos (10⁴ e 10⁵ nós)

Gerados **na hora** por `tests/support/grafo_grande.py` (seed fixa):
- 10⁴ nós ≈ 150 documentos, 10⁵ nós ≈ 1.500 documentos
- Distribuição realista de tipos (documentos, normas, julgados, etc.)
- **Nunca versionados**: gerados em `tmp_path` (ou `tmp_path_factory`, escopo de sessão), nunca
  dentro do repositório

### 4.5 Texto "Canário"

```python
CANARIO = "CANARIO_PROMETEU_NAO_VAZA_2026_12_14"
```

Injetado em trechos de notas sintéticas. Testes `tests/security/test_seg_logs_sem_texto.py` (T17) buscam `CANARIO` em `stderr`, `stdout`, logs HTTP/MCP, `diagnosticos` — **não deve aparecer**.

---

## 5. Medidor de Precisão e Cobertura do Grafo (`tests/support/grafo_medidor.py`)

### 5.1 Definições

- **Precisão por regra** = `TP / (TP + FP)` onde:
  - `TP` (true positive) = aresta esperada no corpus anotado **e** extraída.
  - `FP` (false positive) = aresta extraída **mas não** esperada.
- **Cobertura por regra** = `TP / (TP + FN)` onde:
  - `FN` (false negative) = aresta esperada **mas não** extraída.

### 5.2 Baseline Versionado

Arquivo: `tests/fixtures/grafo/baseline.json`. **Os números abaixo são ilustrativos** (só o
formato): o baseline real nasce da primeira medição na tarefa G1 e só muda por commit
explícito, com a medição no corpo.

```json
{
  "versao_prometeu": "<versão que mediu>",
  "regras": {
    "normas": {"precisao": 0.985, "cobertura": 0.912, "tp": 197, "fp": 3, "fn": 19},
    "julgados": {"precisao": 0.981, "cobertura": 0.905, "tp": 154, "fp": 3, "fn": 16},
    "orgaos": {"precisao": 0.992, "cobertura": 0.940, "tp": 87, "fp": 1, "fn": 6},
    "obras": {"precisao": 0.978, "cobertura": 0.880, "tp": 62, "fp": 2, "fn": 9},
    "pessoas": {"precisao": 0.965, "cobertura": 0.850, "tp": 41, "fp": 2, "fn": 8},
    "urls": {"precisao": 1.0, "cobertura": 1.0, "tp": 23, "fp": 0, "fn": 0},
    "tags": {"precisao": 1.0, "cobertura": 1.0, "tp": 34, "fp": 0, "fn": 0},
    "estrutura": {"precisao": 1.0, "cobertura": 1.0, "tp": 1200, "fp": 0, "fn": 0},
    "links": {"precisao": 0.990, "cobertura": 0.950, "tp": 312, "fp": 3, "fn": 16}
  }
}
```

### 5.3 Regra "Precisão Não Cai"

Teste: `tests/unit/test_grafo_medidor.py::test_precisao_nao_cai`

```python
def test_precisao_nao_cai(baseline: Baseline, atual: MedidaAtual) -> None:
    for regra, b in baseline.regras.items():
        a = atual.regras[regra]
        assert a.precisao >= b.precisao - 1e-6, f"Precisão caiu em {regra}: {b.precisao:.3f} → {a.precisao:.3f}"
```

**Falha o CI** se qualquer regra cair.

### 5.4 Metas

Metas do design (seção 7): **precisão ≥ 98% em toda regra** e **cobertura ≥ 90% para normas e
julgados**. Nas demais regras o design não fixa cobertura; o medidor registra o valor e a regra
"não cai" vale do mesmo jeito.

| Regra | Precisão mínima | Cobertura mínima |
|-------|-----------------|------------------|
| Normas | **≥ 98%** | **≥ 90%** |
| Julgados | **≥ 98%** | **≥ 90%** |
| Órgãos, obras, pessoas | **≥ 98%** | não cai em relação ao baseline |
| URLs, tags, estrutura, links | **≥ 98%** (esperado 100%: regras sintáticas) | não cai |

---

## 6. Equivalência Incremental == Do Zero

### 6.1 Como o Teste Funciona

Arquivo: `tests/integration/test_grafo_indice_equivalencia.py`

```python
def test_incremental_igual_do_zero(tmp_path: Path, seed: int = 42) -> None:
    # 1. Vault temporário
    vault = tmp_path / "vault"
    gerar_vault_sintetico(vault, seed=seed, n_docs=50)

    # 2. Sequência de operações determinísticas (seed fixa)
    ops = [
        ("criar", "doc-novo.md", conteudo_novo()),
        ("editar", "doc-existente.md", edicao_aleatoria()),
        ("renomear", "velho.md", "novo.md"),
        ("apagar", "doc-apagar.md"),
        ("criar_alvo_link_quebrado", "alvo.md"),
        ("editar_nota_entidade", "prometeu/normas/lei-x.md", secao_usuario_nova()),
    ]
    for op, *args in ops:
        aplicar_op(vault, op, *args)
        rodar_index(vault)  # incremental

    # 3. Dump canônico do incremental
    dump_inc = dump_canonico(vault / ".prometeu" / "indice.sqlite")

    # 4. Vault idêntico final → rebuild do zero
    rodar_rebuild(vault)
    dump_zero = dump_canonico(vault / ".prometeu" / "indice.sqlite")

    # 5. Comparação byte-a-byte
    assert dump_inc == dump_zero
```

### 6.2 Dump Canônico

Regra única definida em `arquitetura.md` §5 ("Invariante"): chaves substitutas trocadas
pela chave natural; `meta.atualizado_em` e `meta.geracao` fora. O que segue detalha.

- Todas as tabelas **exceto**: `rid` (rowid do FTS), `id` autoincremento (`arquivos.id`), `atualizado_em` (meta).
- Linhas ordenadas por PK (ou por todas as colunas se sem PK).
- Serialização: JSON canônico (`sort_keys=True`, `separators=(",", ":")`, `ensure_ascii=False`).

### 6.3 O Que Fica Fora e Por Quê

| Campo | Fora? | Por Quê |
|-------|-------|---------|
| `rid` (FTS rowid) | Sim | Implementação interna do FTS5; não é dado do domínio. |
| `arquivos.id`, `arestas.id` e FKs `arquivo_id` | Trocados pela chave natural | Ordem de inserção varia; `arquivo_id` vira o caminho do arquivo e a aresta é identificada por `(origem, destino, tipo, arquivo, ancora, inicio, fim, regra)`. |
| `meta.atualizado_em` | Sim | Timestamp da última escrita; irrelevante para equivalência semântica. |
| `meta.geracao` | Sim | Conta as passadas do indexador: o incremental passou várias vezes, o do zero uma. |

---

## 7. Metas de Cobertura

### 7.1 Hoje (Sem Ferramenta de Cobertura)

**Meta verificável sem dependência nova:**
> **Toda função pública e todo código de erro tem teste.**

Verificação por script/AST (`tests/support/cobertura_verificavel.py`):

```python
# 1. Coleta todas as funções públicas (não começam com _) em src/prometeu/**/*.py
# 2. Coleta todos os `raise <Erro>(code="CODIGO")` e `return Err(code="CODIGO")`
# 3. Verifica se existe teste que:
#    - Chama a função (unitário) OU
#    - Exercita o caminho que levanta o código (integração)
# 4. Falha se houver função pública sem teste OU código de erro sem teste.
```

### 7.2 Cobertura de Linhas (pytest-cov) — **Proposta de Dependência Nova**

- **Proposta**: adicionar `pytest-cov` como dependência de desenvolvimento.
- **Meta**: ≥ 90% cobertura de linhas em `src/prometeu/graph/`, `src/prometeu/mcp/`, `src/prometeu/web/`.
- **Decisão**: só entra após aprovação do Gabriel (registro em `pyproject.toml` `[project.optional-dependencies]` `test`).

---

## 8. Metas de Desempenho

### 8.1 Tabelas de Referência (Arquitetura Seção 7 + UI-UX)

| Métrica | 10⁴ Nós | 10⁵ Nós |
|---------|---------|---------|
| Varredura sem mudança (`index`) | < 0,3 s | < 1,5 s |
| Incremental (1 nota alterada + entidades) | < 1 s | < 2 s |
| Rebuild completo | < 30 s | < 5 min |
| `buscar` (p95) | < 50 ms | < 200 ms |
| `vizinhanca` 3 saltos, 100 nós (p95) | < 100 ms | < 300 ms |
| `caminho` 6 saltos (p95; teto 2 s) | < 300 ms | < 1,5 s |
| `/api/grafo` completo | ≤ 2,5 MiB, < 1 s | Parcial: `limite_nos` 10.000, ≤ 4 MiB, < 2 s |
| Tamanho do banco | < 50 MiB | < 500 MiB |
| Front: 10 mil nós + painéis (I13) | ≥ 30 fps (proposta do `ui-ux.md`; fixar no gate I) | ≥ 20 fps, grafo parcial |

### 8.2 Como Medir Sem Flakiness

**Proposta: Marcador `@pytest.mark.desempenho` + Tolerância Relativa no CI**

```python
# tests/desempenho/test_grafo_perf.py
import pytest
import statistics

@pytest.mark.desempenho
def test_buscar_p95_10k(banco_10k: str) -> None:
    tempos = []
    for _ in range(30):  # 30 execuções
        t = medir_buscar(banco_10k, "termo comum")
        tempos.append(t)
    p95 = statistics.quantiles(tempos, n=20)[18]  # p95
    assert p95 < 0.050  # 50 ms
```

**Execução:**
- **Suíte padrão** (`pytest -q`, local e CI): os testes de desempenho ficam **fora** para não
  ficarem frágeis por hardware. Sem mexer em `pyproject.toml`: pulam (skip com motivo) se
  `PROMETEU_DESEMPENHO=1` não estiver definida. Registrar o marcador no `pyproject.toml` é P14.
- **Local, sob demanda**: `PROMETEU_DESEMPENHO=1 pytest -q tests/desempenho` mede de verdade
  (30 repetições, p95) e compara com as metas absolutas da tabela 8.1.
- **CI (proposta P14)**: job separado e não bloqueante que mede e compara com
  `tests/desempenho/baseline.json`, acusando regressão > 15%. O CI sempre mede.

**Justificativa:**
- Hardware de CI varia; tempo absoluto é frágil.
- Regressão relativa detecta degradação real sem falsos positivos por ruído.
- A suíte padrão continua rápida porque não mede desempenho.
- Baseline atualizado manualmente pelo desenvolvedor quando a mudança é intencional (ex.: nova regra que torna consulta mais cara).

---

## 9. Matriz de Plataformas

| Teste / Recurso | Windows | Linux (Ubuntu) | macOS |
|-----------------|---------|----------------|-------|
| **Unitários puros** | ✅ | ✅ | ✅ |
| **Indexador (WAL, trava arquivo)** | ✅ `msvcrt.locking` | ✅ `fcntl.flock` | ✅ `fcntl.flock` |
| **Junção Windows (reparse point)** | ✅ (teste `test_seg_links_simbolicos.py`) | N/A | N/A |
| **FIFO / `os.mkfifo`** | ❌ (skip: "não existe") | ✅ | ✅ |
| **`flock` / `msvcrt.locking`** | ✅ `msvcrt.locking` | ✅ `fcntl.flock` | ✅ `fcntl.flock` |
| **Caminho longo (> 260)** | ✅ (teste `VAULT_PATH_TOO_LONG`) | ✅ | ✅ |
| **Hardlink (`os.link`)** | ✅ NTFS | ✅ | ✅ |
| **MCP stdio (cliente real)** | ✅ | ✅ | ✅ |
| **Servidor web (loopback)** | ✅ | ✅ | ✅ |
| **Playwright (E2E)** | ✅ (dev) | ✅ (dev) | ✅ (dev) |
| **Vitest + Testing Library** | ✅ | ✅ | ✅ |

### 9.1 Testes que Exigem Recurso do SO e Como Pulam

| Teste | Recurso | Skip no Windows? | Motivo |
|-------|---------|------------------|--------|
| `test_snapshot_pins_open_inode_and_hashes_content` | `os.rename` com arquivo aberto | Sim | Windows não renomeia aberto sem `FILE_SHARE_DELETE` |
| `test_global_deadline_is_effective_and_restores_handler` | `SIGALRM`/`setitimer` | Sim | Não existe no Windows |
| `test_fifo_is_rejected_without_blocking` | `os.mkfifo` | Sim | Não existe no Windows |
| `test_memory_limit_is_supervised` | Job Object memória | Sim (parcial) | Job Object recusa 1 byte → `SUPERVISION_UNAVAILABLE` |
| `test_seg_links_simbolicos.py` | Junção Windows | **Não** (roda só no Windows) | Cria junção via `ctypes`/`subprocess`; skip em Linux/macOS |

No `conftest.py`: dicionário `POSIX_ONLY` com `nodeid` → motivo; `pytest_collection_modifyitems` aplica `skip` no Windows.

### 9.2 Comandos de Verificação Local

**Windows (bash/MSYS no clone):**
```bash
export PYTHONUTF8=1
py=./.venv-win/Scripts/python.exe
$py -m ruff format . && $py -m ruff check . && $py -m ruff format --check . && $py -m mypy src/prometeu && $py -m pytest -q
```
Base: 1398 passam, 30 pulados.

**Linux (WSL, cópia em `~/prometeu`, **nunca** em `/mnt/c`):**
```bash
wsl -d Ubuntu -- bash -lc "
  rsync -a --delete --exclude .git --exclude '.venv*' --exclude __pycache__
  /mnt/c/Users/Atlas/r_code/prometeu/ ~/prometeu/
  cd ~/prometeu
  .venv/bin/python -m ruff check .
  .venv/bin/python -m mypy src/prometeu
  .venv/bin/python -m pytest -q
"
```
Base: 1414 passam, 15 pulados.

### 9.3 CI (GitHub Actions)

- Hoje (`.github/workflows/ci.yml`): matriz `ubuntu-latest`, `macos-latest`, `windows-latest` ×
  Python 3.11–3.13 em todo push e PR, mais um job macOS próprio. Isso continua.
- O gate H acrescenta um job com o extra `[mcp]` nos três sistemas (H10); o gate I acrescenta o
  job Node (lint, typecheck, test, build — I14).
- Cache e artefatos novos no CI são mudança de infraestrutura: só como proposta.

---

## 10. Testes de Segurança (`tests/security/`)

### 10.1 Mapeamento T1–T21 → Arquivo

| Ameaça | Arquivo de Teste | Status Hoje (Gate F) |
|--------|------------------|----------------------|
| T1 — Caminho (`..`, absoluto, unidade, reservado) | `test_seg_caminhos.py` | ✅ Passa (já implementado no gate F) |
| T2 — Link simbólico / junção Windows | `test_seg_links_simbolicos.py` | ✅ Passa (junção criada no CI Windows) |
| T3 — ZIP/XML hostil (upload/MCP) | `test_seg_upload_hostil.py` | ✅ Passa (reusa fixtures do gate F) |
| T4 — SQL injection no índice | `test_seg_sql_injecao.py` | ❌ `xfail(strict=True, reason="gate G: G9 store usa parâmetros ?")` |
| T5 — Sintaxe FTS5 no `MATCH` | `test_seg_fts_consulta.py` | ❌ `xfail(strict=True, reason="gate G: G12 consultas compilador próprio")` |
| T6 — Prompt injection → IA | `test_seg_mcp_injecao.py` | ❌ `xfail(strict=True, reason="gate H: H2/H3 ferramentas só leitura")` |
| T7 — IA escrevendo no vault | `test_seg_mcp_somente_leitura.py` | ❌ `xfail(strict=True, reason="gate H: H6 readOnlyHint + mode=ro")` |
| T8 — Acesso servidor web por outro processo/usuário | `test_seg_web_token.py` | ❌ `xfail(strict=True, reason="gate I: I5 token + hmac.compare_digest")` |
| T9 — DNS rebinding | `test_seg_web_host.py` | ❌ `xfail(strict=True, reason="gate I: I5 checagem Host exata")` |
| T10 — CSRF | `test_seg_web_csrf.py` | ❌ `xfail(strict=True, reason="gate I: I5 cabeçalho próprio + sem CORS")` |
| T11 — Upload gigante/lento | `test_seg_web_upload.py` | ❌ `xfail(strict=True, reason="gate I: I7 413 antes de ler, 411, teto real")` |
| T12 — XSS no Markdown | `test_seg_web_csp.py` + Vitest (`tests/fixtures/xss/`) | ❌ `xfail(strict=True, reason="gate I: I9 sanitização + CSP")` |
| T13 — Grafo grande, consulta cara | `test_seg_limites_consulta.py` | ❌ `xfail(strict=True, reason="gate G: G12 tetos limites.py + progress_handler")` |
| T14 — Acesso à rede | `test_seg_sem_rede.py` | ❌ `xfail(strict=True, reason="gate G/H/I: fixture troca socket.connect/getaddrinfo")` |
| T15 — Corrida indexador × ingestão | `test_seg_corrida_indice.py` | ❌ `xfail(strict=True, reason="gate G: G10 trava SO + fstat antes/depois")` |
| T16 — Indexador sobrescreve nota usuário | `test_seg_notas_entidade.py` | ❌ `xfail(strict=True, reason="gate G: G11 proteção por hash + pastas disjuntas")` |
| T17 — Texto de documento em log | `test_seg_logs_sem_texto.py` | ❌ `xfail(strict=True, reason="gate G/H/I: canário no corpus não aparece")` |
| T18 — Índice SQLite trocado por terceiro | `test_seg_indice_hostil.py` | ❌ `xfail(strict=True, reason="gate G: G9 trusted_schema=OFF + quick_check")` |
| T19 — ReDoS / nota gigante | `test_seg_redos_regras.py` | ❌ `xfail(strict=True, reason="gate G: G2/G3-G8 expressões lineares + tetos")` |
| T20 — Cursor adulterado | `test_seg_cursor.py` | ❌ `xfail(strict=True, reason="gate H/I: H3/I6 cursor base64url JSON validado campo a campo")` |
| T21 — Log no stdout corrompe MCP | `test_seg_mcp_stdout.py` | ❌ `xfail(strict=True, reason="gate H: H2 logs só stderr + teste cliente real")` |
| T22 — Travessia/link em `/assets` e `/api/anexo` | `test_seg_web_estaticos.py` | ❌ `xfail(strict=True, reason="gate I: I5 estáticos por tabela fixa, anexo contido")` |
| T23 — Slowloris, conexões, `Transfer-Encoding` | `test_seg_web_conexoes.py` | ❌ `xfail(strict=True, reason="gate I: I5 prazos e limites de conexão")` |

### 10.2 Convenção de Import Tardio

Em **todos** os testes `tests/security/*.py` que importam módulos futuros (graph, mcp, web):

```python
# TOPO DO ARQUIVO — só stdlib e código já existente (gate F)
import pytest
from prometeu.document.contracts import InputError
from prometeu.vault.layout import VaultLayout, check_name

# DENTRO DO TESTE — import tardio
def test_mcp_ingerir_recusa_nome_com_barra(tmp_path):
    from prometeu.mcp.tools.ingestao import validar_nome_ingestao  # import tardio
    ...
```

Isso garante que `pytest --collect-only` **não quebre** se o módulo não existe ainda.

### 10.3 Quem Remove o `xfail`

| Tarefa | Remove `xfail` de |
|--------|-------------------|
| G9 (store) | T4, T18 |
| G12 (consultas) | T5, T13, T20 |
| G10 (indexador) | T15 |
| G11 (entidades) | T16 |
| G2/G3–G8 (regras) | T19 |
| H2/H3 (ferramentas leitura) | T6, T7, T21 |
| I5 (servidor web) | T8, T9, T10 |
| I7 (upload) | T11 |
| I9 (painel Markdown) | T12 |
| G/H/I (todos) | T14, T17 (teste transversal) |

---

## 11. Pendências e Propostas para o Gabriel

> **Decisão do Gabriel (2026-12-14):** P1–P12 **aprovadas** como escritas abaixo e o achado
> A1 (`check_name` aceita `Cc`/`Cf` e Unicode de compatibilidade) aprovado para correção na
> tarefa G0. P13–P15, Q1–Q7, dependências novas (SDK `mcp`, npm) e o kit Figma seguem
> pendentes. Onde o texto diz "proposta", leia "decidido" para P1–P12.

| ID | Proposta | Impacto | Decisão Necessária |
|----|----------|---------|-------------------|
| **P1** | Tabela `sinapses` derivada (peso = ocorrências, intensidade log2 teto 64) | Uma tabela, recálculo por par afetado, coberto por equivalência | Aprovar / Rejeitar / Alternativa (GROUP BY em consulta) |
| **P2** | `RegraGrafo.extrair` devolve `Extracao(nos, arestas, diagnosticos)` | Só assinatura; regras criam entidades com atributos e avisos | Aprovar / Rejeitar / Alternativa (Iterable[Aresta] + canal separado) |
| **P3** | Trechos sem âncora → `b-NNNN` (notas usuário + seção usuário) | IDs de trecho do usuário mudam ao inserir blocos (aceitável) | Aprovar / Rejeitar / Alternativa (só nível documento) |
| **P4** | Reconstrução por mudança de regra ou `prometeu_versao` | Reconstrói a cada atualização (< 5 min em 10⁵) | Aprovar / Rejeitar / Alternativa (reprocessar só arquivos afetados) |
| **P5** | `graph serve` hospeda indexador em thread | `mcp serve` + `graph serve` + `index --watch` juntos funcionam | Aprovar / Rejeitar / Alternativa (usuário roda `index --watch` à parte) |
| **P6** | Trava ocupada no MCP/web → aviso, não fatal | Uso normal: `index --watch` + `mcp serve` juntos | Aprovar / Rejeitar / Alternativa (esperar com prazo) |
| **P7** | Exclusões do vault (`.obsidian/`, `.trash/`, `.git/`, `.prometeu/`, `prometeu/_entrada/`, `prometeu/anexos/`, `.prometeu/ignorar` opcional) | MCP não expõe notas privadas do usuário | Aprovar / Rejeitar / Alternativa (`--somente-prometeu`) |
| **P8** | Nota entidade órfã: nunca apaga; regenera com "Citado em" vazio + aviso | Evita poluir vault; nó some do índice | Aprovar / Rejeitar / Alternativa (apagar se parte gerada confere e usuário vazio) |
| **P9** | Tetos não fixados no design: resposta MCP ≤ 32 KiB, `listar_*` 50 (máx. 100), `vizinhanca` 50, `caminho` 4, `/api/grafo` 2000 (máx. 10000), web ≤ 8 MiB, prazos 2s/5s, BFS ≤ 50k | Necessários para implementação concreta | Aprovar / Ajustar valores |
| **P10** | `linka` = link explícito (wikilink/Markdown); `menciona` = URL nua no texto | Define qual regra gera cada aresta | Aprovar / Rejeitar / Alternativa (tudo `linka`) |
| **P11** | Códigos novos (seção 8 arquitetura): `INDEX_OUTDATED`, `QUERY_TIMEOUT`, `MCP_UNAVAILABLE`, etc. | Precisão nos testes; hoje seriam genéricos | Aprovar / Rejeitar (reaproveitar `INDEX_CORRUPT`/`InputError`) |
| **P12** | Tokenizador FTS5 `unicode61 remove_diacritics 2` (corrige diacríticos compostos) | Exige SQLite ≥ 3.27 (disponível nos 3 sistemas) | Aprovar / Manter 1 |
| **P13** | Cobertura de linhas via `pytest-cov` (dependência nova) | Meta ≥ 90% em graph/mcp/web | Aprovar como dependência `test` opcional |
| **P14** | Baseline de desempenho versionado + tolerância relativa 15% no CI | Evita flakiness por hardware | Aprovar / Ajustar tolerância |
| **P15** | Script AST `tests/support/cobertura_verificavel.py` como gate de "toda função pública + código de erro tem teste" | Verificável sem dependência nova | Aprovar como check de CI |

---

## 12. Checklist de Entrega desta Tarefa

- [x] Arquivo `docs/design/tdd.md` criado (Markdown, LF, ~100 colunas)
- [x] Seção 1: Regras do ciclo TDD (commit com `Test-Failure:`, 130 testes intocados, `xfail` convenção)
- [x] Seção 2: Tabela estratégia por camada (13 linhas, dublês/real/proibido)
- [x] Seção 3: Critérios de aceite G1–G14, H1–H10, I1–I14 (teste que falha primeiro + critério)
- [x] Seção 4: Fixtures sem documento real (vault sintético, corpus anotado formato, armadilhas, XSS, grafos grandes, canário)
- [x] Seção 5: Medidor precisão/cobertura (definições, baseline JSON, regra não-cai, metas ≥98%/≥90%)
- [x] Seção 6: Equivalência incremental==do zero (sequência seed, dump canônico, fora/por quê)
- [x] Seção 7: Metas de cobertura (AST verificável hoje, pytest-cov como proposta)
- [x] Seção 8: Metas de desempenho (tabelas, `@pytest.mark.desempenho`, tolerância relativa 15%)
- [x] Seção 9: Matriz plataformas (Windows/Linux/macOS, recursos SO, comandos locais, CI)
- [x] Seção 10: Testes segurança T1–T21 → arquivo, status gate F, `xfail` convenção import tardio
- [x] Seção 11: Pendências/propostas P1–P15 para Gabriel

---

*Fim do documento.*