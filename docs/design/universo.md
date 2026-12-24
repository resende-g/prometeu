# Gate J — Universo: céu do conhecimento, mapa para agentes e integração

**Data:** 2026-12-21. **Origem:** pedido do Gabriel: interface semelhante à referência em vídeo (tema de céu do Obsidian, com as notas como estrelas), sem copiar o Obsidian; incorporar as skills de [obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills); o Prometeu como complemento do Obsidian, do Hermes, do Claude e do que mais houver na máquina; e um caminho mapeado para o agente conectado por MCP achar as notas mais rápido do que só com o Obsidian.

## 1. O que o gate entrega

| Tarefa | Entrega | Onde |
|---|---|---|
| J1 | Mapa do vault: pastas, documentos centrais com caminho, entidades e tags de topo; ferramenta MCP `mapa`; `/api/mapa`; pasta de cada nó no subgrafo | `graph/consultas.py`, `mcp/tools/mapa.py`, `web/api.py` |
| J2 | Skills do Obsidian (MIT) e skill do Prometeu empacotadas; `prometeu integrar` detecta Obsidian, Claude Code, Claude Desktop, Hermes, Codex e `~/.agents` e instala as skills | `skills/`, `application/integracao.py`, `cli/integrar.py` |
| J3 | Tela inicial Universo e identidade escura na interface toda | `web/frontend/src/components/Universo.tsx`, `src/universo/` |

## 2. A rota mapeada (J1)

Só com o Obsidian, um agente precisa listar pastas, abrir notas e seguir links para se orientar, e cada passo custa uma chamada e contexto. O Prometeu já mantém o índice SQLite (`.prometeu/indice.sqlite`, com FTS5 e sinapses); o `mapa` transforma isso numa primeira resposta pequena (teto de 32 KiB):

- `pastas`: cada pasta com o número de notas (até 60, mais `total_pastas`);
- `documentos_centrais`: os documentos com mais ligações, com `caminho` do arquivo, prontos para abrir sem busca (12 por padrão, até 40);
- `entidades_centrais`: até 10 por tipo (normas, julgados, órgãos, obras, pessoas, URLs);
- `tags`: as 15 mais usadas;
- `roteiro`: qual ferramenta usar depois (`buscar` → `vizinhanca` → `caminho` → `ler_nota`).

A skill `prometeu` (J2) diz ao agente para chamar `mapa` antes de qualquer varredura. Nada muda no esquema do índice: o mapa é SQL literal com parâmetros sobre as tabelas que já existem.

## 3. Integração (J2)

- **Detecção sem rede e sem executar nada:** pastas de configuração (`~/.claude`, `~/.hermes`, `~/.codex`, `~/.agents`, a do Claude Desktop) e executáveis no `PATH`; o `obsidian.json` do Obsidian é só lido, com teto de 1 MiB, para saber se o vault está registrado.
- **Skills:** copiadas para `<pasta de skills do agente>/<nome>/` com o marcador `.prometeu-skill`. Skill com o mesmo nome sem o marcador (por exemplo, o plugin oficial do Obsidian já instalado) é mantida intacta. A cópia vai para um temporário ao lado e troca de uma vez.
- **MCP:** a configuração de cada cliente **não** é editada; o comando ou trecho é impresso (os mesmos do README).
- **Skills do Obsidian incorporadas:** `obsidian-markdown`, `obsidian-bases`, `json-canvas`, `obsidian-cli` e `defuddle`, sem alteração, do commit `43d0e1f` (licença MIT em `src/prometeu/skills/obsidian/LICENSE`, atribuição em `NOTICE`). `obsidian-headless` e `knap` ficaram de fora: sincronização em nuvem e geração de modelos não são do escopo local do Prometeu.

## 4. Universo (J3)

Inspirado na referência, sem copiá-la:

| Referência | Universo |
|---|---|
| Nebulosa roxa | Fumaça e brasa na paleta do Prometeu (`--ceu-fumaca`, `--ceu-brasa`) |
| Globo aramado no centro | Estrela dentro de uma esfera de Dyson de anéis (`universo/dyson.ts`): quinze anéis de placas que giram, abrem e voltam a se encaixar; no começo era uma esfera armilar |
| Anéis de estrelas | Órbitas por tipo de nota ou por pasta do vault, com poeira decorativa |
| Linhas brancas ao passar o mouse | Feixes de fogo do nó em foco para cada vizinho |
| "Every note a node. Every link a line." | "Cada nota, uma estrela. Cada ligação, um feixe." |

Decisões:

- **Posição determinística:** o ângulo de cada estrela vem do hash FNV-1a do id; a mesma nota fica sempre no mesmo lugar. Nebulosa e poeira usam semente fixa.
- **Sem dependência nova:** canvas 2D; a geometria é pura (`universo/cena.ts`) e testada; o desenho está em `universo/desenho.ts`.
- **Estado verdadeiro:** "Ao vivo" só quando o servidor roda com `--watch`; senão "Índice parado". Resultado parcial do `/api/grafo` é dito no rodapé.
- **Acessibilidade:** o canvas tem descrição; busca, lista de órbitas, cartão, painel e ajustes são HTML; `/` foca a busca, Esc limpa; `prefers-reduced-motion` para o giro e o pulso; nomes sobrepostos são omitidos no quadro em vez de empilhados.
- **Painel lateral e leitor:** clicar numa estrela abre o painel lateral (tipo, órbita, pasta e ligações); **Ler nota** abre o leitor em tela cheia (`LeitorNota.tsx`), sobre fundo liso, em coluna de 44rem, com sumário a partir de 1.100 px. O texto é o Markdown do arquivo (`GET /api/nota/<id>`), convertido em elementos React por `PainelMarkdown.tsx`, sem HTML e sem biblioteca. Só vira link o que o servidor resolveu; seguir um link troca também a estrela selecionada. Alt+← e Alt+→ voltam e avançam, Esc devolve o foco ao painel. Com o leitor aberto, o céu para de ser desenhado.
- **Imagens das notas:** só as que o Prometeu extraiu (`prometeu/anexos/`), pedidas com o token e desenhadas em canvas, para não abrir `blob:` na CSP. As outras aparecem pelo nome.
- **Identidade escura na interface toda:** a proposta pendente de `docs/brand/UI_GUIDELINES.md` §4 foi aplicada (tokens em `tokens.css`, contraste AA conferido em `tokens.test.ts`). Ver `ui-ux.md` §8.6.

## 5. Subpastas por assunto (J6)

Pedido do Gabriel depois da primeira entrega: organizar os documentos ingeridos por assunto.

- **Determinístico, sem LLM nem embeddings** (`application/assuntos.py`): cada citação de uma norma da área vale 3 pontos (até 10 citações por norma), pelo mesmo extrator do grafo, então `CDC` e `Lei 8.078/1990` contam igual; cada palavra-chave da área vale 1 (até 5 por palavra, sem acento e sem caixa, palavra inteira). Vence a maior pontuação a partir de 4; empate fica com a área que vem antes. Sem assunto, a nota fica em `prometeu/documentos/`.
- **18 áreas embutidas** do direito brasileiro (consumidor, locação, proteção de dados, trabalho, penal, processo penal, tributário, licitações, improbidade, servidor público, recuperação e falência, previdência, infância e juventude, ambiental, família e sucessões, processo civil, civil, constitucional). O usuário cria ou amplia áreas em `.prometeu/assuntos.toml` (ou troca todas com `substituir = true`); arquivo inválido, link ou com mais de 64 KiB vira o aviso `SUBJECT_RULES_INVALID` e valem as embutidas.
- **Onde a nota mora não muda sozinha:** `VaultLayout.find_document` acha a nota existente em `documentos/` ou numa subpasta (link e junção ignorados) e a publicação vai para lá; o assunto só decide o lugar da nota nova. Assim, se o usuário move uma nota de pasta, a reingestão respeita.
- **Publicação:** a subpasta passa pelas mesmas regras de nome e de caminho das demais pastas e é fixada (`_pinned`) antes da escrita, com as garantias de sempre. Os anexos continuam em `prometeu/anexos/<nota>/`, citados a partir da raiz do vault, então mudar a nota de pasta não quebra as imagens.
- **Notas antigas:** `prometeu organizar` mostra o plano; com `--aplicar`, liga a nota no destino e só depois a remove da origem, nunca sobrescreve, e mexe só em notas de documento geradas pelo Prometeu e soltas em `documentos/`.
- A tela Universo, agrupada por pasta, passa a mostrar uma órbita por assunto.

## 6. Sugestão de áreas (J7)

As 18 áreas embutidas são genéricas; o vault de cada um tem os seus assuntos. `prometeu assuntos sugerir` lê o índice (`ConsultasSQLite.perfil`: caminho, normas citadas e tags de cada documento, com teto de 200 mil linhas por lista) e propõe, em TOML comentado:

- uma área por **tag** marcada em 2 ou mais notas e por **pasta do usuário** (fora de `prometeu/` e de pastas ocultas) com 2 ou mais notas; tag e pasta de mesmo nome viram uma área só; nome que não serve de pasta fica de fora;
- em cada área, as **normas** citadas por pelo menos metade das suas notas (e por duas), até 5;
- em comentário, as áreas embutidas que aparecem no vault, as que não aparecem (para quem quiser `substituir = true`) e as normas citadas em várias notas que nenhuma área cobre.

O rascunho é determinístico, passa pelo mesmo leitor de regras do `assuntos.toml` (teste) e só é gravado, com `--escrever`, em `.prometeu/assuntos.sugeridos.toml`; o usuário revisa e renomeia. O conteúdo das notas não sai da máquina.

## 7. Painéis, vista Neural, IA em um clique e atualizações (J9–J12, 0.3.1)

Pedido do Gabriel: os botões revelam opções em vez de levar a outra tela; o cosmos continua.

- **Dock** (`components/Navegacao.tsx`, `components/paineis/`; no lugar da barra com os botões Universo e Grafo desde 2026-12-22, a pedido do Gabriel): só ícones, no topo no computador e embaixo no celular. O primeiro alterna Universo e Cérebro e mostra a vista para onde leva; Ajustes do céu, Filtrar notas, Enviar, Conectar com IA e Configurações abrem painéis de vidro por cima do cosmos, um por vez (fecham ao clicar fora ou com Esc). O estado do céu fica em `universo/estado.ts` (armazém para `useSyncExternalStore`, salvo no `localStorage`), compartilhado pelo cosmos e pelos painéis. Só "Grafo detalhado" troca de tela.
- **Enviar**: o ícone de upload, o único em brasa; a descrição (formatos, o que acontece) é a dica no `:hover` e no foco por teclado, ligada por `aria-describedby`. O arquivo é solto no painel; ao terminar, o cosmos busca o grafo e o mapa de novo (`EVENTO_ATUALIZAR`).
- **Vista Neural** ("cérebro" na interface; `universo/neural.ts`): cérebro em 3D de pontos determinísticos (dois hemisférios com o lado de dentro achatado e a fissura entre eles, giros como cristas onde a poeira se junta, cerebelo com lâminas, tronco). Cada órbita ocupa um lobo (frontal, parietal, temporal, occipital, cerebelo; da sexta em diante, os mesmos lobos deslocados), nos dois hemisférios; gira devagar em perspectiva.
- **Arrastar com mola** (`universo/mola.ts`): segurar uma nota a desloca na tela; ao soltar, uma mola amortecida a leva de volta em menos de 1,5 s; com uma nota segurada o céu para de girar. Vale nas duas vistas; soltar sem mover conta como clique.
- **Conectar com IA** e **Procurar atualizações**: ver `SECURITY.md` ("Gate J: escrita fora do vault e rede, só por clique").
- **Ícones**: folha fornecida pelo Gabriel (`docs/brand/fonte/icones.svg`), extraída por `web/frontend/scripts/extrair-icones.mjs`; os das duas vistas (universo e cérebro), que a folha não tem, foram desenhados no mesmo traço em `components/iconesProprios.ts`.

## 8. Árvore, zoom, notas e canvas (J13–J16)

Pedido do Gabriel em 2026-12-22.

- **Árvore** (`universo/arvore.ts`, desenho em `pintarQuadroArvore`): terceira vista, sobre a mesma cena. A raiz do vault é o caule; cada pasta, um galho que nasce do galho da pasta de cima; cada nota, uma folha na ponta de um raminho. Pasta que só contém outra pasta se junta a ela. A grossura do galho segue o número de notas. Nó sem arquivo (tag, lei só citada) é folha no chão. A posição vem do hash do caminho, como nas outras vistas: a mesma pasta fica sempre no mesmo lugar.
- **Árvore no grafo detalhado** (`grafo/arvore.ts`): plana, no sigma, com a busca e os filtros da rede. Cada pasta recebe uma fatia da copa conforme o que tem dentro, e as folhas ocupam fileiras na fatia da sua pasta, sem se sobrepor. As ligações só aparecem na nota em foco. Abre nesta forma quando o cosmos está na vista Árvore.
- **Zoom** (`universo/camera.ts`): de 50% a 800%, por botões, roda, teclado e pinça do touchpad. O ponto sob o mouse fica parado; a câmera nunca deixa o cosmos sair inteiro da tela; trocar de vista volta a 100%.
- **Nota de texto** (`src/editor/`): ProseMirror com um esquema que só tem o que o Markdown tem, e leitor e escritor próprios (`markdown.ts`). Ao gravar, o texto é relido e comparado; o trecho que não voltaria igual é escapado. O que o esquema não representa (HTML, avisos, tabelas com alinhamento) vira um bloco de texto cru, editável e gravado como está.
- **Canvas** (`src/desenho/`): sem dependência nova. O pacote do Excalidraw pediria estilos embutidos, que a CSP proíbe, e traria megabytes; o formato dos elementos é o dele, e o desenho é nosso. A nota guarda a cena num bloco ` ```excalidraw `, seguido dos textos e das ligações em Markdown, que é o que o índice lê; o JSON não é indexado. Tipos que o editor não conhece são preservados. Bloco danificado não é aberto nem sobrescrito.
- **Salvar**: 1,5 s depois da última mudança, em `Ctrl+S` e ao fechar. A nota nova só vira arquivo quando tem título ou é salva.
- **Aviso de carregando** (`IndicadorAtividade.tsx`): conta os pedidos em andamento em `api/cliente.ts` e aparece depois de 250 ms. Consultas de fundo são marcadas `silenciosa`. Com menos movimento, o sinal pulsa em vez de girar.

## 9. Fora deste gate
- Gerar `.base` e `.canvas` no vault a partir do mapa (as skills já ensinam o agente a fazê-lo).
- Modo "cérebro" 3D da referência.
- Smoke test manual no Obsidian e CI hospedado deste gate.
