# Roadmap do Prometeu

Porta de entrada curta. O plano detalhado, tarefa por tarefa e com o teste que falha primeiro, está em [`docs/plans/2026-12-14-gates-g-h-i.md`](docs/plans/2026-12-14-gates-g-h-i.md); o design, em [`docs/design/grafo-mcp.md`](docs/design/grafo-mcp.md) e [`docs/design/arquitetura.md`](docs/design/arquitetura.md). Em caso de divergência, valem esses documentos.

## Marcos

| Gate | Escopo | Estado |
|---|---|---|
| A–E | Conversão de PDF textual em EPUB 3 (MVP) | Concluído em 2026-09-11; `v0.1.0` |
| F | Ingestão de PDF, EPUB e DOCX como Markdown com proveniência no vault | Concluído em 2026-12-13; versão 0.2.1 na `main` |
| G | Grafo determinístico: SQLite + FTS5, regras, indexador, consultas, `prometeu index` | Em andamento (parte na `main`, parte na `feat/grafo-sinapses`) |
| H | Servidor MCP somente leitura (stdio) | Planejado; começa depois do G |
| I | Interface web local (`127.0.0.1`), grafo navegável | Planejado; começa depois do G, pode andar junto com o H |

Os gates G, H e I fechados, integrados na `main`, formam a versão 0.3.0 (plano, §6).

## Gate G — grafo

- [x] G0 `check_name` endurecido
- [x] G1 corpus anotado e medidor de precisão
- [x] G2 parser de nota Markdown
- [x] G3 regras de estrutura, links, tags e URLs
- [ ] G4–G8 regras de normas, julgados, órgãos, obras e pessoas (feitas na `feat/grafo-sinapses`, sem merge)
- [x] G9 store SQLite + FTS5
- [ ] G10 indexação incremental (feita na `feat/grafo-sinapses`, sem merge)
- [ ] G11 notas de entidade
- [ ] G12 consultas (feitas na `feat/grafo-sinapses`, sem merge)
- [ ] G13 comando `prometeu index`
- [ ] G14 fechamento ponta a ponta, CI nos três sistemas

**Conclusão:** ingestão → índice → consultas sobre arquivos gerados, CI verde em Linux, macOS e Windows, `docs/execution-status.md` atualizado.

## Gate H — MCP

Sete ferramentas somente leitura (`buscar`, `ler_nota`, `vizinhanca`, `caminho`, `listar_entidades`, `listar_tags` e `relacionados`) e uma de ingestão, `ingerir`, desligada por padrão (só com `--permitir-ingestao`); tetos fixos de resposta, teste com cliente real e instruções para clientes. Dependência nova (SDK `mcp`, extra `[mcp]` travado por hash) já aprovada.

**Conclusão:** CI com o extra `[mcp]` nos três sistemas; nenhum `xfail` de segurança do gate H restante.

## Gate I — interface web

App local servido pelo próprio Prometeu em `127.0.0.1`, com token, sem CORS e sem requisição externa; grafo com sigma.js. Dependências de front aprovadas; licença do kit Figma, orçamento de quadros (Q7) e a identidade visual da interface ainda pendentes (ver [`docs/brand/UI_GUIDELINES.md`](docs/brand/UI_GUIDELINES.md) §4).

**Conclusão:** app completo do wireframe abre em `127.0.0.1` sem nenhuma requisição externa verificada; CI de front verde.

## Fora do escopo

OCR, notas de rodapé e layouts multicoluna no `convert`; embeddings e LLM no núcleo; qualquer envio de documento para fora da máquina.
