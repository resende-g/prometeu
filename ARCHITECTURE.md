# Arquitetura do Prometeu

Porta de entrada curta. Os documentos que decidem são:

- [`docs/design/grafo-mcp.md`](docs/design/grafo-mcp.md): design aprovado do motor local de conhecimento (decisões D1–D12, ontologia, formato do vault). **Prevalece** em caso de conflito.
- [`docs/design/arquitetura.md`](docs/design/arquitetura.md): como construir os gates G, H e I (camadas, contratos, esquema SQLite, ameaças); propostas P1–P12 e questões Q1–Q6 aprovadas em 2026-12-14.
- [`docs/architecture.md`](docs/architecture.md): contratos do caminho `convert` (PDF → EPUB), da primeira fatia.
- [`docs/guia-de-manutencao.md`](docs/guia-de-manutencao.md): mapa do repositório e receitas de manutenção.

<p align="center">
  <img src="docs/brand/assets/readme-arquitetura.svg" alt="Arquitetura do Prometeu: PDF, EPUB e DOCX passam por um worker supervisionado sem rede, viram Markdown com proveniência no vault do Obsidian e alimentam um grafo determinístico em SQLite com FTS5; MCP somente leitura e interface web local são planejados; tudo dentro da máquina do usuário" width="100%">
</p>

## Fluxo

1. **Entrada.** PDF, EPUB e DOCX são tratados como não confiáveis: são dado, nunca código.
2. **Worker supervisionado.** Toda leitura roda em `python -P -m prometeu.worker`, com ambiente limpo, sem rede e com limites (recursos POSIX no Linux e no macOS; Job Objects no Windows). A resposta volta como JSON com teto de bytes, nunca por pickle.
3. **Markdown no vault.** Uma nota por documento em `prometeu/documentos/` do vault do Obsidian, com frontmatter de proveniência (hash, formato, origem), âncoras `^p-…` por parágrafo e uma linha-sentinela que protege o texto do usuário. Publicação atômica; nota editada à mão não é sobrescrita sem `--force`, e com `--force` vai antes para `.prometeu/backup/`.
4. **Grafo determinístico** (gate G, concluído no PR #18, aguardando merge: regras, store, indexador, consultas, notas de entidade e o comando `prometeu index`). O Markdown é a fonte da verdade; o índice `.prometeu/indice.sqlite` (SQLite + FTS5) é derivado e pode ser reconstruído. Regras sem LLM e sem embeddings extraem documentos, seções, trechos, normas, julgados, órgãos, obras, pessoas, links, tags e URLs; cada ligação é uma sinapse com peso e ocorrências rastreáveis até o arquivo e a posição.
5. **MCP somente leitura** (gate H, planejado). Consultas ao grafo para clientes de IA, por stdio.
6. **Interface web local** (gate I, planejada). Grafo navegável em `127.0.0.1`, com token.

O caminho antigo `prometeu convert` (PDF textual → EPUB 3) continua existindo à parte, com os contratos de [`docs/architecture.md`](docs/architecture.md).

## Camadas

| Pacote | Papel | Estado |
|---|---|---|
| `document/` | Modelo, contratos e registro de códigos de erro | Existe |
| `supervision/` | Supervisores POSIX e Windows | Existe |
| `extraction/`, `structure/`, `cleaning/`, `conversion/` | Leitura de documentos hostis (só dentro do worker) | Existe |
| `markdown/`, `vault/` | Exportação, validação e publicação das notas | Existe |
| `epub/`, `validation/` | Caminho `convert` | Existe |
| `graph/` | Parser de nota, regras, store, indexador, consultas e notas de entidade | Concluído no gate G (PR #18, aguardando merge) |
| `mcp/` | Servidor MCP | Planejado |
| `web/` | Servidor local e app | Planejado |
| `application/`, `cli/` | Casos de uso e linha de comando | Existe; `index` no gate G (PR #18); ganha `mcp serve` e `graph serve` nos gates seguintes |

Regras de dependência (testadas em `tests/unit/test_camadas.py`): `document` não importa nada do Prometeu; `graph` lê Markdown e nunca importa os leitores de documentos hostis; `mcp` e `web` só falam com o grafo por `graph.consultas`.

## Fronteira

Nada sai da máquina: sem rede, sem telemetria, sem conta, sem download durante a execução. O Prometeu escreve só em `prometeu/` e `.prometeu/` do vault e lê o resto. Um cliente de IA conectado ao futuro MCP decide, por conta própria, o que envia ao provedor dele. Ameaças e limites: [SECURITY.md](SECURITY.md) e [`docs/design/arquitetura.md`](docs/design/arquitetura.md) §6.

O d-BMO usa o Prometeu como submódulo `stomach/prometeu` ([BMO Knowledge](https://github.com/resende-g/d-BMO/tree/main/stomach)), só para leitura.
