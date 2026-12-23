# Prometeu — design do motor local de conhecimento (grafo + MCP)

Data: 2026-12-13. Status: **aprovado** (decisões do Gabriel em 2026-12-13).
Branch: `feat/grafo-mcp`.

Este documento **substitui o plano original** da fase (Docling, embeddings e
extrator LLM no núcleo, gate J). Esses itens saíram do núcleo; podem voltar como
plugins sem mudar os contratos aqui descritos. O guia
`docs/guia-de-manutencao.md` e `SECURITY.md` continuam valendo no que não
conflitar. O wireframe da interface está em `docs/design/wireframe-app.svg`.

---

## 1. Objetivo e escopo

O Prometeu deixa de ser só um conversor PDF → EPUB e vira um **motor local e
determinístico de conhecimento**. Ele **não** é AI-first.

Fluxo:

1. **Entrada inicial:** PDF, EPUB e DOCX.
2. **Conversão** para Markdown em pastas no estilo do Obsidian, com proveniência.
3. **Grafo** extraído por regras, sem modelo de linguagem.
4. **Harness MCP:** IAs externas (NVIDIA Build, Claude, Codex, Hermes) se plugam
   no grafo. A IA fica do lado de fora.

| Dentro do escopo inicial | Fora do escopo inicial |
| --- | --- |
| PDF textual, EPUB reflowable, DOCX | PPTX, XLSX, HTML, imagens, áudio |
| Markdown com frontmatter e âncoras | OCR |
| Grafo por regras, SQLite + FTS5 | Embeddings e busca semântica |
| Servidor MCP, app web local | Extrator LLM |

O EPUB vira **um exportador entre outros**: o comando `prometeu convert`
continua intacto (seção 13).

## 2. Princípios

- **Local-first.** Sem rede, sem conta, sem telemetria. URLs encontradas nos
  documentos nunca são acessadas.
- **Conservador.** Recusar com código de erro é melhor do que perder conteúdo em
  silêncio.
- **Proveniência e reprodutibilidade.** O Markdown é a fonte da verdade. O
  SQLite é índice derivado e reconstruível. Toda aresta aponta para o trecho que
  a originou.
- **O vault abre direto no Obsidian.** Markdown puro, wikilinks, sem plugin.
- **Portátil.** Ubuntu (principal), Windows e macOS.
- **Economia de tokens no MCP.** Respostas compactas, paginadas, com teto fixo.
- As regras invioláveis do guia (seção 7) continuam: logs nunca com texto do
  documento, exceções nunca escapam, `NOT_RUN` nunca vira `PASSED`.

## 3. Decisões

| # | Decisão | Motivo |
| --- | --- | --- |
| D1 | Armazenamento em **SQLite** (nós, arestas, FTS5) num arquivo só | Local-first; Kuzu foi arquivado em 2025 e Neo4j exige servidor Java |
| D2 | **Sem embeddings nem LLM no núcleo**; busca por FTS5 e pelo grafo | Determinismo, reprodutibilidade, sem download de modelos |
| D3 | **Conversores nativos**: PDF pelo extrator atual; EPUB e DOCX por parsers próprios sobre ZIP/XML | Controle de segurança e recusa conservadora; MarkItDown só plugável |
| D4 | **Ontologia determinística** mínima (seção 7) | Toda aresta explicável por regra e versão |
| D5 | **App web local** (`prometeu graph serve`) com sigma.js + graphology | WebGL escala; reaproveitável no Tauri depois |
| D6 | **Identidade visual** do kit Figma "Minimal Landing Page Design" com glassmorphism | Decisão do Gabriel; não usa o padrão RESENDE |
| D7 | **MCP** com o SDK oficial `mcp` (FastMCP), extra `[mcp]` travado por hash | Não manter protocolo próprio |
| D8 | Escreve só na subpasta `prometeu/` do Harness Brain; lê o vault inteiro | Não tocar nas notas do usuário |
| D9 | **Proteção por hash**: nota editada à mão nunca é sobrescrita | O usuário edita no Obsidian sem perder trabalho |
| D10 | **Supervisão portátil**: POSIX como hoje, Job Objects no Windows | O núcleo hoje só roda em POSIX; Windows é requisito |
| D11 | **Gates F–I** (ingestão, grafo, MCP, interface); o gate J (LLM e embeddings) foi removido | Escopo sem IA no núcleo |
| D12 | **Códigos de erro novos** por categoria (seção 12) | Recusas verificáveis por teste |

## 4. Arquitetura

```mermaid
flowchart LR
    CLI["CLI: ingest, index, mcp serve, graph serve"] --> ING
    WEB["App web: upload"] -->|grava em _entrada/| ING
    MCPI["MCP: ingerir (opcional)"] -->|nome em _entrada/| ING
    ING[IngestPipeline] --> SUP["Supervisor portátil<br/>POSIX ou Job Objects"]
    SUP --> CV["Conversor por formato<br/>PDF: extração + reconstruct + normalize<br/>EPUB nativo, DOCX nativo"]
    CV --> SD[SemanticDocument]
    SD --> MDX[MarkdownExporter + validação]
    MDX --> PUB["Publicação atômica<br/>prometeu/documentos/"]
    PUB --> IDX["Indexador<br/>lê o vault inteiro, só leitura"]
    IDX --> DB[("SQLite: nós, arestas, FTS5")]
    IDX --> ENT[Notas de entidade]
    DB --> MCP[Servidor MCP]
    DB --> APP[App web]
    SD --> EPB["EPUBBuilder<br/>convert, intacto"]
```

Ideias centrais:

1. **O `SemanticDocument` é o centro.** Todo formato de entrada converge nele;
   todo formato de saída parte dele.
2. **O modelo cresce, o caminho PDF não muda.** O modelo ganha listas, tabelas,
   links, notas de rodapé, imagens e headings até o nível 6 nos blocos. O PDF só
   produz o que produz hoje; por isso `EPUBBuilder` e o validador não mudam.
3. **Conversão e grafo são etapas separadas.** A indexação lê Markdown, não o
   `SemanticDocument`. Dá para reindexar sem reconverter.
4. **Parsing hostil só no worker** (seção 9). O processo principal exporta,
   valida e publica.

Pacotes (dependências apontam para `document`, como hoje):

| Pacote | Papel |
| --- | --- |
| `document/` | Modelo ampliado e Protocols |
| `supervision/` | Supervisor POSIX (extraído do adapter) e Windows (ctypes) |
| `conversion/` | Leitores de EPUB e DOCX; o PDF reaproveita `extraction/`, `structure/`, `cleaning/` |
| `markdown/` | Exportador, validador e subconjunto de YAML do frontmatter |
| `vault/` | Layout de pastas, publicação, proteção por hash |
| `graph/` | Regras, indexador, consultas, SQLite |
| `mcp/` | Servidor MCP (extra `[mcp]`) |
| `web/` | Servidor HTTP local e front compilado embutido |

## 5. Contratos

Esboço só de assinaturas (`frozen` dataclasses e Protocols). Os nomes finais
saem do plano de implementação.

```python
class DocumentFormat(StrEnum):
    PDF = "pdf"
    EPUB = "epub"
    DOCX = "docx"

@dataclass(frozen=True)
class SourceFile:
    nome: str            # só o nome, nunca caminho pessoal
    formato: DocumentFormat
    sha256: str
    bytes: int

class DocumentReader(Protocol):
    # Roda no worker supervisionado.
    def read(self, snapshot: Path, limits: Limits) -> SemanticDocument: ...

class Supervisor(Protocol):
    def run(self, pedido: WorkerRequest, limits: Limits) -> WorkerResponse: ...
    def mecanismos(self) -> tuple[str, ...]: ...

class MarkdownExporter(Protocol):
    def export(self, documento: SemanticDocument, origem: SourceFile,
               opcoes: MarkdownOptions) -> NotaMarkdown: ...

class MarkdownValidator(Protocol):
    def validate(self, nota: NotaMarkdown,
                 documento: SemanticDocument) -> ValidationResult: ...

class RegraGrafo(Protocol):
    nome: str
    versao: int
    def extrair(self, nota_lida: NotaLida) -> Iterable[Aresta]: ...

@dataclass(frozen=True)
class IngestRequest: ...   # entradas, vault, opções, limites

@dataclass(frozen=True)
class IngestResult: ...    # resultado por arquivo + código de saída
```

Novos blocos do `SemanticDocument`: `ListBlock`, `Table` (células com `colspan`
e `rowspan`, linha de cabeçalho), `Link` inline, `Footnote` e `FootnoteRef`,
`Image` (referência a anexo). `Heading` passa a aceitar níveis 1–6 nos blocos;
hoje só aceita 1–3.

## 6. Formato do Markdown e do vault

### 6.1 Estrutura de pastas

```text
brain/
├── prometeu/
│   ├── documentos/   notas de documento convertido
│   ├── normas/       uma nota por norma (ou artigo) citada
│   ├── julgados/
│   ├── orgaos/
│   ├── obras/
│   ├── pessoas/
│   ├── anexos/<doc>/ imagens extraídas (<doc> = nome do arquivo da nota, sem .md)
│   └── _entrada/     arquivos aguardando ingestão
└── .prometeu/
    └── indice.sqlite fora do git, invisível no Obsidian
```

Tags ficam só no frontmatter, sem pasta.

### 6.2 Nota de documento

```markdown
---
prometeu: 1
tipo: documento
id: doc-3f2a1c9e
titulo: LGPD comentada
autores: ["[[maria-souza]]"]
idioma: pt-BR
tags: [lgpd, privacidade]
origem:
  arquivo: lgpd-comentada.pdf
  formato: pdf
  sha256: 9b1d...e07a
  bytes: 1843201
  paginas: 212
conversor:
  nome: prometeu
  versao: 0.2.0
ingerido_em: 2026-12-13T14:02:11Z
gerado_sha256: 4c7e...a912
---

# LGPD comentada

## Bases legais

O tratamento de dados pessoais somente poderá ser realizado nas hipóteses do
art. 7º da Lei 13.709/2018. ^p-0001

| Base | Artigo |
| --- | --- |
| Consentimento | art. 7º, I |
| Legítimo interesse | art. 7º, IX |

^t-0001

## Notas

(Seção do usuário. O Prometeu nunca altera daqui para baixo.)
```

### 6.3 Nota de entidade

`prometeu/normas/lei-13709-2018-art-7.md`:

```markdown
---
prometeu: 1
tipo: norma
id: norma-lei-13709-2018-art-7
parte_de: "[[lei-13709-2018]]"
emitida_por: "[[congresso-nacional]]"
gerado_sha256: 51ad...3c0e
---

# Lei 13.709/2018, art. 7º

## Citado em

- [[lgpd-comentada-3f2a1c#^p-0001]] — "O tratamento de dados pessoais somente
  poderá ser realizado nas hipóteses do art. 7º…"

## Notas
```

No índice, essa nota tem um nó `documento` próprio (resolve wikilinks e guarda a
seção do usuário), mas ela não é exibida nem contada como documento: ver
"Notas de entidade na exibição" em [`arquitetura.md`](arquitetura.md).

### 6.4 Regras

- **Nome do arquivo** = slug do título + hash curto do conteúdo de origem.
  Reingerir o mesmo arquivo gera o mesmo nome (idempotência).
- **Âncoras `^id` estáveis** por parágrafo, tabela e item de lista.
- **O texto do documento nunca é alterado pela indexação.** As ligações ficam
  nas notas de entidade, não dentro do texto.
- Notas de rodapé usam `[^1]`.
- Quebra de linha do documento (verso, endereço) sai como `<br>`: o bloco continua em
  uma linha só, com uma âncora só. Vale para o `<br>` do EPUB; em título, vira espaço.
- Tabela com célula mesclada vira HTML, com o aviso `TABLE_AS_HTML`.
- Imagens de EPUB e DOCX são extraídas para `anexos/<doc>/` (com limite de
  tamanho e quantidade) e embutidas com `![[...]]`. `<doc>` é o **nome do
  arquivo da nota sem `.md`** (ex.: `lgpd-comentada-9b1d0000`). O nome do anexo é
  simples (`AttachmentRef` só aceita `[A-Za-z0-9._-]` com extensão `.png`, `.jpg`,
  `.jpeg`, `.gif` ou `.webp`; sem `..`, sem nome reservado do Windows como `CON`
  ou `NUL`, sem terminar em `.` ou espaço) e únicos sem distinguir maiúsculas. O
  `alt` só numérico (`100`, `100x200`) ganha o prefixo `imagem ` porque o Obsidian o
  trataria como largura; imagem descartada (`IMAGE_UNSUPPORTED`) deixa o `alt`
  como parágrafo de texto escapado.
- `autores` não viram wikilink, de propósito: o nome vem do arquivo e `[[...]]`
  seria um link inventado pelo documento. O exemplo da seção 6.2 é ilustrativo.
- `tags` nasce como `[]` e é do usuário: fica **fora** do `gerado_sha256`, e o
  leitor aceita lista em linha ou em bloco (`tags:` + `  - a`), como o Obsidian grava.
- Texto do documento: caracteres de formatação Unicode (categoria `Cf`: bidi,
  U+200B, U+FEFF, U+00AD) são **removidos**; `http://`, `www.` e e-mail saem
  escapados (`http\://`, `www\.`, `a\@b`) para não virarem link clicável; ênfase
  vira `<strong>`/`<em>` quando a borda é pontuação ou espaço Unicode.
- Frontmatter: escalar sem aspas só se for ASCII e começar por letra. Valores que
  começam por dígito (`ingerido_em`, `sha256`, `bytes` entre os mapas) e tudo que
  não é ASCII saem entre aspas, para a saída ser a mesma em qualquer versão do Python.
- O PDF continua recusando página visual ou mista.

### 6.5 Validação antes de publicar

- O frontmatter usa um **subconjunto restrito de YAML**, escrito e relido sem
  dependência nova. Falha: `MARKDOWN_FRONTMATTER_INVALID`.
- Âncoras únicas dentro da nota.
- O texto extraído do Markdown (sem sintaxe) é idêntico ao do
  `SemanticDocument`. Falha: `MARKDOWN_TEXT_MISMATCH`.

### 6.6 Proteção por hash e reindexação

- `gerado_sha256` guarda o hash do conteúdo gerado: o frontmatter sem
  `gerado_sha256` e sem `tags`, mais o corpo até a sentinela. Se a nota mudou desde então
  (edição à mão), o Prometeu **não sobrescreve** e recusa com `VAULT_NOTE_EDITED`.
- O Prometeu só escreve dentro de `prometeu/`, mas lê o vault todo.
- Reindexação: `prometeu index`, ao iniciar o MCP e `--watch` (varredura por
  `mtime` com stdlib, a cada poucos segundos).

## 7. Ontologia e extração

**Nós:** `documento`, `secao`, `trecho`, `norma`, `julgado`, `orgao`, `obra`,
`pessoa`, `tag`, `url`.

**Arestas:** `contem`, `cita`, `parte_de`, `linka`, `autor_de`, `marcado_com`,
`julgado_por`, `emitida_por`, `menciona`, `exemplar_de`.

| Regra | Reconhece | Cuidado conservador |
| --- | --- | --- |
| Estrutura | headings, parágrafos, tabelas, itens (`contem`) | Âncora `^id` por trecho |
| Links | wikilinks e links Markdown (`linka`) | Link para nota inexistente vira aviso `LINK_TARGET_MISSING` |
| Tags | tags do frontmatter (`marcado_com`) | Só frontmatter |
| URLs | endereços http(s) (`url`) | Nunca acessadas |
| Normas | Lei, Decreto, MP, artigo, sigla (`cita`, `parte_de`) | Artigo só liga à norma citada **na mesma frase**; "desta Lei" sem norma explícita não gera aresta; siglas por tabela fechada (LGPD, CF/88, CDC, CLT, CPC, CC, Marco Civil...) |
| Julgados | classe e número, tribunal (`cita`, `julgado_por`) | Tribunal pela classe só se inequívoca (REsp → STJ, ADI → STF); súmula sem tribunal explícito não liga |
| Órgãos | lista fechada de siglas e nomes (`emitida_por`) | Sigla ambígua sozinha é ignorada (TRF sem região) |
| Obras | referências ABNT e ISBN (`cita`, `exemplar_de`) | Só em seções Referências, Bibliografia ou Obras citadas; ISBN com dígito verificador válido |
| Pessoas | autores no frontmatter e em referências (`autor_de`) | Homônimos não são fundidos sem ISBN ou obra em comum |

Toda aresta guarda: **trecho de origem, regra, versão da regra, versão do
Prometeu e posição (início e fim)**.

"Documentos relacionados" são **calculados na consulta** por entidades em comum
(Jaccard) e não são gravados.

**Fora da ontologia:** `conceito` e arestas `revoga`/`altera`, porque exigem
interpretação. IAs plugadas poderão propor isso depois, em camada separada e
marcada como proposta.

**Medição.** Corpus anotado em `tests/fixtures/grafo/`: atos oficiais e decisões
sem proteção autoral (Lei 9.610/1998, art. 8º, IV) mais textos sintéticos com
armadilhas. Precisão **≥ 98% por regra** é exigida no gate G. A cobertura é
reportada, com meta **≥ 90%** para normas e julgados. Queda de precisão em
relação à versão anterior falha o CI.

## 8. Índice SQLite

Só o módulo `sqlite3` da stdlib. Na inicialização, checa se FTS5 existe; sem ele,
`INDEX_FTS5_MISSING`.

| Tabela | Conteúdo |
| --- | --- |
| `meta` | versão do esquema, versão do Prometeu |
| `arquivos` | caminho relativo, mtime, tamanho, sha256 |
| `nos` | id, tipo, título, nota, âncora, atributos (JSON) |
| `arestas` | origem, destino, tipo, trecho_origem, regra, regra_versao, prometeu_versao, inicio, fim, arquivo; índices por origem e por destino |
| `trechos_fts` | FTS5, tokenizador `unicode61 remove_diacritics` |
| `diagnosticos` | avisos e erros da indexação |

**Incremental:**

- Compara `mtime` e tamanho; calcula hash só do que mudou.
- Por arquivo, numa transação: apaga o derivado e regrava.
- Entidades compartilhadas só são removidas quando ficam sem arestas.
- Notas de entidade são regeneradas respeitando a proteção por hash.
- Mudança de versão do esquema reconstrói sozinha (aviso `INDEX_SCHEMA_REBUILT`).
- `--rebuild` força a reconstrução.
- Teste obrigatório: índice incremental == índice feito do zero.

**Consultas:**

| Consulta | Implementação |
| --- | --- |
| `buscar` | FTS5 com BM25 e `snippet`, filtros por tipo e tag |
| `vizinhanca` | CTE recursiva até 3 saltos, nos dois sentidos, com limite de nós |
| `caminho` | BFS bidirecional até 6 saltos, com a origem de cada aresta |
| `relacionados` | Jaccard sobre entidades em comum |

**Concorrência:** modo WAL. Só o indexador escreve, protegido por arquivo de
trava (`INDEX_LOCKED`). MCP e app web abrem o banco em somente leitura.

## 9. Supervisão portátil

No POSIX nada muda: `SIGALRM`, `RLIMIT_CPU`/`RLIMIT_AS`, RSS por `/proc` ou
`libproc`, grupo de processos, `pass_fds`. A extração do supervisor para
`supervision/` é a **primeira mudança** e não altera comportamento.

Todo parsing hostil (PDF, ZIP e XML de EPUB/DOCX) vai para um worker genérico,
`prometeu.worker`, que devolve o `SemanticDocument` em JSON com tamanho máximo.
O processo principal só exporta, valida e publica.

| Controle | POSIX | Windows (Job Object via `ctypes`) |
| --- | --- | --- |
| Memória | `RLIMIT_AS` + amostragem de RSS | `JOB_OBJECT_LIMIT_PROCESS_MEMORY` (rígido, mais forte que amostragem) |
| CPU | `RLIMIT_CPU` | `JOB_OBJECT_LIMIT_PROCESS_TIME` |
| Tempo de parede | supervisor confere a cada 20 ms | supervisor confere a cada 20 ms e chama `TerminateJobObject` |
| Supervisor morre | grupo de processos | `KILL_ON_JOB_CLOSE` |
| Filhos proibidos | limites do grupo | `ACTIVE_PROCESS_LIMIT = 1` |
| Entrega do arquivo | `pass_fds` | caminho do snapshot privado, conferido por SHA-256 |

Regras:

- O worker **não lê nada antes do pedido** no stdin, e o pedido só é enviado
  depois que o processo está preso no Job.
- No Windows, o prazo global é verificado entre etapas, com limite por etapa.
- Publicação: `os.link` funciona no NTFS e não sobrescreve, mas não há
  verificação por `dir_fd`. **Essa diferença será declarada no `SECURITY.md`.**
- Sem mecanismo de supervisão disponível, a ingestão **recusa** com
  `SUPERVISION_UNAVAILABLE`. Nunca roda sem limites.
- O resultado informa os mecanismos aplicados.
- Testes no CI `windows-latest`: estouro de memória, laço de CPU, tempo de
  parede, supervisor morto mata o worker, criação de filho bloqueada.
- Desktop Tauri no Windows fica fora desta fase (depende de sidecar).

## 10. Servidor MCP

```text
prometeu mcp serve --vault <caminho> [--permitir-ingestao]
```

- SDK oficial `mcp` (FastMCP), no extra `[mcp]` travado por hash.
- Transporte **stdio**. Logs só no stderr.
- Ao iniciar, faz indexação incremental; depois, só leitura.

| Ferramenta | Limites |
| --- | --- |
| `buscar` | 20 por página (máx. 50), trecho de 200 caracteres |
| `ler_nota` | 4.000 caracteres por página, com cursor |
| `vizinhanca` | até 3 saltos, até 100 nós |
| `caminho` | até 6 saltos |
| `listar_entidades` | paginada |
| `listar_tags` | paginada |
| `estatisticas` | contagens |

Todas marcadas como somente leitura. `ingerir` existe **só** com
`--permitir-ingestao` e aceita **um nome de arquivo** em `_entrada/`. Barra ou
`..` no nome: `MCP_INGEST_NAME_INVALID`. Opção desligada: `MCP_INGEST_DISABLED`.
A IA nunca informa caminho arbitrário.

Respostas em JSON compacto, com `proxima_pagina` quando há mais itens.

Clientes previstos: Claude Code, Claude Desktop, Codex e Hermes. A sintaxe
exata de configuração de cada um é verificada no gate H e documentada no README.

## 11. App web

`prometeu graph serve`: escuta só em `127.0.0.1`, em porta livre, e abre o
navegador.

**Segurança:**

- Token aleatório de 32 bytes na URL inicial; a aba o guarda na memória e o
  envia em cabeçalho próprio.
- Checagem do cabeçalho `Host` (contra DNS rebinding).
- Sem CORS. Cabeçalho próprio + token fecham o CSRF.
- Markdown exibido no painel é hostil: HTML bruto desligado e sanitização.
- CSP estrita; sem CDN nem fonte externa. Links para GitHub e portfólio só
  abrem em outra aba.

**Upload** (`POST /api/upload`): até 50 MiB; formato verificado pelo conteúdo
(`%PDF-`; ZIP com `mimetype` `application/epub+zip`; ZIP com
`word/document.xml`). O arquivo vai para `_entrada/` e passa pela ingestão
supervisionada; o status sai em `/api/ingestoes/<id>`.

Outras rotas: grafo (nós e arestas, com filtros), nó/nota, buscar, estatisticas,
config.

**Front:** React + Vite + sigma.js + graphology (ForceAtlas2 em worker),
compilado no build e embutido no pacote Python, servido pelo `http.server`.

**Páginas** (conforme `docs/design/wireframe-app.svg`):

| Página | Conteúdo |
| --- | --- |
| Início | Logo; menu de vidro com Upload (balão com os formatos aceitos), Acessar conhecimento, Conectar com IA, Configurações, Termos de uso; grafo ao fundo; rodapé com GitHub e portfólio |
| Conhecimento | Grafo em tela cheia; hover destaca vizinhos e mostra título e metadados; busca; filtros por tipo e tag; painel lateral com o Markdown |
| Conectar com IA | Trechos prontos por cliente, com o caminho do vault |
| Configurações | Vault (só exibição), `--watch`, limite de upload, reduzir transparência |
| Termos | Tudo local, sem conta, sem telemetria, sem cookies; preferências no armazenamento local do navegador; pela LGPD o controlador é o próprio usuário; sem alegar certificação ISO |

**Identidade visual.** Kit do Figma "Minimal Landing Page Design" (file key
`hScNkSPlkrYjCS1liyyJcl`) com glassmorphism:

- Degradê suave nos verdes do kit.
- Painéis de vidro: branco translúcido, desfoque, borda clara, sombra do kit;
  o grafo fica visível atrás.
- Contraste WCAG AA. Painéis sólidos com `prefers-reduced-transparency`.
- Desfoque limitado por desempenho (teste de 10 mil nós com painéis abertos).

Ícones do kit (frame `Icons`, nó `2:587`):

| Uso | Ícone |
| --- | --- |
| Upload | `Document add` |
| Conhecimento | `Layers` |
| Conectar com IA | `Link` |
| Configurações | `Settings` |
| Termos | `Lock check` |
| Grafo | `Search`, `Filter`, `Eye`/`Hide`, `Expand` |
| Estados | `Danger`, `Loading`, `Check` |

GitHub usa o logo oficial; o portfólio usa o ícone do Gabriel. Antes de exportar
qualquer ativo, conferir a licença do arquivo Figma (provável CC BY 4.0) e
registrar a atribuição em `NOTICE`.

> **Histórico.** O trecho acima é a versão de 2026-12-13. Ele previa exportar os
> ícones do kit com atribuição CC BY 4.0. Foi substituído pela decisão de
> 2026-12-17 abaixo.

**Decisão de 2026-12-17 (base visual do gate I, decisão do Gabriel).**

- A licença do kit "Minimal Landing Page Design" é **desconhecida**. O kit é
  só **base e inspiração**. Nenhum ativo (SVG, imagem, ilustração, fonte) é
  exportado ou copiado dele. Cores e escalas são fatos de design, usados como
  ponto de partida.
- Por isso não há atribuição de ativos. O `NOTICE` da raiz registra o kit como
  base e declara "sem ativos copiados".
- Ícones: pacote aberto `lucide-react` (ISC), não os ícones do kit. A tabela de
  ícones acima passa a valer como **mapa de uso** com os nomes do lucide
  equivalentes, a escolher na implementação. Logo do GitHub: simple-icons (CC0)
  ou omitido.
- Estilo: glassmorphism (vidro branco translúcido, desfoque, borda clara,
  sombra suave, degradê verde de fundo, grafo visível atrás).
  `prefers-reduced-transparency` e `prefers-reduced-motion` → painéis sólidos e
  sem animação. Contraste WCAG AA.
- Fontes: sem CDN. Se precisar de fonte, pacote `@fontsource` (OFL), empacotado.
- Dependências npm: autorizadas pelo Gabriel para o plano (I3, I4, I8, I9, I12),
  travadas por `package-lock.json`.
- Paleta lida no Figma (página Style Guide): primária `#28CB8B`; secundária e
  texto escuro `#263238`; verdes shade `#43A046`, `#388E3B`, `#237D31`,
  `#1B5E1F`, `#103E13`; verdes tint `#66BB69`, `#81C784`, `#A5D6A7`, `#C8E6C9`,
  `#E8F5E9`; aviso `#FBC02D`; erro `#E53835`; sucesso `#2E7D31`; info
  `#2194F3`; neutros `#4D4D4D`, `#717171`, `#89939E`, `#ABBED1`, `#F5F7FA`,
  `#FFFFFF`; sombras `#ABBED1` em 2/4/6/8/16 px, opacidade 30–60%.
- Fonte completa da decisão: `C:/Users/Atlas/r_code/prometeu-tarefas/design-base-kit.md`
  (fora do repositório).

## 12. Erros e códigos

Mensagens em português. Os códigos de saída 1–6 existem hoje; 7–9 são novos.

| Exit | Categoria | Códigos novos |
| --- | --- | --- |
| 2 | `InputError` | `INPUT_FORMAT_UNKNOWN`, `INPUT_TOO_LARGE`, `VAULT_PATH_OUTSIDE`, `VAULT_NOT_FOUND`, `VAULT_FS_UNSUPPORTED` (sistema de arquivos sem hardlink), `VAULT_PATH_TOO_LONG` (caminho longo no Windows), `MCP_INGEST_DISABLED`, `MCP_INGEST_NAME_INVALID` |
| 3 | `UnsupportedDocumentError` | `EPUB_DRM`, `EPUB_FIXED_LAYOUT`, `DOCX_UNSUPPORTED_CONTENT` |
| 4 | `ExtractionError` | `EPUB_MALFORMED`, `DOCX_MALFORMED`, `ZIP_LIMIT`, `XML_DTD_FORBIDDEN`, `XML_MALFORMED`, `XML_LIMIT`, `SUPERVISION_UNAVAILABLE`, `DOCUMENT_JSON_LIMIT`, `DOCUMENT_JSON_INVALID`, `WORKER_TIMEOUT`, `WORKER_MEMORY_LIMIT`, `WORKER_CPU_LIMIT`, `WORKER_IPC_LIMIT`, `WORKER_FAILED`, `WORKER_PROTOCOL` |
| 5 | `ExportError` | `MARKDOWN_FRONTMATTER_INVALID`, `EPUB_UNSUPPORTED_BLOCK`, `EPUB_UNSUPPORTED_INLINE`, `MARKDOWN_UNSUPPORTED_BLOCK` (bloco desconhecido ou lista com mais de 32 níveis no exportador Markdown) |
| 6 | `ValidationError` | `MARKDOWN_TEXT_MISMATCH`, `MARKDOWN_ANCHOR_INVALID` |
| 7 | `VaultConflictError` (nova) | `VAULT_NOTE_EDITED`, `VAULT_ID_COLLISION`, `VAULT_ATTACHMENT_INVALID` (anexo em preparo ausente, com SHA diferente ou grande demais), `VAULT_NOTE_LOCKED` (nota bloqueada por outro programa ou somente leitura) |
| 8 | `GraphIndexError` (nova) | `INDEX_FTS5_MISSING`, `INDEX_LOCKED`, `INDEX_CORRUPT` |
| 9 | Lote parcial | `ingest` de pasta com falhas; relatório por arquivo |

**Avisos** (não falham): `LINK_TARGET_MISSING`, `TABLE_AS_HTML`,
`INDEX_SCHEMA_REBUILT`, `DOCX_MACROS_IGNORED` (macros nunca são executadas nem
copiadas), `DOCX_TRACKED_CHANGES`, `INPUT_EXTENSION_MISMATCH`, `LINK_DROPPED`,
`IMAGE_UNSUPPORTED` (imagem fora dos tipos aceitos: o `alt` é preservado),
`VAULT_BACKUP_SAVED` (cópia da nota anterior gravada em `.prometeu/backup/`).

O registro código → categoria fica em `src/prometeu/document/codes.py`
(`NEW_ERROR_CODES`, `NEW_WARNING_CODES`). Os prefixos `WORKER_*` são os do
supervisor do worker genérico `prometeu.worker`. Nomes de entrada ZIP inseguros
e ZIP criptografado usam `ZIP_LIMIT`.

Regras mantidas: logs nunca com texto do documento; exceções nunca escapam;
`NOT_RUN` nunca vira `PASSED`.

## 13. Compatibilidade

- `prometeu convert` fica **idêntico**: argumentos, saída, códigos; só PDF.
- Os **130 testes atuais passam sem edição**. Se for preciso mudar um teste
  antigo, o refactor está errado.
- A extração do supervisor para fora de `pdfplumber_adapter.py` é feita
  **primeiro, sozinha**, sem mudança de comportamento.
- Bridges do desktop e app Tauri ficam intocados.
- Versão `0.1.0` → `0.2.0`.

## 14. Testes

- Geradores `tests/support/epub.py` e `tests/support/docx.py`, com `zipfile` e
  XML da stdlib. PDF só de imagem para a recusa.
- **Fixtures hostis**, cada uma com código afirmado: bomba de ZIP, entrada `../`,
  DTD e entidade externa, `encryption.xml`, macro, extensão trocada, arquivo
  acima do limite.
- Unitários por regra de grafo, mais o corpus anotado (seção 7).
- Equivalência: índice incremental == índice do zero.
- "Texto que entra é texto que sai" nos três formatos.
- MCP testado com cliente real do SDK, por stdio.
- Front: Vitest + Playwright (só desenvolvimento), falhando com **qualquer
  requisição fora de 127.0.0.1**.
- CI inclui `windows-latest`.
- Nenhum documento real no repositório.

## 15. Gates

**Critérios comuns a todo gate:** `ruff`, `mypy --strict` e `pytest` verdes em
Ubuntu, Windows e macOS; `convert` e os 130 testes intactos; e2e com arquivos
gerados; `docs/execution-status.md` atualizado.

| Gate | Entrega | Critérios específicos |
| --- | --- | --- |
| F — Ingestão | `prometeu ingest <arquivo\|pasta> --vault` | Supervisão no Windows **primeiro**; PDF, EPUB e DOCX; frontmatter de proveniência; idempotência por hash; recusas com código (PDF escaneado, EPUB com DRM, DOCX corrompido); publicação atômica; notas abrem no Obsidian com headings e âncoras válidas |
| G — Grafo | `prometeu index [--watch]` | SQLite + FTS5; regras da seção 7; notas de entidade; toda aresta com origem; precisão ≥ 98% por regra; nota editada nunca sobrescrita; rebuild gera o mesmo grafo; o grafo do Obsidian mostra as mesmas ligações |
| H — MCP | `prometeu mcp serve` | Sete ferramentas + ingestão opcional; testado com cliente real; paginação e tetos; recusa fora de `_entrada/`; README para Claude Code, Claude Desktop, Codex e Hermes |
| I — Interface | `prometeu graph serve` | App completo do wireframe; loopback + token; zero requisição externa verificada; `npm` lint, typecheck e test verdes; fluidez com 10 mil nós |

## 16. Alternativas descartadas

| Alternativa | Motivo |
| --- | --- |
| Kuzu | Projeto arquivado em 2025 |
| Neo4j | Servidor Java, licença GPL; contraria o local-first |
| Embeddings e LLM no núcleo | Fora do princípio determinístico; plugável depois |
| Docling | Modelos de visão, download de GBs; pode voltar como plugin de OCR |
| MarkItDown como principal | Caixa-preta; fica como alternativa plugável |
| Wikilinks dentro do texto dos documentos | Alteraria o texto; ligações ficam nas notas de entidade |
| Vault próprio | O Harness Brain já existe; usa subpasta `prometeu/` |
| Interface só no Tauri | Não cobre Windows sem sidecar; app web serve todos |
| force-graph e cytoscape | Escala (force-graph) e visual de diagrama (cytoscape) |
| MCP próprio | O SDK oficial já existe |
| "Fallback" sem limites no Windows | Quebraria a regra de nunca rodar sem supervisão |
| Identidade RESENDE e tons de cinza | Escolhido o kit do Figma |

## 17. Pendências

- URL do portfólio (rodapé do app).
- Licença do kit Figma e ícone do portfólio, antes de exportar ativos.
- Sintaxe exata da configuração MCP de cada cliente (verificada no gate H).
- Sincronização do vault no Ubuntu do SSD.
- Plugin Superpowers não instalado no Windows; o fluxo (brainstorming → plano →
  execução) segue à mão.
