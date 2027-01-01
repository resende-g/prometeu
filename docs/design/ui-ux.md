# Prometeu — especificação de UX e UI do app de grafo

Data: 2026-12-14. Status: **rascunho para revisão**.
Branch: `plan/arquitetura-tdd`.
Este documento **não altera** decisões de `docs/design/grafo-mcp.md`.
Se houver proposta de mudança, ela aparece na seção final "Propostas de mudança (não aprovadas)".

---

## 1. Princípios de UX

| Princípio | O que significa para o usuário |
| --- | --- |
| **Local-first visível** | Nada sai da máquina. A URL inicial é `127.0.0.1:porta/#t=<token>`. O token aparece só no fragmento da primeira carga; depois fica em memória da aba. Não há login, conta, telemetria, cookies nem chamadas de rede. |
| **Conservador** | Se algo pode falhar, a UI recusa com mensagem curta e código estável (ex.: `INPUT_TOO_LARGE`, `INDEX_LOCKED`). Nada é perdido em silêncio. |
| **Proveniência** | Cada nó e aresta mostra a origem (trecho, regra, versão). O painel lateral exibe o Markdown bruto (somente leitura, HTML desligado). |
| **Determinismo** | Mesmo vault, mesmo grafo. Reindexar não muda resultado. |
| **Acessível por padrão** | WCAG 2.2 AA em tudo: contraste, foco visível, leitor de tela, alvo ≥ 24×24 px, nada só por cor. Alternativa tabular ao grafo sempre disponível. |
| **Desempenho honesto** | Com 10⁴ nós: ≥ 30 fps interação. Com 10⁵ nós: degradação declarada (rótulos só no zoom, arestas de peso baixo ocultas, aviso "grafo parcial"). |
| **Reduzir movimento / transparência** | Respeita `prefers-reduced-motion` (sem pulsar) e `prefers-reduced-transparency` (painéis sólidos). Opção em Configurações guarda no `localStorage`. |

---

## 2. Mapa de navegação

```mermaid
flowchart TD
    subgraph App["App web (127.0.0.1)"]
        INI[Início /#/]
        CON[Conhecimento /#/conhecimento]
        UPL[Upload /#/upload]
        IA[Conectar com IA /#/conectar-ia]
        CFG[Configurações /#/configuracoes]
        TER[Termos /#/termos]
    end

    INI -->|clique| CON
    INI -->|clique| UPL
    INI -->|clique| IA
    INI -->|clique| CFG
    INI -->|clique| TER

    CON -->|menu/Escape| INI
    UPL -->|menu/Escape| INI
    IA -->|menu/Escape| INI
    CFG -->|menu/Escape| INI
    TER -->|menu/Escape| INI

    CON -.->|token inválido/ausente| ERR[Erro de autenticação /#/erro]
    UPL -.->|token inválido/ausente| ERR
    IA -.->|token inválido/ausente| ERR
    CFG -.->|token inválido/ausente| ERR
    TER -.->|token inválido/ausente| ERR
```

### Rotas e comportamento com token

| Rota | Página | Token ausente / inválido |
| --- | --- | --- |
| `/#/` | Início | Redireciona para `/#/erro` (tela própria, sem vazar token na UI nem em log). |
| `/#/conhecimento` | Grafo em tela cheia | Igual acima. |
| `/#/upload` | Upload supervisionado | Igual acima. |
| `/#/conectar-ia` | Tutoriais MCP | Igual acima. |
| `/#/configuracoes` | Configurações | Igual acima. |
| `/#/termos` | Termos de uso | Igual acima (pode ser lido sem token se servido estaticamente, mas a navegação do menu exige app autenticado). |

**Tela de erro de autenticação** (`/#/erro`): mensagem "Sessão inválida ou expirada. Reabra o app pelo comando `prometeu graph serve`." Botão "Fechar" fecha a aba (`window.close()`). Sem link para recarregar (o token é de uso único por sessão). O código de erro (`WEB_TOKEN_INVALID`, `WEB_HOST_INVALID`, `WEB_ORIGIN_INVALID`) fica em memória, não na URL.

---

## 3. Telas

Cada tela tem: objetivo, componentes, conteúdo, ações, dados (rota de API do design §11; arquitetura §3.6), ícone do kit (tabela §11 do grafo-mcp), wireframe em texto (ASCII).

### 3.1 Início (`/#/`)

**Objetivo**: Ponto de entrada; mostra o grafo ao fundo (visão geral) e menu de vidro para navegar.

**Componentes**:
- Logo "PROMETEU" (wordmark provisória).
- Menu de vidro (glassmorphism) com 5 itens + rodapé.
- Grafo de fundo (sigma.js, mesma instância da página Conhecimento, mas só leitura, sem painel lateral).
- Rodapé: link GitHub (logo oficial), link portfólio (ícone do Gabriel).

**Conteúdo**:
- Menu: Upload (`Document add`), Conhecimento (`Layers`), Conectar com IA (`Link`), Configurações (`Settings`), Termos (`Lock check`).
- Balão no hover de "Upload": "Formatos aceitos: PDF textual, EPUB reflowable, DOCX — até 50 MiB".
- Grafo ao fundo: nós das últimas ingestões (até 200 nós para performance), arestas com intensidade ≥ 0.3.

**Ações**:
- Clique no item → navega (SPA, history pushState).
- Hover no item → destaca ícone e mostra tooltip.
- Clique no rodapé → abre em nova aba (`target="_blank" rel="noopener"`).

**Dados**: `GET /api/grafo?limite_nos=200&intensidade_min=0.3` (mesma rota da página Conhecimento, parâmetros default).

**Ícone**: `Layers` (conforme kit).

**Wireframe**:

```text
+---------------------------------------------------------------+
|  PROMETEU                                                     |
|                                                               |
|  +-------------------+    Grafo ao fundo (canvas)             |
|  | MENU (vidro)      |    • nós · arestas                     |
|  |  ▸ Upload         |      intensidade ≥ 0.3                 |
|  |  ▸ Conhecimento   |      zoom/pan desligado                |
|  |  ▸ Conectar com IA|                                        |
|  |  ▸ Configurações  |                                        |
|  |  ▸ Termos         |                                        |
|  +-------------------+                                        |
|                                                               |
|  [GitHub] [Portfólio]           (rodapé, links externos)      |
+---------------------------------------------------------------+
```

---

### 3.2 Conhecimento (`/#/conhecimento`)

**Objetivo**: Explorar o grafo sináptico em tela cheia; buscar, filtrar, inspecionar nós e arestas.

**Componentes**:
- Canvas sigma.js (100% viewport).
- Barra superior (vidro): busca FTS (`/` foca), filtros (tipo nó, tipo aresta, tag, intensidade mínima), botões `Eye`/`Hide` (legenda), `Expand` (tela cheia — já está, mas alterna UI chrome).
- Painel lateral direito (vidro, 360 px, recolhível): Markdown do nó em foco (somente leitura, HTML desligado, sanitizado). Cabeçalho: tipo + título + metadados (id, tags, arquivo de origem).
- Legenda flutuante (vidro, canto inferior esquerdo): cores por tipo de nó, formas/ícones, espessura = intensidade.
- Teclado: Tab entre nós visíveis, Enter abre painel, Esc fecha painel, `/` foca busca, setas movem foco no grafo.

**Conteúdo**:
- Nós: todos os tipos (documento, secao, trecho, norma, julgado, orgao, obra, pessoa, tag, url).
- Arestas: todas tipadas (contem, cita, parte_de, linka, autor_de, marcado_com, julgado_por, emitida_por, menciona, exemplar_de).
- Intensidade (0–1) → espessura (1–4 px) e opacidade (0.3–1.0) linear.
- Pulsar suave (2 s, ease-in-out, opacidade 0.6→1.0) nas arestas da vizinhança do nó em foco (1 salto). Respeita `prefers-reduced-motion: reduce` → sem pulsar.
- Hover no nó: destaca vizinhos (opacidade 1.0), esmaece demais (opacidade 0.15), mostra tooltip com título + tipo + tags.
- Clique no nó: abre painel lateral com Markdown (rolável).
- Duplo clique: expande vizinhança (carrega +1 salto via `GET /api/grafo?foco=<id>&saltos=1`, até limite).
- Busca FTS: realce do nó resultado no grafo (borda amarela 3 px, pulso único).
- Filtros combinados (AND): tipo de nó (multi-select), tipo de aresta (multi-select), tag (multi-select), intensidade mínima (slider 0–1).
- "Mostrar/ocultar" (`Eye`/`Hide`): alterna legenda e filtros.

**Ações**:
- Navegar grafo (zoom wheel, pan drag, duplo clique expande).
- Buscar (digita, Enter ou debounce 300 ms → `GET /api/buscar?q=…&filtros=…`).
- Filtrar (mudança imediata → `GET /api/grafo?filtros=…`).
- Abrir/fechar painel lateral.
- Copiar link do nó (botão no painel → copia `#/conhecimento?no=<id>`).

**Dados**:
- Grafo: `GET /api/grafo?tipos=…&tipos_aresta=…&tag=…&intensidade_min=…&limite_nos=…`
- Nó/nota: `GET /api/no/<id>` (texto do índice, em páginas) e `GET /api/nota/<id>` (Markdown do arquivo + metadados, para o leitor).
- Busca: `GET /api/buscar?q=…&tipo=…&tag=…&limite=20&cursor=…`
- Estatísticas: `GET /api/estatisticas` (para contadores no rodapé da legenda).

**Ícone**: `Layers`.

**Wireframe**:

```text
+------------------------------------------------------------------+
| [Busca FTS /]  [Filtros ▼]  [Eye] [Hide]  [Expand]               |
|                                                                  |
|  +----------------------------------------------------------+   |
|  |                                                          |   |
|  |        GRAFO (canvas sigma.js, 100% - painel)            |   |
|  |   ●──┐                                                   |   |
|  |   │  ├─● norma                                           |   |
|  |   │  │                                                   |   |
|  |   ●──┘  ● documento (foco)  ◄── pulsar nas arestas       |   |
|  |          ▲                                                |   |
|  |          │                                                |   |
|  |      [tooltip: título + tipo + tags]                     |   |
|  |                                                          |   |
|  +----------------------------------------------------------+   |
|                                                                  |
|  +-------------------+  Legenda (canto inf. esq., vidro)        |
|  | ● documento  ████ |  ████ intensidade 1.0  ███ intensidade 0.5|
|  | ▲ norma    ███    |  ● documento  ▲ norma  ■ secao …       |
|  | ■ secao    ██     |  [Eye] Mostrar/Ocultar                   |
|  +-------------------+                                          |
+------------------------------------------------------------------+
| Painel lateral (360px, vidro, recolhível)                        |
| +----------------------------------------------------------+     |
| | [×]  NORMA  Lei 13.709/2018, art. 7º                     |     |
| |     id: norma-lei-13709-2018-art-7  tags: [lgpd]         |     |
| |     origem: lgpd-comentada.pdf ^p-0001                   |     |
| | -------------------------------------------------------- |     |
| | # Lei 13.709/2018, art. 7º                               |     |
| |                                                           |     |
| | O tratamento de dados pessoais somente poderá ser...     |     |
| |                                                           |     |
| | [Copiar link] [Fechar]                                    |     |
| +----------------------------------------------------------+     |
+------------------------------------------------------------------+
```

---

### 3.3 Upload (`/#/upload`)

**Objetivo**: Enviar arquivos para ingestão supervisionada, acompanhar status, ver resultado.

**Componentes**:
- Área de dropzone (vidro, borda tracejada, ícone `Document add`): "Arraste ou clique para escolher".
- Balão no hover/entrada: "Formatos aceitos: PDF textual, EPUB reflowable, DOCX — até 50 MiB".
- Lista de arquivos selecionados (antes do envio): nome, tamanho, formato detectado, botão "Remover".
- Botão "Enviar" (desabilitado se lista vazia ou algum > 50 MiB).
- Área de status (por arquivo): `Enviando…` (spinner `Loading`), `Na fila`, `Processando…`, `Publicado` (`Check`), `Recusado` (`Danger` + código).
- Link "Abrir no Obsidian" (após `Publicado`) → copia caminho relativo `prometeu/documentos/…md` para clipboard.
- Botão "Limpar concluídos".

**Conteúdo**:
- Checagem local **antes** do envio: tamanho ≤ 50 MiB, extensão/pdf/epub/docx, assinatura mágica (`%PDF-`, `mimetype` EPUB, `word/document.xml`).
- Envio: **um arquivo por requisição**, `POST /api/upload` com corpo cru `application/octet-stream`, cabeçalho `X-Prometeu-Nome` (só o nome) e `Content-Length`; resposta 202 `{id}`. **Não é multipart.** Vários arquivos = várias requisições em série (a API responde 429 se já houver ingestão em andamento: a UI enfileira localmente).
- Polling: `GET /api/ingestoes/<id>` a cada 2 s até status final (`concluida`, `falhou`). Status intermediários: `na_fila`, `processando`.
- Recusa: mostra código estável (ex.: `INPUT_TOO_LARGE`, `INPUT_FORMAT_UNKNOWN`, `EPUB_DRM`, `WORKER_TIMEOUT`, `VAULT_NOTE_EDITED`).
- **NUNCA** mostra: caminho absoluto do arquivo, texto do documento em notificação, token, vault path.

**Ações**:
- Drag & drop ou clique → abre seletor nativo (`<input type="file" multiple accept=".pdf,.epub,.docx,.md,.markdown">`).
- Enviar → POST + polling.
- Clique em "Recusado" → expande detalhe: código + mensagem curta.
- "Abrir no Obsidian" → `navigator.clipboard.writeText('prometeu/documentos/…')`.

**Dados**:
- Upload: `POST /api/upload` (corpo cru, `X-Prometeu-Nome`, `Content-Length`) → 202 `{id}`.
- Status: `GET /api/ingestoes/<id>` (retorna `{estado: na_fila|processando|concluida|falhou, codigo?, nota?}`).
- Configuração de limite: `GET /api/config` (campo `upload_max_mib`).

**Ícone**: `Document add`.

**Wireframe**:

```text
+---------------------------------------------------------------+
|  UPLOAD                                [Voltar ao Início]     |
|                                                               |
|  +-------------------------------------------------------+   |
|  |  ▼ Arraste arquivos aqui ou clique para escolher      |   |
|  |  [Document add]  PDF • EPUB • DOCX  ≤ 50 MiB          |   |
|  +-------------------------------------------------------+   |
|                                                               |
|  Arquivos selecionados:                                       |
|  +-------------------------------------------------------+   |
|  | lgpd-comentada.pdf    1.8 MiB  PDF  [× Remover]        |   |
|  | artigo-epub.epub      3.2 MiB  EPUB [× Remover]        |   |
|  +-------------------------------------------------------+   |
|                                                               |
|  [Enviar 2 arquivos]                     (desabilitado se 0) |
|                                                               |
|  Status:                                                      |
|  +-------------------------------------------------------+   |
|  | lgpd-comentada.pdf    [Loading] Enviando…             |   |
|  | artigo-epub.epub      [⏳] Na fila (2/2)              |   |
|  +-------------------------------------------------------+   |
|                                                               |
|  [Limpar concluídos]                                          |
+---------------------------------------------------------------+
```

---

### 3.4 Conectar com IA (`/#/conectar-ia`)

**Objetivo**: Mostrar trechos de configuração prontos para cada cliente MCP (Claude Code, Claude Desktop, Codex, Hermes).

**Componentes**:
- Cards por cliente (vidro), cada um com: nome, ícone `Link`, bloco de código copiável (monoespaçado), botão "Copiar".
- Bloco inclui: comando `prometeu mcp serve --vault <caminho>` e JSON de configuração do cliente (ex.: `claude_desktop_config.json`).
- Aviso: "O caminho do vault é o seu Harness Brain (ex.: `C:/Users/…/brain` no Windows, `~/brain` no Linux). Substitua no bloco."
- Link para README do gate H (quando existir).

**Conteúdo**: Texto estático servido pelo front (não chama API). Atualizado no build.

**Ações**: Copiar bloco → clipboard + toast "Copiado".

**Dados**: Nenhum (estático).

**Ícone**: `Link`.

**Wireframe**:

```text
+---------------------------------------------------------------+
|  CONECTAR COM IA                          [Voltar ao Início]  |
|                                                               |
|  ⚠ Substitua <CAMINHO_VAULT> pelo seu Harness Brain.         |
|                                                               |
|  +--------------------------+  +--------------------------+   |
|  | Claude Code              |  | Claude Desktop           |   |
|  | [Link]                   |  | [Link]                   |   |
|  | ```json                  |  | ```json                  |   |
|  | { "mcpServers": {         |  | { "mcpServers": {         |
|  |   "prometeu": {            |  |   "prometeu": {            |
|  |     "command": "prometeu", |  |     "command": "prometeu", |
|  |     "args": ["mcp","serve",|  |     "args": ["mcp","serve", |
|  |       "--vault","<...>"]    |  |       "--vault","<...>"]    |
|  |   } } }                    |  |   } } }                   |
|  | ```                       |  | ```                       |
|  | [Copiar]                   |  | [Copiar]                   |
|  +--------------------------+  +--------------------------+   |
|                                                               |
|  +--------------------------+  +--------------------------+   |
|  | Codex                    |  | Hermes                   |   |
|  | [Link]                   |  | [Link]                   |   |
|  | (bloco similar)          |  | (bloco similar)          |   |
|  +--------------------------+  +--------------------------+   |
+---------------------------------------------------------------+
```

---

### 3.5 Configurações (`/#/configuracoes`)

**Objetivo**: Ajustes locais do app (persistidos no `localStorage` do navegador). O servidor **não** aceita `PATCH /api/config` (arquitetura 3.6: só `GET`). Vault, `--watch` e limite de upload são **exibidos** (vêm de `GET /api/config`, definidos pela CLI); a única preferência editável é "reduzir transparência" (e, se quiser, "reduzir movimento"), guardada em `localStorage`. Mostrar o caminho do vault **só** nesta tela é previsto pelo design ("Vault (só exibição)"): nunca em mensagens, toasts ou erros.

**Componentes**:
- Vault (somente exibição): caminho lido de `GET /api/config` (campo `vault`). Não editável pela UI.
- `--watch` (somente exibição): estado lido de `GET /api/config` (campo `watch`). Não editável pela UI.
- Limite de upload (somente exibição, number, MiB): lido de `GET /api/config` (campo `limite_upload_bytes`). Não editável pela UI.
- Reduzir transparência (toggle): painéis sólidos em vez de vidro. Guarda no `localStorage` (`reducedTransparency: true`). Aplica classe no `<html>` imediatamente.
- Reduzir movimento (toggle, opcional): desliga transições e animações. Guarda no `localStorage` (`reducedMotion: true`).
- Botão "Restaurar padrões" → limpa `localStorage` e recarrega.

**Conteúdo**: Formulário simples, labels associados, validação nativa.

**Ações**: Toggle de transparência/movimento (auto-save no change), Restaurar padrões.

**Dados**: `GET /api/config` (somente leitura).

**Ícone**: `Settings`.

**Wireframe**:

```text
+---------------------------------------------------------------+
|  CONFIGURAÇÕES                           [Voltar ao Início]   |
|                                                               |
|  +-------------------------------------------------------+   |
|  | Vault (somente leitura)                               |   |
|  | C:\Users\Atlas\Documents\brain                        |   |
|  +-------------------------------------------------------+   |
|                                                               |
|  Reindexar automática (--watch)  [☑]  (somente leitura)     |
|                                                               |
|  Limite de upload (MiB)  [ 50 ]  (somente leitura)          |
|                                                               |
|  [☑] Reduzir transparência (painéis sólidos)                |
|       ↑ guarda no localStorage, aplica agora                |
|                                                               |
|  [☐] Reduzir movimento (desliga animações)                  |
|       ↑ guarda no localStorage, aplica agora                |
|                                                               |
|  [Restaurar padrões]                                        |
+---------------------------------------------------------------+
```

---

### 3.6 Termos (`/#/termos`)

**Objetivo**: Informar o usuário sobre privacidade, LGPD, ausência de telemetria/cookies, armazenamento local.

**Componentes**:
- Texto estático (Markdown renderizado sanitizado) em painel central (vidro, max-width 720 px).
- Seções: "Tudo local", "Sem conta nem telemetria", "Cookies e armazenamento", "LGPD — controlador é você", "Sem certificação ISO", "Contato / repositório".
- Links: GitHub (repo), portfólio (abrem em nova aba).

**Conteúdo**: Conforme decisão do design (§11 do grafo-mcp). Não alega certificação ISO.

**Ações**: Rolagem, links externos.

**Dados**: Nenhum.

**Ícone**: `Lock check`.

**Wireframe**:

```text
+---------------------------------------------------------------+
|  TERMOS DE USO                           [Voltar ao Início]   |
|                                                               |
|  +-------------------------------------------------------+   |
|  |  # Termos de uso e privacidade                         |   |
|  |                                                        |   |
|  |  ## Tudo local                                         |   |
|  |  O Prometeu roda 100% na sua máquina. Nenhum dado      |   |
|  |  sai do seu computador.                                |   |
|  |                                                        |   |
|  |  ## Sem conta nem telemetria                           |   |
|  |  Não há login, conta, analytics, crash reports nem     |   |
|  |  telemetria.                                           |   |
|  |                                                        |   |
|  |  ## Cookies e armazenamento                            |   |
|  |  Usamos localStorage só para preferências (tema,       |   |
|  |  transparência). Nenhum cookie.                        |   |
|  |                                                        |   |
|  |  ## LGPD — controlador é você                          |   |
|  |  Você é o controlador dos seus dados. O Prometeu é     |   |
|  |  operador local.                                       |   |
|  |                                                        |   |
|  |  ## Sem certificação ISO                               |   |
|  |  Não alegamos conformidade certificada com normas ISO. |   |
|  |                                                        |   |
|  |  [GitHub] [Portfólio]                                   |   |
|  +-------------------------------------------------------+   |
+---------------------------------------------------------------+
```

---

### 3.7 Erro de autenticação (`/#/erro`)

**Objetivo**: Tela própria para token ausente/inválido/expirado, sem vazar token.

**Componentes**: Mensagem curta, botão "Fechar janela".

**Wireframe**:

```text
+---------------------------------------------------------------+
|  ERRO DE AUTENTICAÇÃO                                         |
|                                                               |
|  +-------------------------------------------------------+   |
|  |  Sessão inválida ou expirada.                          |   |
|  |  Reabra o app pelo comando:                            |   |
|  |                                                        |   |
|  |    prometeu graph serve                                |   |
|  |                                                        |   |
|  |  [Fechar janela]                                       |   |
|  +-------------------------------------------------------+   |
+---------------------------------------------------------------+
```

---

## 4. Estados de cada tela

| Tela | Vazio | Carregando | Erro (códigos) | Parcial | Sucesso |
| --- | --- | --- | --- | --- | --- |
| **Início** | Vault sem notas: grafo vazio, mensagem "Nenhum documento ingerido ainda. Use Upload." | Spinner no canvas | `WEB_TOKEN_INVALID`, `WEB_HOST_INVALID`, `WEB_ORIGIN_INVALID` → redireciona para `/#/erro` | — | Grafo com nós recentes |
| **Conhecimento** | "Nenhum nó corresponde aos filtros." | Spinner central + `Loading` | `INDEX_LOCKED` → "Índice ocupado, tente novamente."<br>`INDEX_FTS5_MISSING` → "Busca indisponível (FTS5 ausente)."<br>`INDEX_CORRUPT` → "Índice corrompido. Rode `prometeu index --rebuild`." | Aviso "Grafo parcial: mostrando N de M nós (limite da API). Filtros reduzem o conjunto." | Grafo completo, painel lateral funcional |
| **Upload** | Dropzone vazia, "Nenhum arquivo selecionado." | Por arquivo: `Loading` "Enviando…" / "Processando…" | `INPUT_TOO_LARGE` → "Arquivo > 50 MiB."<br>`INPUT_FORMAT_UNKNOWN` → "Formato não aceito (PDF textual, EPUB reflowable, DOCX)."<br>`EPUB_DRM` → "EPUB com DRM não suportado."<br>`WORKER_TIMEOUT` → "Tempo de processamento excedido."<br>`VAULT_NOTE_EDITED` → "Nota editada à mão; não sobrescrita."<br>Código genérico da ingestão → "Falha: <código>." | Estado `falhou` na fila → "Alguns arquivos falharam. Veja detalhes." | Cada arquivo: `Check` "Publicado" + link "Abrir no Obsidian" |
| **Conectar com IA** | — | — | — | — | Blocos visíveis |
| **Configurações** | — | Spinner ao carregar config | Falha ao carregar → "Não foi possível carregar configurações." | — | Valores exibidos |
| **Termos** | — | — | — | — | Texto renderizado |

**Regras de mensagens**:
- Português, curtas (≤ 160 caracteres), sem texto de documento, sem caminho pessoal absoluto.
- Códigos estáveis exibidos ao usuário (ex.: `INDEX_LOCKED`) para suporte.
- `aria-live="polite"` nos toasts/status de upload.

---

## 5. Navegação no grafo de sinapses

### 5.1 Interações

| Ação | Comportamento |
| --- | --- |
| **Hover no nó** | Vizinhos (1 salto) → opacidade 1.0, arestas pulsam (ver §5.3). Demais → opacidade 0.15. Tooltip: título + tipo + tags (até 3). |
| **Clique no nó** | Abre painel lateral com Markdown (somente leitura, HTML desligado, sanitizado). Nó ganha borda amarela 3 px. Foco programático no painel (Tab sai do grafo). |
| **Duplo clique no nó** | Expande vizinhança: `GET /api/grafo?foco=<id>&saltos=1&limite_nos=100` → adiciona nós/arestas ao grafo atual. |
| **Zoom** | Wheel: zoom centrado no cursor (min 0.1×, max 5×). Pinch em touch. |
| **Pan** | Drag vazio ou botão direito (ou Shift+drag). |
| **Teclado** | `Tab`: move foco entre nós visíveis (ordem por grau). `Enter`: abre painel (equivale a clique). `Esc`: fecha painel, remove foco do nó. `/`: foca campo de busca. Setas: movem foco no grafo (vizinho mais próximo na direção). |
| **Busca (FTS)** | Digita no campo → debounce 300 ms → `GET /api/buscar`. Resultados: lista clicável + realce no grafo (borda amarela 3 px + pulso único 800 ms). |
| **Filtros** | Multi-select: tipo de nó (10), tipo de aresta (10), tag (todas existentes), intensidade mínima (slider 0–1, step 0.05). Aplicação imediata (debounce 150 ms) → `GET /api/grafo?…`. |
| **Legenda** | Cores por tipo de nó + forma/ícone (não só cor). Espessura = intensidade. Botões `Eye` (mostra), `Hide` (oculta). |
| **Tela cheia** | `Expand` alterna chrome do navegador (Fullscreen API). Já é tela cheia por padrão; botão serve para sair/entrar em modo kiosk. |

### 5.2 Intensidade → visual

| Intensidade (0–1) | Espessura (px) | Opacidade |
| --- | --- | --- |
| 0.0–0.25 | 1 | 0.3 |
| 0.25–0.5 | 2 | 0.55 |
| 0.5–0.75 | 3 | 0.75 |
| 0.75–1.0 | 4 | 1.0 |

Interpolação linear entre pontos. Arestas com intensidade < `intensidade_min` (filtro) não são renderizadas. O campo da API é `intensidade`; `ocorrencias` é o peso inteiro, mostrado no tooltip da aresta.

### 5.3 Pulsar (vizinhança do nó em foco)

- **Gatilho**: nó recebe foco (hover ou clique/teclado).
- **Alvo**: arestas incidentes no nó + arestas entre seus vizinhos (1 salto).
- **Implementação**: atributo de renderização no sigma.js (reducers do graphology + `requestAnimationFrame`, ciclo de 2 s, `ease-in-out`, loop infinito enquanto foco mantido). **Não** usa CSS `animation` nem classes `.sigma-edge` no DOM (WebGL).
- **Reduced motion**: `matchMedia('(prefers-reduced-motion: reduce)')` → desliga pulsar; opacidade fixa em 1.0 para arestas da vizinhança, 0.15 para demais.
- **Performance**: máx. 200 arestas pulsando simultâneas (limite da vizinhança).

### 5.4 Alternativa acessível (lista/tabela)

- Botão `Eye`/`Hide` na legenda alterna painel inferior (ou modal) com **tabela navegável** dos nós visíveis no grafo atual (após filtros).
- Colunas: Tipo (ícone + texto), Título, Tags, Grau (arestas), Intensidade média das arestas.
- Linha clicável → foca nó no grafo + abre painel.
- Mesmos filtros do grafo aplicados. Ordenação por coluna.
- Leitor de tela: `role="table"`, `aria-label="Nós do grafo filtrados"`, `aria-sort` nas colunas.

---

## 6. Upload supervisionado

### 6.1 Fluxo completo

```mermaid
sequenceDiagram
    participant U as Usuário
    participant UI as Frontend
    participant API as Backend (127.0.0.1)
    participant ING as IngestPipeline (worker)

    U->>UI: Arraste/selecionar arquivos
    UI->>UI: Checagem local (tamanho ≤ 50 MiB, magic bytes)
    alt Inválido local
        UI-->>U: Erro imediato (INPUT_TOO_LARGE, INPUT_FORMAT_UNKNOWN)
    else Válido
        U->>UI: Clica "Enviar"
        UI->>API: POST /api/upload (corpo cru, X-Prometeu-Nome, Content-Length)
        API-->>UI: 202 {id}
        loop Polling a cada 2s
            UI->>API: GET /api/ingestoes/<id>
            API-->>UI: {estado, codigo?, nota?}
        end
        alt concluida
            UI-->>U: Check + "Publicado" + botão "Abrir no Obsidian"
        else falhou
            UI-->>U: Danger + código + mensagem curta
        end
    end
```

### 6.2 Balão de formatos aceitos

- **Trigger**: hover no item "Upload" do menu (Início) ou entrada na dropzone.
- **Texto**: "Formatos aceitos: PDF textual, EPUB reflowable, DOCX — até 50 MiB".
- **Posição**: alinhado ao item, seta apontando, `z-index` acima do canvas.

### 6.3 O que a UI **NUNCA** mostra

| Proibido | Motivo |
| --- | --- |
| Caminho absoluto do arquivo (ex.: `C:\Users\…\Downloads\…`) | Privacidade; vazamento de estrutura do FS do usuário. |
| Texto do documento em toast/notificação | Proveniência: o texto fica no Markdown do vault, não na UI. |
| Token na URL após carga inicial | Token chega no fragmento (`#t=`), é lido, removido com `history.replaceState`, guardado só em memória (variável do módulo). |
| Vault path completo em mensagens | Apenas "seu Harness Brain" ou caminho relativo `prometeu/…`. **Só na tela Configurações**. |
| Stack trace ou logs brutos | Apenas código de erro estável + mensagem curta. |

---

## 7. Acessibilidade WCAG 2.2 AA

| Critério | Implementação |
| --- | --- |
| **Contraste mínimo** | Texto: 4.5:1 (inclui texto sobre vidro). Componentes (bordas, ícones, foco): 3:1. Tokens de cor validados no build (script `check-contrast.mjs`). |
| **Foco visível** | Outline 2 px sólido, cor `focus-ring` (token), offset 2 px. Nunca `outline: none`. |
| **Leitor de tela** | `aria-label` em botões só com ícone. `aria-live="polite"` em status de upload e toasts. `aria-expanded`/`aria-controls` no painel lateral. Tabela alternativa ao grafo com `role="table"`. |
| **Alvo de clique** | ≥ 24×24 px (botões, itens de menu, abas, chips de filtro). Espaçamento ≥ 8 px entre alvos adjacentes. |
| **Nada só por cor** | Tipo de nó: cor + forma (círculo, triângulo, quadrado, losango, estrela) + ícone miniatura na legenda. Aresta: cor + tracejado/sólido + espessura. Filtros: chips com texto + ícone. |
| **Reduzir movimento** | `@media (prefers-reduced-motion: reduce)` desliga pulsar, transições de painel (0.2 s → 0 s), animações de entrada. |
| **Reduzir transparência** | `@media (prefers-reduced-transparency: reduce)` + opção em Configurações → painéis sólidos (`background: var(--panel-solid)`), sem `backdrop-filter`. |
| **Ordem de foco lógica** | Header → canvas (Tab entra no grafo como roving tabindex) → painel lateral → legenda → rodapé. `Tab` sai do grafo para painel. |
| **Idioma** | `lang="pt-BR"` no `<html>`. Textos em português. |
| **Zoom texto** | Layout suporta 200% zoom sem perda de função (unidades `rem`, `clamp`, flex/grid). |

---

## 8. Identidade visual

> **Substituída em 2026-12-21.** Por decisão do mantenedor, a interface usa a identidade da arte-mestra (preto, aço escovado, osso e brasa; logotipo em grafite escorrido). Os valores normativos estão em [`docs/brand/DESIGN_TOKENS.md`](../brand/DESIGN_TOKENS.md) e [`docs/brand/UI_GUIDELINES.md`](../brand/UI_GUIDELINES.md) §4, e em código em `web/frontend/src/styles/tokens.css`. O vidro branco virou a `.chapa` (carvão), e `--glass-*` virou `--chapa-*`. As subseções abaixo ficam como registro do tema claro proposto em 2026-12-14; as regras de contraste AA e de "reduzir transparência" continuam valendo.

### 8.1 Tokens de cor (placeholders — **confirmar no kit Figma**)

O design (§11) define: fundo claro, verde de destaque, degradê suave nos verdes do kit, painéis de vidro **branco translúcido** com borda clara e sombra do kit.

| Token | Hex (placeholder) | Uso |
| --- | --- | --- |
| `--bg` | `#f5f7f6` | Fundo base (canvas, páginas) |
| `--bg-elevated` | `#ffffff` | Painéis sólidos (reduzida transparência) |
| `--glass-bg` | `rgba(255,255,255,0.7)` | Vidro (painéis, menu, legenda) |
| `--glass-border` | `rgba(0,0,0,0.1)` | Borda do vidro |
| `--glass-blur` | `blur(16px)` | Desfoque do vidro |
| `--text` | `#1a1d1b` | Texto principal |
| `--text-muted` | `#5a645d` | Texto secundário |
| `--accent` | `#1e7a4a` | Verde principal (botões, links, foco) |
| `--accent-hover` | `#2aa85e` | Hover de botões |
| `--focus-ring` | `#1e7a4a` | Outline de foco |
| `--danger` | `#c0392b` | Erros, recusas |
| `--warning` | `#b8860b` | Avisos, parcial |
| `--success` | `#1e7a4a` | Sucesso, publicado |
| `--node-doc` | `#1e7a4a` | Nó documento |
| `--node-norma` | `#2980b9` | Nó norma |
| `--node-secao` | `#c0392b` | Nó seção |
| `--node-trecho` | `#8e44ad` | Nó trecho |
| `--node-julgado` | `#d35400` | Nó julgado |
| `--node-orgao` | `#16a085` | Nó órgão |
| `--node-obra` | `#f39c12` | Nó obra |
| `--node-pessoa` | `#e74c3c` | Nó pessoa |
| `--node-tag` | `#1abc9c` | Nó tag |
| `--node-url` | `#7f8c8d` | Nó URL |

> **Nota**: Hex acima são **placeholders**. Valores definitivos vêm do kit Figma "Minimal Landing Page Design" (file key `hScNkSPlkrYjCS1liyyJcl`). Antes de exportar ícones, confirmar licença (provável CC BY 4.0) e registrar atribuição em `NOTICE`.

**Contraste AA** (4.5:1 texto, 3:1 componentes): os placeholders propostos cumprem AA sobre `--bg` (`#f5f7f6`) e sobre `--glass-bg` (`rgba(255,255,255,0.7)`). Validar no build com `check-contrast.mjs`.

### 8.2 Tipografia

O design proíbe CDN e fonte externa. Pilhas de fontes do sistema:

| Token | Valor |
| --- | --- |
| `--font-sans` | `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif` |
| `--font-mono` | `ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, "Liberation Mono", monospace` |
| `--fs-base` | `1rem` (16 px) |
| `--fs-sm` | `0.875rem` |
| `--fs-lg` | `1.125rem` |
| `--fs-xl` | `1.25rem` |
| `--lh-base` | `1.6` |
| `--lh-tight` | `1.3` |

Escala fluida: `clamp(0.875rem, 0.85rem + 0.25vw, 1rem)` para base.

> **Proposta** (não decidida): embutir uma fonte no pacote (licença e tamanho a confirmar).

### 8.3 Espaçamento, raio, sombra

| Token | Valor |
| --- | --- |
| `--space-1` | `0.25rem` (4 px) |
| `--space-2` | `0.5rem` (8 px) |
| `--space-3` | `0.75rem` (12 px) |
| `--space-4` | `1rem` (16 px) |
| `--space-5` | `1.5rem` (24 px) |
| `--space-6` | `2rem` (32 px) |
| `--radius-sm` | `0.375rem` (6 px) |
| `--radius-md` | `0.5rem` (8 px) |
| `--radius-lg` | `0.75rem` (12 px) |
| `--shadow-sm` | `0 1px 2px rgba(0,0,0,0.08)` |
| `--shadow-md` | `0 4px 12px rgba(0,0,0,0.12)` |
| `--shadow-lg` | `0 12px 32px rgba(0,0,0,0.16)` |

Sombras ajustadas para tema claro (não `rgba(0,0,0,.5)` pesado).

### 8.4 Glassmorphism

```css
.glass {
  background: var(--glass-bg);
  backdrop-filter: var(--glass-blur);
  -webkit-backdrop-filter: var(--glass-blur);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md);
}
```

### 8.5 Modo "reduzir transparência"

- **Ativação**: `prefers-reduced-transparency: reduce` **OU** toggle em Configurações (guarda `localStorage.reducedTransparency = true`).
- **Efeito**: classe `.reduced-transparency` no `<html>` → painéis usam `--bg-elevated` + `backdrop-filter: none` + borda `--glass-border`.
- **CSS** (duas regras separadas, não `@media` dentro de lista de seletores):

```css
html.reduced-transparency .glass {
  background: var(--bg-elevated);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}

@media (prefers-reduced-transparency: reduce) {
  .glass {
    background: var(--bg-elevated);
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
  }
}
```

---

### 8.6 Tela Universo (2026-12-21)

A pedido do Gabriel (interface semelhante à referência de céu escuro), a rota `/` deixa de ser a tabela de contagens e vira a tela Universo, descrita em [`universo.md`](universo.md). Ela segue a identidade da arte-mestra ([`docs/brand/UI_GUIDELINES.md`](../brand/UI_GUIDELINES.md)): fundo preto, osso, brasa e aço, painéis `.chapa`, com os tokens `--ceu-*` para o céu.

## 9. Desempenho com 10⁴–10⁵ nós

### 9.1 Orçamento proposto

| Cenário | Meta |
| --- | --- |
| **10⁴ nós**, painéis abertos | ≥ 30 fps interação (zoom, pan, hover, clique). Frame budget: 33 ms. |
| **10⁵ nós** | Degradação declarada: <br>• Rótulos só a partir de zoom ≥ 0.8×.<br>• Arestas com intensidade < 0.2 ocultas.<br>• API retorna `parcial: true` + `total_nos` + `exibidos`.<br>• Aviso fixo no topo: "Grafo parcial: mostrando N de M nós. Aplique filtros ou aumente o zoom."<br>• Target: ≥ 20 fps. |

> **Decisão Q7 (2026-12-17, suposição do CHIEF, a confirmar pelo Gabriel):** o orçamento acima
> vale como escrito: `avgFps >= 30` com 10⁴ nós e painéis abertos, medido por
> `npm run perf:10k` (`web/frontend/perf/fps.mjs`). Hardware de referência: o PC de
> desenvolvimento (AMD Ryzen 3 3300X, NVIDIA GTX 1050 Ti, Chromium do Playwright em
> 1440×900 com Direct3D 11; o headless puro cai no SwiftShader, que é software e não serve de
> referência). Medido em 2026-12-17: 60 fps de média depois das otimizações de I13 (21 fps antes,
> com o zoom a 4,5 fps). Números em `web/frontend/perf/baseline.json`. O teste não roda no CI.

### 9.2 Estratégias técnicas

| Estratégia | Detalhe |
| --- | --- |
| **ForceAtlas2 em Web Worker** | Layout roda off-main-thread. `graphology` + `graphology-layout-forceatlas2/worker`. Atualizações parciais (incremental) quando vizinhança expande. |
| **Desfoque limitado** | Máx. **3 painéis** com `backdrop-filter` simultâneos (menu, painel lateral, legenda). Fechar um libera slot. CSS `contain: layout paint` nos painéis. |
| **Canvas sigma.js** | WebGL renderer. `cameraRatio` controla LOD. **Sem `nodeReducer`/`edgeReducer`** (lição do I13): o sigma 4 trata qualquer reducer como dependente do estado do grafo e reaplica todos os nós e arestas a cada zoom/pan/hover (zoom a 4,5 fps com 10⁴ nós). A aparência (`hidden`, cor, rótulo, `zIndex`) vai em atributos do graphology, lida por `styles` com `whenData` (dependência estática); posições do ForceAtlas2 entram num único `updateEachNodeAttributes`. Acima de 2000 nós o hover só usa o realce do próprio sigma. |
| **Virtualização da tabela alternativa** | `react-window` ou `tanstack-virtual` (só linhas visíveis) — **proposta de dependência** (ver seção 12). Fallback: tabela paginada sem virtualização. |
| **Debounce/throttle** | Busca 300 ms, filtros 150 ms, hover tooltip 100 ms, polling upload 2 s. |
| **Code splitting** | Rotas lazy-loaded (`React.lazy` + `Suspense`). Sigma.js carregado só em `/conhecimento` e `/` (fundo). |

### 9.3 Métricas e como medir (só desenvolvimento)

| Métrica | Ferramenta | Como coletar |
| --- | --- | --- |
| FPS médio (interação 10 s) | Playwright + `page.evaluate(() => performance.now())` + `requestAnimationFrame` loop | Script `perf/fps.mjs` roda cenário: carga → zoom → pan → hover 20 nós → clique 5 nós. |
| Tempo para primeiro paint (grafo) | Playwright `page.metrics()` | Navega `/conhecimento` com vault 10⁴ e 10⁵ nós (fixtures geradas). |
| Memória JS heap | Playwright `page.metrics().JSHeapUsedSize` | Mesmo cenário. Meta: < 300 MB (10⁴), < 600 MB (10⁵). |
| Tempo de layout (worker) | `performance.mark` no worker + `postMessage` | Log no console de dev. |
| Acessibilidade (axe) | Playwright + `@axe-core/playwright` | CI roda em cada PR (só dev). |

> **Nota**: Testes de desempenho **não** rodam no CI de produção (tempo). Rodam localmente via `npm run perf` e no gate I (manual). Playwright instalado só em `devDependencies`.

---

## 10. Critérios de aceite de UX (numerados, verificáveis)

| ID | Critério | Como verificar |
| --- | --- | --- |
| **UX-01** | App abre em `127.0.0.1:porta/#t=…` e **não faz nenhuma requisição fora de 127.0.0.1**. | Playwright: `page.on('request', r => expect(r.url()).toMatch(/^https?:\/\/127\.0\.0\.1/))`. |
| **UX-02** | Token não aparece na URL após carga inicial (limpo via `history.replaceState`). | Playwright: navega → `page.url()` não contém `#t=` nem o valor do token. |
| **UX-03** | Tela de erro `WEB_TOKEN_INVALID`/`WEB_HOST_INVALID`/`WEB_ORIGIN_INVALID` mostra mensagem curta e botão "Fechar janela", sem vazar token. | Vitest + Testing Library: render `/#/erro` → `getByText(/sessão inválida/i)` + `getByRole('button', {name: /fechar/i})`. |
| **UX-04** | Navegação por menu (Início, Conhecimento, Upload, Conectar com IA, Configurações, Termos) funciona sem recarregar (SPA). | Playwright: clica cada item → `page.url()` contém hash correto → sem `load` event. |
| **UX-05** | Página Conhecimento renderiza grafo com sigma.js; hover no nó destaca vizinhos (opacidade 1.0) e esmaece demais (0.15). | Vitest: render grafo → hover nó → checar atributos de renderização dos reducers (opacidade 1.0 vizinhos, 0.15 demais). |
| **UX-06** | Clique no nó abre painel lateral com Markdown (somente leitura, HTML desligado). | Playwright: clique → `getByRole('region', {name: /painel lateral/i})` visível → `getByText(/^# /)` (heading) → `<script>` não executado (CSP). |
| **UX-07** | Duplo clique expande vizinhança (chama `GET /api/grafo?foco=<id>&saltos=1` e adiciona nós). | Playwright: duplo clique → `page.waitForResponse(/grafo\?.*foco.*saltos/)` → contagem de nós aumenta. |
| **UX-08** | Busca FTS (`/`) retorna resultados, realça nó no grafo (borda amarela 3 px + pulso único). | Vitest: mock `GET /api/buscar` → digita no input → `getByRole('listbox')` com resultados → clica → nó tem `outline: 3px solid var(--focus-ring)`. |
| **UX-09** | Filtros combinados (tipo nó, tipo aresta, tag, intensidade mínima) aplicam AND e atualizam grafo via API. | Playwright: seleciona 2 tipos de nó + tag + slider → `page.waitForResponse(/grafo\?.*tipo_no.*tag.*intensidade_min/)` → grafo atualizado. |
| **UX-10** | Legenda mostra cores + formas/ícones por tipo de nó; botão `Eye`/`Hide` alterna visibilidade. | Vitest: render legenda → `getByRole('img', {name: /documento/i})` + `getByRole('button', {name: /mostrar/i})` → clica → legenda some/aparece. |
| **UX-11** | Pulsar nas arestas da vizinhança do nó em foco (2 s, ease-in-out); desliga com `prefers-reduced-motion: reduce`. | Vitest: `page.emulateMedia({reducedMotion: 'reduce'})` → hover → atributo de pulsar do reducer é `null`/desligado. |
| **UX-12** | Intensidade → espessura/opacidade conforme tabela (§5.2). | Vitest: render edge com intensidade 0.1, 0.5, 0.9 → checar `stroke-width` e `opacity` via props do sigma (reducers). |
| **UX-13** | Alternativa tabular acessível (`role="table"`) com mesmos filtros, navegável por teclado, foca nó no grafo ao clicar linha. | Playwright: `getByRole('button', {name: /mostrar tabela/i})` → `getByRole('table')` → `Tab` navega linhas → `Enter` → grafo foca nó correspondente. |
| **UX-14** | Upload: checagem local de tamanho (≤ 50 MiB) e magic bytes antes do POST. | Vitest: `File` > 50 MiB → drop → toast `INPUT_TOO_LARGE` sem `fetch`. `File` PDF válido → `fetch` chamado. |
| **UX-15** | Upload: polling `GET /api/ingestoes/<id>` a cada 2 s; mostra status `na_fila` → `processando` → `concluida`/`falhou` com código. | Playwright: mock upload → `page.waitForResponse(/ingestoes/)` repetido → UI mostra transições de status. |
| **UX-16** | Upload **nunca** mostra caminho absoluto, texto do documento, token ou vault path absoluto. | Playwright: upload → `page.on('console', ...)` + DOM scan → `expect(page.locator('body')).not.toMatch(/C:\\\\|\\/home\\/|\\/Users\\/|token=|sha256=/)`. |
| **UX-17** | Configurações: toggle reduzir transparência (e reduzir movimento) persistem no `localStorage` e aplicam imediatamente; vault, `--watch`, limite upload são somente leitura (vêm de `GET /api/config`). | Vitest: `fireEvent.click(toggle)` → `localStorage.getItem('reducedTransparency') === 'true'` → `document.documentElement.classList.contains('reduced-transparency')`. |
| **UX-18** | Contraste mínimo 4.5:1 (texto) e 3:1 (componentes/foco) validado em build (script `check-contrast.mjs` passa). | `npm run check:contrast` → exit code 0. |
| **UX-19** | Foco visível em todos os elementos interativos (outline 2 px, offset 2 px, cor `--focus-ring`). | Playwright + axe: `await expect(page).toHaveNoViolations(['focus-visible'])` (custom rule). |
| **UX-20** | Alvo de clique ≥ 24×24 px; espaçamento ≥ 8 px entre alvos adjacentes. | Playwright: `page.locator('button, a, [role="tab"], input[type="checkbox"]').evaluateAll(els => els.every(el => el.getBoundingClientRect().width >= 24 && el.getBoundingClientRect().height >= 24))`. |
| **UX-21** | Nada só por cor: tipo de nó tem forma/ícone; aresta tem tracejado/sólido + espessura; filtros têm texto+ícone. | Vitest: render legenda → cada tipo tem `shape` prop ≠ outro; edge styles incluem `dash` array. |
| **UX-22** | `prefers-reduced-motion` desliga pulsar, transições de painel (0 s), animações de entrada. | Playwright: `page.emulateMedia({reducedMotion: 'reduce'})` → `getComputedStyle(panel).transitionDuration === '0s'`. |
| **UX-23** | `prefers-reduced-transparency` OU toggle Configurações → painéis sólidos, sem `backdrop-filter`. | Playwright: `page.emulateMedia({reducedTransparency: 'reduce'})` → `.glass` tem `backdrop-filter: none`. |
| **UX-24** | Desempenho 10⁴ nós: ≥ 30 fps em interação padrão (script `perf/fps.mjs` passa). | `npm run perf:10k` → relatório JSON com `avgFps >= 30`. |
| **UX-25** | Desempenho 10⁵ nós: aviso "grafo parcial" visível, rótulos só no zoom ≥ 0.8×, arestas intensidade < 0.2 ocultas. | Playwright com fixture 100k → `getByText(/grafo parcial/i)` visível → zoom 0.5× → rótulos ausentes → zoom 1× → rótulos presentes. |
| **UX-26** | Termos: texto inclui "Tudo local", "Sem conta nem telemetria", "LGPD — controlador é você", "Sem certificação ISO". | Vitest: render termos → `getByText(/tudo local/i)`, `getByText(/sem conta/i)`, `getByText(/controlador é você/i)`, `getByText(/sem certificação iso/i)`. |
| **UX-27** | Rodapé Início: links GitHub e portfólio abrem em nova aba (`target="_blank" rel="noopener"`). | Playwright: clica → `page.waitForEvent('popup')` → URL correta. |
| **UX-28** | Conectar com IA: 4 cards (Claude Code, Claude Desktop, Codex, Hermes) com blocos copiáveis; botão "Copiar" funciona. | Vitest: render → 4 cards → `fireEvent.click(copyBtn)` → `navigator.clipboard.readText()` contém `prometeu mcp serve`. |
| **UX-29** | Mensagens de erro usam códigos estáveis (ex.: `INDEX_LOCKED`, `INPUT_TOO_LARGE`, `WEB_TOKEN_INVALID`) e texto curto em português. | Vitest: cada tela de erro → `getByText(/INDEX_LOCKED|INPUT_TOO_LARGE|WEB_TOKEN_INVALID|…/)` + `getByText(/tente novamente|rode prometeu index/i)`. |
| **UX-30** | Teclado no grafo: Tab entre nós, Enter abre painel, Esc fecha, `/` foca busca, setas movem foco. | Playwright: `page.keyboard.press('Tab')` × N → foco em nó → `Enter` → painel aberto → `Escape` → painel fechado → `/` → busca focada. |

---

## 11. Pendências para o Gabriel decidir

1. **Hex definitivos do kit Figma** — tokens da seção 8.1 são placeholders. Precisa exportar do kit "Minimal Landing Page Design" (file key `hScNkSPlkrYjCS1liyyJcl`) e confirmar.
2. **URL do portfólio** — rodapé do Início e página Termos (botão "Portfólio").
3. **Licença do kit Figma e ícone do portfólio** — antes de exportar qualquer ativo (ícones, logo), confirmar licença (provável CC BY 4.0) e registrar atribuição em `NOTICE`.
4. **Forma/ícone por tipo de nó** — tabela na seção 5.4 e legenda: decidir forma geométrica (círculo, triângulo, quadrado, losango, estrela, hexágono, etc.) para cada um dos 10 tipos. Sugestão: documento=●, norma=▲, seção=■, trecho=◆, julgado=★, órgão=⬢, obra=♦, pessoa=⬤, tag=◆, url=○. Confirmar.
5. **Sintaxe exata da configuração MCP de cada cliente** — gate H verifica; blocos da página "Conectar com IA" devem espelhar o README final.
6. **Wordmark oficial "PROMETEU"** — hoje provisória; asset final em `apps/desktop/src/assets/` (conforme `docs/frontend/architecture.md`). Decidir se usa a mesma no app web.
7. **Limite de nós no grafo de fundo (Início)** — hoje 200 nós (placeholder). Confirmar número ou regra (ex.: "últimas 5 ingestões").
8. **Comportamento do botão Expand (tela cheia)** — já é full-screen por padrão; confirmar se alterna `Fullscreen API` (kiosk) ou só esconde chrome do app (header/legenda).
9. **Idioma da UI** — só `pt-BR` por ora? Prever i18n futuro (chaves em JSON)?

---

## 12. Propostas de mudança (não aprovadas)

> Nenhuma até o momento. Se durante a revisão surgir algo que contrarie `docs/design/grafo-mcp.md`, registrar aqui com motivo.

### Propostas de dependência (exigem aprovação do Gabriel)

- `@axe-core/playwright` — testes de acessibilidade no CI (só `devDependencies`).
- `react-window` ou `tanstack-virtual` — virtualização da tabela alternativa (runtime). Fallback no texto principal: tabela paginada sem virtualização.
- Script `check-contrast.mjs` — validação de contraste no build (só desenvolvimento).
- Script `perf/fps.mjs` — medição de FPS (só desenvolvimento).
- Embutir uma fonte no pacote (em vez de pilha do sistema) — licença e tamanho a confirmar.
- "Abrir no Obsidian" (`obsidian://`) — abre programa externo e revela o nome do vault; tirar do fluxo padrão, registrar como proposta. No sucesso, mostrar o caminho **relativo** da nota (`prometeu/documentos/<nome>.md`).

---

*Fim do documento.*