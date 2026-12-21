# Roadmap do Prometeu

Porta de entrada curta. O plano detalhado, tarefa por tarefa e com o teste que falha primeiro, está em [`docs/plans/2026-12-14-gates-g-h-i.md`](docs/plans/2026-12-14-gates-g-h-i.md); o design, em [`docs/design/grafo-mcp.md`](docs/design/grafo-mcp.md) e [`docs/design/arquitetura.md`](docs/design/arquitetura.md). Em caso de divergência, valem esses documentos.

## Marcos

| Gate | Escopo | Estado |
|---|---|---|
| A–E | Conversão de PDF textual em EPUB 3 (MVP) | Concluído em 2026-09-11; `v0.1.0` |
| F | Ingestão de PDF, EPUB e DOCX como Markdown com proveniência no vault | Concluído em 2026-12-13; versão 0.2.1 na `main` |
| G | Grafo determinístico: SQLite + FTS5, regras, indexador, consultas, `prometeu index` | Feito no PR #18, aguardando merge: G0–G14 (G0–G10 e G12 já estavam na `main`) |
| H | Servidor MCP somente leitura (stdio) | Concluído em 2026-12-16; na `main` (PR #21) |
| I | Interface web local (`127.0.0.1`), grafo navegável | Concluído em 2026-12-17 na branch `feat/interface-grafo`; aguarda PR e merge |
| J | Universo: tela inicial em céu, mapa do vault para agentes, skills do Obsidian, `prometeu integrar` e subpastas por assunto | J1–J3, J6 e J7 feitos em 2026-12-21 na branch `claude/tender-pascal-r3qxwe`; aguarda PR |

Os gates F, G, H e I fechados formam a versão **0.3.0** (decisão do Gabriel, 2026-12-17; plano, §6). O código já está em 0.3.0; a tag só sai depois do merge na `main`.

## Gate G — grafo

- [x] G0 `check_name` endurecido
- [x] G1 corpus anotado e medidor de precisão
- [x] G2 parser de nota Markdown
- [x] G3 regras de estrutura, links, tags e URLs
- [x] G4–G8 regras de normas, julgados, órgãos, obras e pessoas
- [x] G9 store SQLite + FTS5
- [x] G10 indexação incremental
- [x] G11 notas de entidade
- [x] G12 consultas
- [x] G13 comando `prometeu index`
- [x] G14 fechamento ponta a ponta; CI nos três sistemas nos checks do PR #18 (aguardando)

**Conclusão:** ingestão → índice → consultas sobre arquivos gerados, CI verde em Linux, macOS e Windows, `docs/execution-status.md` atualizado.

## Gate H — MCP

Oito ferramentas somente leitura (`buscar`, `ler_nota`, `vizinhanca`, `caminho`, `listar_entidades`, `listar_tags`, `estatisticas` e `relacionados`, esta pela decisão Q1) e uma de ingestão, `ingerir`, desligada por padrão (só com `--permitir-ingestao`); tetos fixos de resposta, teste com cliente real e instruções para clientes. Dependência nova (SDK `mcp`, extra `[mcp]` travado por hash) já aprovada.

- [x] H0–H10 concluídas

**Conclusão:** CI com o extra `[mcp]` nos três sistemas; nenhum `xfail` de segurança do gate H restante. Cumprida.

## Gate I — interface web

App local servido pelo próprio Prometeu em `127.0.0.1`, com token, sem CORS e sem requisição externa; grafo com sigma.js. Dependências de front aprovadas; licença do kit Figma, orçamento de quadros (Q7) e a identidade visual da interface ainda pendentes (ver [`docs/brand/UI_GUIDELINES.md`](docs/brand/UI_GUIDELINES.md) §4).

- [x] I1–I14 concluídas (kit Figma só como base, sem ativos copiados; 60 fps com 10 mil nós)

**Conclusão:** app completo do wireframe abre em `127.0.0.1` sem nenhuma requisição externa verificada (`test_web_e2e.py` e Playwright); job `web` de front no CI; zero `xfail` do gate I. Cumprida localmente; o CI hospedado roda no PR.

## Gate J — Universo e integração

Design em [`docs/design/universo.md`](docs/design/universo.md).

- [x] J1 mapa do vault (`mapa` no MCP, `/api/mapa`, pasta por nó)
- [x] J2 skills do Obsidian e do Prometeu, `prometeu integrar`
- [x] J3 tela inicial Universo e identidade escura
- [ ] J4 smoke test manual no Obsidian e nos clientes MCP; CI hospedado
- [ ] J5 (proposta) `.base` e `.canvas` gerados do mapa
- [x] J6 subpastas por assunto na ingestão e `prometeu organizar`
- [x] J7 `prometeu assuntos sugerir`: áreas tiradas das tags, pastas e normas do vault
- [ ] J8 aplicativo do Windows instalável (código e workflow feitos; falta conferir o instalador numa máquina Windows)
- [x] J9 Conectar com IA em um clique (Claude Code, Claude Desktop, Codex, Hermes) e skills em um clique
- [x] J10 Procurar atualizações (única consulta à internet, só no clique)
- [x] J11 cabeçalho com painéis sobre o cosmos; envio em ícone com dica
- [x] J12 vista Neural (cérebro de pontos) e arrastar com mola; versão 0.3.1

## Fora do escopo

OCR, notas de rodapé e layouts multicoluna no `convert`; embeddings e LLM no núcleo; qualquer envio de documento para fora da máquina.
