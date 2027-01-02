# Roadmap do Prometeu

Porta de entrada curta. O plano detalhado, tarefa por tarefa e com o teste que falha primeiro, está em [`docs/plans/2026-12-14-gates-g-h-i.md`](docs/plans/2026-12-14-gates-g-h-i.md); o design, em [`docs/design/grafo-mcp.md`](docs/design/grafo-mcp.md) e [`docs/design/arquitetura.md`](docs/design/arquitetura.md). Em caso de divergência, valem esses documentos.

## Marcos

| Gate | Escopo | Estado |
|---|---|---|
| A–E | Conversão de PDF textual em EPUB 3 (MVP) | Concluído em 2026-09-11; `v0.1.0` |
| F | Ingestão de PDF, EPUB e DOCX como Markdown com proveniência no vault | Concluído em 2026-12-13; versão 0.2.1 na `main` |
| G | Grafo determinístico: SQLite + FTS5, regras, indexador, consultas, `prometeu index` | Concluído; na `main` (PR #18) |
| H | Servidor MCP somente leitura (stdio) | Concluído em 2026-12-16; na `main` (PR #21) |
| I | Interface web local (`127.0.0.1`), grafo navegável | Concluído em 2026-12-17; na `main` (PR #23); `v0.3.0` |
| J | Universo: tela inicial em céu, mapa do vault para agentes, skills do Obsidian, `prometeu integrar`, subpastas por assunto e aplicativo do Windows | Na `main` (PRs #25 e #26); faltam a conferência nos clientes MCP (J4) e a proposta J5 |

Os gates F, G, H e I formam a versão **0.3.0** (`v0.3.0`, 2026-12-17). O gate J saiu na 0.3.1, sem release própria; a **0.3.3** é a primeira release com ele e com o instalador do Windows.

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
- [x] G14 fechamento ponta a ponta; CI nos três sistemas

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
- [ ] J4 conferência manual: Obsidian feita pelo mantenedor (informada em 2026-12-22); falta nos clientes MCP
- [ ] J5 (proposta) `.base` e `.canvas` gerados do mapa
- [x] J6 subpastas por assunto na ingestão e `prometeu organizar`
- [x] J7 `prometeu assuntos sugerir`: áreas tiradas das tags, pastas e normas do vault
- [x] J8 aplicativo do Windows instalável, conferido pelo mantenedor numa máquina Windows (informado em 2026-12-22)
- [x] J9 Conectar com IA em um clique (Claude Code, Claude Desktop, Codex, Hermes) e skills em um clique
- [x] J10 Procurar atualizações (consulta à internet só no clique)
- [x] J11 cabeçalho com painéis sobre o cosmos; envio em ícone com dica
- [x] J12 vista Neural (cérebro de pontos) e arrastar com mola; versão 0.3.1

## Versão 0.3.3

- [x] Release publicada por workflow, com o instalador do Windows e o SHA-256
- [x] CI sem run duplicado e com menos jobs de macOS
- [x] Envio de vários arquivos, com o andamento de cada um
- [x] Atualizar agora: o aplicativo do Windows baixa, confere e instala a versão nova num clique
- [x] Interface em vidro com dock de ícones e esfera de Dyson de anéis no centro do cosmos
- [x] Ingestão automática do que cair em `prometeu/_entrada/`, desligada por padrão

## Versão 0.3.4

- [x] Leitor de notas em tela cheia, com a formatação do arquivo, sumário e links entre notas
- [x] Ícone novo (busto), de fundo transparente, no aplicativo, no instalador e no site
- [x] Site do projeto no GitHub Pages

## Versão 0.3.5

- [x] Notas de texto e canvas escritos no próprio Prometeu, sempre em Markdown
- [x] Vista Árvore, zoom por botões e aviso de carregando
- [x] Mudar de vault no aplicativo do Windows, sem janelas de terminal
- [x] PDF: parágrafos e hífens refeitos melhor; aviso de notas e de colunas
- [x] EPUB: frações, expoentes, versos e notas de rodapé

## Versão 0.3.6

- [x] Grafo detalhado em forma de rede ou de árvore
- [x] PDF: aviso de tabelas e de idioma; limite de páginas conferido antes da leitura

## Versão 0.4.0

- [x] Aplicativo para Linux em `.deb`: Ubuntu 22.04, Ubuntu 24.04 e Debian 12 ([plano](docs/plans/2026-12-24-linux-e-loja.md))
- [x] Menu lateral com nomes, páginas próprias e botões com texto, no lugar da dock de ícones
- [x] Conectar ao Acetes e transformar as coletas dele em notas
- [x] Markdown em Enviar documentos e na pasta de entrada

## Depois da 0.4.0

- [ ] Conferir o aplicativo do Linux num computador de verdade: GNOME ou KDE, placa de vídeo e um cliente de IA
- [ ] Versão para a Microsoft Store (etapa 2 do [plano](docs/plans/2026-12-24-linux-e-loja.md); [medida como viável](docs/design/msix.md))
- [ ] (proposta) Receber do Acetes sozinho, quando uma coleta termina
- [ ] Aplicativo para iPhone: feito e testado no simulador; falta conferir no aparelho e publicar
- [ ] Aplicativo para Android
- [ ] (proposta) `.canvas` e `.base` do Obsidian gerados a partir do mapa
- [ ] (proposta) OCR local e opcional para PDF digitalizado

## Fora do escopo

OCR, notas de rodapé e layouts multicoluna no `convert`; embeddings e LLM no núcleo; qualquer envio de documento para fora da máquina.
