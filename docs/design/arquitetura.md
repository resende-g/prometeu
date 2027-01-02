# Prometeu — arquitetura dos gates G, H e I

Data: 2026-12-14. Status: **proposta do arquiteto**, aguardando revisão do Gabriel.
Base: `main` em `e736dbb` (versão 0.2.1, gate F fechado).

## 1. Objetivo e relação com o design aprovado

Este documento detalha **como** construir o grafo (G), o servidor MCP (H) e a interface
web (I) descritos em `docs/design/grafo-mcp.md` (o "design"). Ele **não muda decisões**:
onde houver conflito, o design prevalece. Tudo o que diverge dele, ou que ele não diz e
precisa de decisão, está na seção 9 como proposta (P1, P2...) e só vale depois de aprovado.
Detalhes visuais (cores, tipografia, animação) ficam em `docs/design/ui-ux.md`.

Fixos (decisões D1–D12): SQLite + FTS5 como índice **derivado** do Markdown, que é a fonte
da verdade; ontologia da seção 7 do design; MCP somente leitura por padrão; sigma.js +
graphology; escrita só em `brain/prometeu/` e `.prometeu/`; sem rede, sem telemetria, sem
embeddings nem LLM no núcleo.

"Grafo sináptico" aqui significa: cada ligação entre dois nós é uma **sinapse** com tipo
e **peso**, e cada sinapse é a soma de **ocorrências** rastreáveis (arquivo, trecho,
posição, regra, versão da regra, versão do Prometeu).

## 2. Camadas e pacotes

| Pacote | Existe? | Papel |
| --- | --- | --- |
| `document/` | sim | Modelo, contratos (`contracts.py`, `ingest.py`), registro de códigos (`codes.py`) |
| `supervision/` | sim | `PosixSupervisor`, `WindowsSupervisor`, `select_supervisor()` |
| `extraction/`, `structure/`, `cleaning/`, `conversion/` | sim | Leitura hostil (só no worker) |
| `markdown/` | sim | `MarkdownNoteExporter`, validador, `frontmatter` (`parse`, `parse_tolerant`) |
| `vault/` | sim | `VaultLayout`, `publish_document`, proteção por hash, backup |
| `epub/`, `validation/` | sim | Caminho `convert`, intacto |
| `graph/` | **novo (G)** | Parser de nota, regras, indexador, store SQLite, consultas, notas de entidade |
| `mcp/` | **novo (H)** | Servidor FastMCP; único lugar que importa o SDK `mcp` |
| `web/` | **novo (I)** | `http.server` em loopback, API, front compilado em `web/static/` |
| `application/` | sim | Casos de uso (`IngestPipeline`, `ConversionPipeline`); ganha `IndexPipeline` |
| `cli/` | sim | Argumentos e apresentação; ganha `index`, `mcp serve`, `graph serve` |

```mermaid
flowchart TD
    CLI[cli] --> APP[application]
    CLI -. import tardio .-> MCP[mcp]
    CLI -. import tardio .-> WEB[web]
    MCP --> CONS["graph.consultas<br/>(ConsultasGrafo)"]
    WEB --> CONS
    MCP --> APP
    WEB --> APP
    APP --> GRAPH[graph]
    APP --> VAULT[vault]
    APP --> SUP[supervision]
    APP --> CONV["conversion, extraction,<br/>structure, cleaning"]
    GRAPH --> CONS
    GRAPH --> VAULT
    GRAPH --> MD[markdown]
    VAULT --> MD
    CONV --> SUP
    SUP --> DOC[document]
    CONV --> DOC
    MD --> DOC
    VAULT --> DOC
    GRAPH --> DOC
    CONS --> DOC
```

Regras de dependência (verificadas por um teste de importação via `ast`,
`tests/unit/test_camadas.py`, sem dependência nova):

1. `document` não importa nenhum outro pacote do Prometeu.
2. `graph` importa só `document`, `markdown` e `vault`. **Nunca** `conversion`,
   `extraction`, `supervision` nem `application`: o indexador lê Markdown, não documentos
   hostis (design, seção 4, item 3).
3. `mcp` e `web` importam só `graph.consultas` (o Protocol e o tipo de resultado), os
   limites em `graph.limites`, `document` e `application` (ingestão opcional/upload).
   Nunca `graph.store` nem `sqlite3` diretamente.
4. O SDK `mcp` só é importado dentro de `prometeu.mcp`; `cli` o importa tardiamente, e
   `import prometeu` sem o extra continua funcionando (teste).
5. `web` não tem dependência Python nova: `http.server`, `json`, `secrets`, `hmac`.

## 3. Contratos entre camadas

Esboço; nomes finais saem do plano de cada gate. Todos os dataclasses são
`@dataclass(frozen=True, slots=True)`, como em `document/ingest.py`.

### 3.1 Ingestão → vault (já existe; o arquivo é o contrato)

O contrato é a **nota publicada** em `prometeu/documentos/<slug>-<8 hex>.md`, não um objeto
Python. Campos que o indexador usa:

| Campo | Origem no código | Uso no grafo |
| --- | --- | --- |
| `prometeu: 1` | `FORMAT_VERSION` | Reconhece nota gerada; outro valor → tratada como nota do usuário |
| `tipo: documento` | exportador | Tipo do nó |
| `id: doc-<8 hex>` | `source.sha256[:8]` | Id estável do nó `documento` |
| `titulo`, `autores`, `idioma` | exportador | Título do nó; `autor_de` (pessoas) |
| `origem.{arquivo,formato,sha256}` | `SourceFile` | Atributos (nunca caminho pessoal) |
| `tags` | usuário | `marcado_com` |
| corpo até `%% prometeu:usuario %%` | `SENTINEL` | Trechos com âncora `^p-`, `^t-`, `^i-` (`Anchors`) |
| corpo depois da sentinela | usuário | Indexado como trechos sem âncora (P3) |

Quem valida: o exportador e o validador do gate F garantem o formato na escrita; o
indexador **revalida tudo na leitura**, porque o arquivo pode ter sido editado por qualquer
programa (seção 6).

### 3.2 Vault → grafo (parser, `graph/parser.py`)

```python
class Origem(StrEnum):
    PROMETEU = "prometeu"   # nota de documento gerada (prometeu/documentos/)
    ENTIDADE = "entidade"   # nota de entidade gerada pelo indexador
    USUARIO = "usuario"     # qualquer outra nota .md do vault

@dataclass(frozen=True, slots=True)
class Trecho:
    ancora: str           # "p-0001" (da nota) ou "b-0007" (sintética, P3)
    bloco: str            # "paragrafo" | "tabela" | "item" | "titulo"
    texto: str            # texto plano: sem sintaxe e sem escape Markdown
    secao: str | None     # id local da seção ("s-0003")
    linha: int            # 1-based; só para diagnóstico

@dataclass(frozen=True, slots=True)
class Link:
    alvo: str             # como escrito, sem "|apelido"; nunca resolvido aqui
    ancora_alvo: str | None
    trecho: str           # âncora do trecho de origem
    inicio: int           # posição em code points dentro de Trecho.texto
    fim: int
    forma: str            # "wikilink" | "markdown" | "embed"

@dataclass(frozen=True, slots=True)
class NotaLida:
    caminho: str          # relativo ao vault, "/", NFC
    sha256: str
    id: str               # id do nó documento (seção 4.2)
    origem: Origem
    titulo: str
    frontmatter: Mapping[str, object]   # só chaves conhecidas e validadas
    tags: tuple[str, ...]
    secoes: tuple[Secao, ...]           # (id local, nível 1-6, título, pai)
    trechos: tuple[Trecho, ...]
    links: tuple[Link, ...]
    diagnosticos: tuple[Diagnostic, ...]

class LeitorNota(Protocol):
    def ler(self, caminho: str, dados: bytes, limites: LimitesIndice) -> NotaLida: ...
```

O parser reaproveita `markdown.frontmatter.parse_tolerant` e a lógica de "desescape" do
validador. Recebe **bytes já lidos** (o indexador lê com limite) e nunca abre arquivo.
Valida: UTF-8, tamanho, número de trechos/links (`LimitesIndice`), âncoras únicas.

Valores padrão de `LimitesIndice` (proposta, parte de P9; exceder é determinístico):

| Limite | Padrão | Ao exceder |
| --- | --- | --- |
| `max_nota_bytes` | 4 MiB (o gate F gera notas bem menores) | nota não indexada, aviso `INDEX_LIMIT` |
| `max_trechos` por nota | 20.000 | idem |
| `max_links` por nota | 5.000 | os primeiros 5.000 na ordem do texto; aviso `INDEX_LIMIT` |
| `max_ocorrencias` por nota e regra | 10.000 | idem, por regra |
| `max_titulo` (título/rótulo de nó) | 300 caracteres | cortado em limite de caractere, com `…` |
| `max_trecho_fts` | 8.000 caracteres por trecho no FTS | cortado; o trecho completo segue no Markdown |
| "Citado em" por nota de entidade | 500 itens | os 500 primeiros por documento+âncora e a linha "… e mais N" |
| orçamento de tempo das regras | 2 s por nota | nota não indexada, aviso `INDEX_LIMIT` |

### 3.3 Grafo → store (`graph/modelo.py`, `graph/regras/`, `graph/store.py`)

```python
@dataclass(frozen=True, slots=True)
class Evidencia:
    arquivo: str          # caminho relativo
    trecho: str           # id do nó trecho (ou "<doc>#@autores" para frontmatter)
    inicio: int
    fim: int
    regra: str
    regra_versao: int
    prometeu_versao: str

@dataclass(frozen=True, slots=True)
class No:
    id: str
    tipo: TipoNo          # StrEnum com os 10 tipos da seção 7
    titulo: str           # para entidades: derivado da chave canônica, nunca do texto
    arquivo: str | None   # None para entidade compartilhada
    ancora: str | None
    atributos: Mapping[str, str | int | tuple[str, ...]]

@dataclass(frozen=True, slots=True)
class Aresta:            # uma OCORRÊNCIA
    origem: str
    destino: str
    tipo: TipoAresta      # StrEnum com os 10 tipos da seção 7
    evidencia: Evidencia

@dataclass(frozen=True, slots=True)
class Sinapse:           # AGREGADO derivado das ocorrências (P1)
    origem: str
    destino: str
    tipo: TipoAresta
    ocorrencias: int      # o peso
    documentos: int       # notas distintas que sustentam a sinapse

@dataclass(frozen=True, slots=True)
class Extracao:
    nos: tuple[No, ...]
    arestas: tuple[Aresta, ...]
    diagnosticos: tuple[Diagnostic, ...]

class RegraGrafo(Protocol):
    nome: str             # "normas"
    versao: int           # sobe a cada mudança de comportamento
    def extrair(self, nota: NotaLida) -> Extracao: ...   # P2: o design devolve Iterable[Aresta]
```

Regras são **puras**: sem E/S, sem estado entre notas, saída ordenada. Quem valida: o
indexador confere que toda `Aresta` tem `Evidencia` com trecho existente na nota e
`inicio < fim <= len(texto)`; violação é bug (teste), não aviso. O store só aceita dados
por parâmetros ligados (`?`), nunca SQL montado com texto.

### 3.4 Store → consultas (`graph/consultas.py`)

```python
@dataclass(frozen=True, slots=True)
class Pagina(Generic[T]):
    itens: tuple[T, ...]
    proxima_pagina: str | None     # cursor opaco
    limite_aplicado: int           # pedido acima do teto é reduzido ao teto

class ConsultasGrafo(Protocol):
    def buscar(self, consulta: str, *, tipos: frozenset[TipoNo] = frozenset(),
               tag: str | None = None, limite: int = 20,
               cursor: str | None = None) -> Pagina[ResultadoBusca]: ...
    def ler_nota(self, id: str, *, cursor: str | None = None) -> PaginaNota: ...
    def vizinhanca(self, id: str, *, saltos: int = 1,
                   tipos_aresta: frozenset[TipoAresta] = frozenset(),
                   limite: int = 50, cursor: str | None = None) -> Subgrafo: ...
    def caminho(self, origem: str, destino: str, *,
                saltos_max: int = 4) -> Caminho | None: ...
    def relacionados(self, id_documento: str, *,
                     limite: int = 10) -> tuple[Relacionado, ...]: ...
    def listar_entidades(self, tipo: TipoNo, *, prefixo: str | None = None,
                         ordem: str = "peso", limite: int = 50,
                         cursor: str | None = None) -> Pagina[ResumoEntidade]: ...
    def listar_tags(self, *, limite: int = 50,
                    cursor: str | None = None) -> Pagina[ResumoTag]: ...
    def estatisticas(self) -> Estatisticas: ...
    def subgrafo(self, filtro: FiltroGrafo, *, limite_nos: int) -> Subgrafo: ...  # só web
```

- Implementação única `ConsultasSQLite`, aberta com `file:<indice>?mode=ro` (`uri=True`),
  `PRAGMA query_only=ON`, `PRAGMA trusted_schema=OFF`.
- **Quem valida:** `ConsultasGrafo` é a **última linha de defesa** de todos os tetos
  (constantes em `graph/limites.py`); MCP e web validam o formato antes, mas não podem
  afrouxar nada. Tipo errado, id malformado ou cursor inválido → `QUERY_INVALID` /
  `QUERY_CURSOR_INVALID`.
- **Cursor opaco:** `base64url(JSON canônico)` com `{v, consulta: sha256 dos parâmetros
  normalizados, geracao, chave: última chave de ordenação}`, até 512 bytes. Paginação por
  chave (keyset), nunca `OFFSET`. `geracao` é um contador em `meta` incrementado a cada
  commit do indexador; se mudou, `QUERY_CURSOR_STALE` (o cliente refaz a consulta). Sem
  HMAC: o cursor não dá acesso a nada além da própria consulta e é validado campo a campo.
- Ordem total e determinística em toda lista (desempate por `id`).
- Tempo: cada consulta tem prazo via `set_progress_handler` (`QUERY_TIMEOUT`).

### 3.5 Consultas → MCP (`mcp/server.py`, `mcp/ferramentas.py`)

Tudo JSON compacto (`separators=(",", ":")`), `ensure_ascii=False`, todas as ferramentas
com `readOnlyHint: true` (exceto `ingerir`). Erros voltam como resultado de ferramenta com
`isError: true` e corpo `{"codigo": "...", "mensagem": "..."}`. Teto global de resposta:
**32 KiB** serializados (P9); acima disso a lista é cortada e `proxima_pagina` aponta para o
resto.

| Ferramenta | Entrada (JSON Schema resumido) | Saída |
| --- | --- | --- |
| `buscar` | `consulta: string 1..200`, `tipos?: [enum]`, `tag?: string`, `limite?: 1..50 (20)`, `cursor?` | `{itens:[{id,tipo,titulo,nota,ancora,trecho≤200,pontuacao}],proxima_pagina}` |
| `ler_nota` | `id: string` (documento ou trecho), `cursor?` | `{id,titulo,caminho,tipo,tags,texto≤4000,proxima_pagina}` |
| `vizinhanca` | `id`, `saltos?: 1..3 (1)`, `tipos_aresta?: [enum]`, `limite?: 1..100 (50)`, `cursor?` | `{centro,nos:[{id,tipo,titulo,distancia}],arestas:[{origem,destino,tipo,peso,intensidade}],truncado,proxima_pagina}` |
| `caminho` | `origem`, `destino`, `saltos_max?: 1..6 (4)` | `{encontrado,passos:[{origem,destino,tipo,evidencia:{nota,ancora,inicio,fim,regra,regra_versao}}]}` |
| `listar_entidades` | `tipo: norma\|julgado\|orgao\|obra\|pessoa\|url`, `prefixo?`, `ordem?: peso\|nome`, `limite?: 1..100 (50)`, `cursor?` | `{itens:[{id,titulo,documentos,ocorrencias}],proxima_pagina}` |
| `listar_tags` | `limite?: 1..100 (50)`, `cursor?` | `{itens:[{tag,documentos}],proxima_pagina}` |
| `estatisticas` | — | `{nos_por_tipo,arestas_por_tipo,arquivos,avisos_por_codigo,indice:{esquema,prometeu,geracao}}` |
| `ingerir` (só com `--permitir-ingestao`) | `nome: string` (sem `/`, `\`, `..`) | `{status,nota?,codigo?}` |

`proxima_pagina` é `null` quando não há mais itens, sempre presente. `caminho` devolve **um**
caminho mínimo (desempate lexicográfico pela sequência de ids). Conteúdo vindo de
documento só aparece em `titulo`, `trecho` e `texto` (seção 6, ameaça T6).

### 3.6 Consultas → web (`web/server.py`, `web/api.py`)

Todas as rotas `/api/*` exigem o cabeçalho `X-Prometeu-Token` (comparação com
`hmac.compare_digest`) e `Host` igual a `127.0.0.1:<porta>`. Estáticos (`/`, `/assets/*`)
não exigem token: não contêm dados do vault.

| Rota | Parâmetros | Resposta 200/202 (resumo) |
| --- | --- | --- |
| `GET /api/config` | — | `{vault,watch,limite_upload_bytes,versao,pode_trocar_vault,movel}`; `movel` é verdadeiro no aplicativo de celular |
| `GET /api/grafo` | `tipos`, `tipos_aresta`, `tag`, `intensidade_min` (0–1, passo 0,05), `foco`, `saltos≤3`, `limite_nos≤10000 (2000)` | `{nos:[{id,tipo,titulo,grau,peso}],arestas:[{origem,destino,tipo,ocorrencias,intensidade}],parcial,total_nos,total_arestas,geracao}` |
| `GET /api/no/<id>` | `cursor` | `{no,atributos,texto≤4000,proxima_pagina,evidencias≤50,relacionados≤10}` |
| `GET /api/nota/<id>` | — | `{id,titulo,tipo,caminho,tags,propriedades:[{nome,valor}],texto,links:[{alvo,id,titulo}],cortada}`: o Markdown do arquivo, para o leitor (`web/leitor.py`). O caminho vem do índice e é conferido (dentro do vault, `.md`, sem link simbólico nem junção); arquivo ausente ou ilegível é 404 `NOTE_UNAVAILABLE`; `texto` até 1 milhão de caracteres |
| `GET /api/buscar` | `q`, `tipos`, `tag`, `limite≤50`, `cursor`, `prefixo` | igual a `buscar` do MCP; com `prefixo=1`, o último termo casa com o começo das palavras (busca enquanto se digita) |
| `GET /api/estatisticas` | — | igual a `estatisticas` |
| `GET /api/anexo/<doc>/<nome>` | — | bytes da imagem; nome validado por `is_safe_attachment_name` |
| `POST /api/upload` | corpo cru `application/octet-stream`, `X-Prometeu-Nome`, `Content-Length ≤ 50 MiB` | 202 `{id}` |
| `GET /api/ingestoes/<id>` | — | `{estado: na_fila\|processando\|concluida\|falhou, codigo?, nota?}` |
| `GET /api/entrada-automatica` | — | `{ligada,processando,convertidas,recentes≤5:[{nome,nota}],falhas≤20:[{nome,codigo}],total_falhas}` |
| `POST /api/entrada-automatica/<ação>` | `ligar`, `desligar` ou `tentar` | o mesmo estado, depois da ação |
| `GET /api/editor` | `caminho` (em `prometeu/notas/`) | `{caminho,versao,titulo,pasta,tags,propriedades:[{nome,valor}],mantidas,canvas,texto}`; `mantidas` são as chaves do frontmatter que o editor preserva sem mostrar |
| `POST /api/editor` | JSON `{caminho\|null,versao,titulo,pasta,tags,propriedades,canvas,texto,forcar}`, nota até 4 MiB | `{caminho,versao,titulo,pasta,id,copia,links_atualizados}`; 409 `NOTE_CHANGED` se o arquivo mudou no disco |
| `GET /api/editor/pastas` | — | `{pastas}` de `prometeu/notas/` |
| `GET /api/editor/ligar` | `q` | `{notas≤20:[{alvo,titulo,pasta}]}`: `alvo` é o que vai em `[[...]]`, o nome mais curto sem ambiguidade |
| `GET /api/acetes` | — | `{conectado,problema,versao,coletas:[{id,rota,fonte,criada_em,registros,por_baixar,coletando,recebida}],recebendo,ultimo}`. Desconectado, não procura o Acetes. `recebendo` tem o andamento (`coletas` vem vazia enquanto isso) e `ultimo`, o resultado do último recebimento |
| `POST /api/acetes/<ação>` | `conectar`, `desconectar`, `parar`, `receber/<coleta>` ou `receber/todas` | o mesmo estado, depois da ação; 409 `ACETES_CLOSED`, `ACETES_ERROR` ou `ACETES_NOT_CONNECTED`; 429 `WEB_BUSY` com outro recebimento em andamento |
| `POST /api/acetes/arquivo` | corpo cru, `X-Prometeu-Nome`, `Content-Length ≤ 50 MiB` | o mesmo estado: recebe um `.jsonl` exportado pelo Acetes, sem conexão |
| `POST /api/vault/trocar` | — | `{trocou}`, depois de a pessoa escolher a pasta; 409 `VAULT_SWITCH_NOT_SUPPORTED` fora do aplicativo, 429 `WEB_BUSY` durante uma leitura |

Códigos HTTP: 400 parâmetro inválido; 401 token ausente ou errado; 403 `Origin` diferente
da própria origem; 404 id inexistente; 405 método; 411 sem `Content-Length` (chunked
recusado); 413 corpo grande (recusado **antes** de ler); 415 tipo de conteúdo ou formato
não reconhecido pelos bytes iniciais; 421 `Host` inválido; 429 ingestão já em andamento;
503 índice ausente ou sendo reconstruído; 504 `QUERY_TIMEOUT`. Corpo de erro sempre
`{"codigo","mensagem"}`, sem pilha. Upload usa corpo cru (sem multipart) porque o módulo
`cgi` saiu do Python 3.13 e um parser multipart próprio é superfície desnecessária.
Cabeçalhos de toda resposta: CSP estrita (`default-src 'self'`, `object-src 'none'`,
`frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'none'`; `worker-src` a conferir
com o ForceAtlas2 em worker), `X-Content-Type-Options: nosniff`, `Referrer-Policy:
no-referrer`, `Cache-Control: no-store` em `/api/*`, nenhum cabeçalho CORS.

## 4. Modelo de dados do grafo sináptico

### 4.1 Tipos (design, seção 7) e uso das arestas

| Aresta | Origem → destino | Regra | Agrega em sinapse? |
| --- | --- | --- | --- |
| `contem` | documento → seção → trecho | estrutura | não (estrutural, peso 1) |
| `cita` | trecho → norma, julgado, obra | normas, julgados, obras | sim, como documento → entidade |
| `parte_de` | norma (artigo) → norma | normas | sim |
| `linka` | trecho → documento, seção, trecho | links | sim, como documento → documento |
| `menciona` | trecho → url | urls (P10) | sim |
| `autor_de` | pessoa → documento, obra | pessoas | sim |
| `marcado_com` | documento → tag | tags | sim |
| `julgado_por` | julgado → órgão | julgados | sim |
| `emitida_por` | norma → órgão | normas, órgãos | sim |
| `exemplar_de` | documento → obra | obras (Q3) | sim |

### 4.2 Ids estáveis e determinísticos

Id = função pura da **chave canônica**, nunca da ordem de processamento.

| Nó | Id | Exemplo |
| --- | --- | --- |
| documento (Prometeu) | `id` do frontmatter, se casar `doc-[0-9a-f]{8}` | `doc-3f2a1c9e` |
| documento (usuário) | `nota-` + 16 hex do SHA-256 do caminho relativo NFC | `nota-91c0…` |
| seção | `<doc>#s-NNNN` (ordem do heading na nota) | `doc-3f2a1c9e#s-0002` |
| trecho | `<doc>#^<âncora>`; sem âncora `<doc>#b-NNNN` (P3) | `doc-3f2a1c9e#^p-0001` |
| norma | `norma-<espécie>-<número>-<ano>[-art-<n>]`; siglas pela tabela fechada | `norma-lei-13709-2018-art-7` |
| julgado | `julgado-<tribunal>-<classe>-<número>` | `julgado-stj-resp-1234567` |
| órgão | `orgao-<sigla canônica>` | `orgao-stf` |
| obra | `obra-isbn-<13 dígitos>` ou `obra-<slug>-<8 hex da chave ABNT normalizada>` | |
| pessoa | `pessoa-<slug>-<8 hex da chave de desambiguação>` (Q2) | |
| tag | `tag-<slug>`; se o slug não for a própria tag, `tag-<slug>-<8 hex>` | `tag-lgpd` |
| url | `url-` + 16 hex do SHA-256 da URL normalizada (esquema e host minúsculos) | |

Nome da nota de entidade = id sem o prefixo do tipo (`prometeu/normas/lei-13709-2018-art-7.md`,
como no design 6.3), validado por `vault.layout.check_name`. Id duplicado entre notas (o
usuário copiou uma nota gerada): a primeira em ordem de caminho fica com o id, as outras
recebem o id de nota do usuário e aviso `INDEX_ID_DUPLICATE` (proposta, seção 8).

Atributos: JSON canônico (`sort_keys`, sem espaços), listas ordenadas. Título de entidade
derivado da chave canônica ("Lei 13.709/2018, art. 7º"), nunca do primeiro texto visto.

### 4.3 Proveniência e peso

Cada linha de `arestas` é **uma ocorrência** com `Evidencia` completa (seção 3.3);
`inicio`/`fim` são code points dentro do texto plano do trecho, portanto estáveis se o
resto da nota mudar. Ocorrência repetida idêntica (mesmo trecho, posição e regra) é uma só
(`UNIQUE`).

**Peso (P1).** Sinapse = agregado das ocorrências por `(origem_agregada, destino, tipo)`:

- `origem_agregada` = o documento que contém o trecho, quando a origem é trecho ou seção;
  senão, a própria origem (entidade → entidade, pessoa → obra).
- `ocorrencias` = número de linhas de `arestas` do grupo (inteiro ≥ 1). **É o peso.**
- `documentos` = número de arquivos distintos no grupo.
- `contem` não vira sinapse (é a hierarquia da nota; a UI a pede sob demanda).
- **Intensidade** para a UI, calculada na consulta, sem dependência do resto do grafo:
  `round(min(1, log2(1 + ocorrencias) / log2(1 + 64)), 3)`. Teto fixo (64) em vez de
  "máximo global" para que inserir um documento não mude a intensidade de sinapses
  alheias e para não haver recálculo global.
- **Relacionados (Jaccard)**, calculado na consulta como no design: `E(d)` = conjunto de
  entidades (norma, julgado, órgão, obra, pessoa, tag) com sinapse a partir de `d`;
  `J = |E(a) ∩ E(b)| / |E(a) ∪ E(b)|`, arredondado a 4 casas, desempate por id; candidatos
  limitados a 1.000 documentos em ordem de id (aviso `truncado`).

Tudo é inteiro no banco; floats só na resposta. Mesma entrada → mesmos bytes no dump.

### 4.4 Esquema SQLite proposto (`.prometeu/indice.sqlite`)

```sql
PRAGMA journal_mode = WAL;        -- persiste no arquivo
PRAGMA synchronous = NORMAL;      -- WAL: durável no checkpoint; índice é reconstruível
PRAGMA foreign_keys = ON;
PRAGMA trusted_schema = OFF;      -- banco trocado por terceiro não executa funções
PRAGMA busy_timeout = 2000;
PRAGMA user_version = 1;          -- = esquema_versao

CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
-- esquema_versao, prometeu_versao, regras (JSON nome->versao), geracao, atualizado_em

CREATE TABLE arquivos (
  id INTEGER PRIMARY KEY, caminho TEXT NOT NULL UNIQUE,      -- relativo, "/", NFC
  mtime_ns INTEGER NOT NULL, tamanho INTEGER NOT NULL, sha256 TEXT NOT NULL,
  origem TEXT NOT NULL CHECK (origem IN ('prometeu','entidade','usuario')));

CREATE TABLE nos (
  rid INTEGER PRIMARY KEY,                 -- = rowid do FTS
  id TEXT NOT NULL UNIQUE, tipo TEXT NOT NULL CHECK (tipo IN (...10 tipos...)),
  titulo TEXT NOT NULL,
  arquivo_id INTEGER REFERENCES arquivos(id) ON DELETE CASCADE,  -- NULL = entidade
  ancora TEXT, atributos TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(atributos)));
CREATE INDEX nos_tipo ON nos(tipo, titulo);
CREATE INDEX nos_arquivo ON nos(arquivo_id);

CREATE TABLE arestas (                      -- ocorrências
  id INTEGER PRIMARY KEY, origem TEXT NOT NULL, destino TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN (...10 tipos...)),
  arquivo_id INTEGER NOT NULL REFERENCES arquivos(id) ON DELETE CASCADE,
  trecho_origem TEXT NOT NULL, inicio INTEGER NOT NULL, fim INTEGER NOT NULL,
  regra TEXT NOT NULL, regra_versao INTEGER NOT NULL, prometeu_versao TEXT NOT NULL,
  UNIQUE (origem, destino, tipo, trecho_origem, inicio, fim, regra));
CREATE INDEX arestas_origem ON arestas(origem, tipo);
CREATE INDEX arestas_destino ON arestas(destino, tipo);
CREATE INDEX arestas_arquivo ON arestas(arquivo_id);

CREATE TABLE links (                        -- alvo cru; resolução é derivada (seção 5)
  arquivo_id INTEGER NOT NULL REFERENCES arquivos(id) ON DELETE CASCADE,
  trecho TEXT NOT NULL, alvo_chave TEXT NOT NULL, ancora_alvo TEXT,
  inicio INTEGER NOT NULL, fim INTEGER NOT NULL);
CREATE INDEX links_alvo ON links(alvo_chave);

CREATE TABLE sinapses (                     -- P1
  origem TEXT NOT NULL, destino TEXT NOT NULL, tipo TEXT NOT NULL,
  ocorrencias INTEGER NOT NULL CHECK (ocorrencias > 0),
  documentos INTEGER NOT NULL CHECK (documentos > 0),
  PRIMARY KEY (origem, destino, tipo)) WITHOUT ROWID;
CREATE INDEX sinapses_destino ON sinapses(destino, tipo);

CREATE VIRTUAL TABLE trechos_fts USING fts5(
  texto, titulo, tokenize = 'unicode61 remove_diacritics 2');   -- rowid = nos.rid

CREATE TABLE diagnosticos (
  arquivo_id INTEGER REFERENCES arquivos(id) ON DELETE CASCADE,
  codigo TEXT NOT NULL, severidade TEXT NOT NULL, ancora TEXT, contagem INTEGER NOT NULL);
```

- Sem `STRICT` (exige SQLite ≥ 3.37; o SQLite do sistema no Ubuntu 22.04 é 3.37.2, mas
  builds mais antigas existem): tipos garantidos por `CHECK` e pelo código.
- Sem chave estrangeira de `arestas` para `nos`: entidades nascem na mesma transação;
  a integridade "toda aresta tem nós existentes" é invariante testada.
- `diagnosticos` nunca guarda texto de documento: só código, âncora e contagem.
- **Checagem de FTS5** ao abrir: `CREATE VIRTUAL TABLE temp.t USING fts5(x)` numa conexão
  em memória; falha → `INDEX_FTS5_MISSING` (exit 8). Também confere `sqlite_version`.
- **Integridade ao abrir para escrita:** `PRAGMA quick_check` e conferência do esquema
  esperado (`sqlite_schema`); divergência → `INDEX_CORRUPT` e reconstrução só com
  `--rebuild` (o índice é derivado, mas apagar sem pedido esconderia o problema).

## 5. Reindexação incremental

Componente `graph/indexer.py`, chamado por `prometeu index`, por `mcp serve` ao iniciar e
pelo `graph serve` (P5). É o **único escritor** do banco.

1. **Trava.** Abre `.prometeu/indice.lock` e pega trava exclusiva não bloqueante do SO
   (`fcntl.flock` no POSIX, `msvcrt.locking` no Windows); o SO solta a trava se o processo
   morrer, então não há trava velha. Ocupada → `INDEX_LOCKED` (exit 8; ver P6 para o MCP).
2. **Versões.** Lê `meta`. Se `esquema_versao`, `prometeu_versao` ou o mapa de regras
   (nome → versão) diferir do código, reconstrói do zero em arquivo novo e troca por
   `os.replace` ao final, com aviso `INDEX_SCHEMA_REBUILT` (P4). `--rebuild` força o mesmo.
   Leitores em `mode=ro` continuam no arquivo antigo até reabrir.
3. **Varredura.** Percorre o vault com `os.scandir`, sem seguir link simbólico nem junção
   (`vault.layout.is_link`), em ordem de caminho. Ignora `.obsidian/`, `.trash/`, `.git/`,
   `.prometeu/`, `prometeu/_entrada/`, `prometeu/anexos/`, qualquer nome iniciado por `.`
   (inclui os temporários `.<nome>.<12 hex>.tmp` do publicador) e o que casar
   `.prometeu/ignorar` (P7). Só `*.md`.
4. **Detecção.** Para cada arquivo, compara `(mtime_ns, tamanho)` com `arquivos`. Igual →
   pula. Diferente → lê os bytes (teto `LimitesIndice.max_nota_bytes`), calcula SHA-256;
   se o hash é igual, só atualiza `mtime_ns`. Releitura de `fstat` depois da leitura: se
   mudou durante a leitura, aviso `INDEX_FILE_CHANGED` e o arquivo fica para a próxima
   passada (o derivado antigo permanece). Ausentes em disco → remoção.
5. **Transação por arquivo** (`BEGIN IMMEDIATE`): apaga o derivado do arquivo (cascata em
   `nos`, `arestas`, `links`, `diagnosticos`; FTS pelos `rid`), parseia, roda as regras em
   ordem fixa, grava nós (entidades por `INSERT … ON CONFLICT DO NOTHING`), ocorrências,
   links e FTS; **recalcula as sinapses afetadas** (pares cujas ocorrências foram apagadas
   ou criadas) por `GROUP BY` só sobre esses pares; incrementa `geracao`; `COMMIT`.
6. **Resolução de links.** Links ficam crus em `links`. Depois das transações, para cada
   chave de alvo afetada (notas criadas, removidas ou renomeadas) recalcula as ocorrências
   `linka` e os avisos `LINK_TARGET_MISSING` / `LINK_TARGET_AMBIGUOUS` de **todas** as
   notas que apontam para ela. Sem isso, criar a nota B não consertaria o link de A, e o
   incremental divergiria do zero. Resolução como no Obsidian: caminho exato, depois nome
   único sem distinguir maiúsculas; ambíguo não liga.
7. **Órfãos.** Remove entidades (`arquivo_id IS NULL`) sem nenhuma ocorrência como origem
   ou destino, e suas sinapses.
8. **Notas de entidade.** Fora da transação, para cada entidade afetada, gera a nota
   (frontmatter + "Citado em" ordenado por documento e âncora, com teto de itens) e publica
   com a proteção por hash do gate F (generalizar `publish_document` para
   `publish_note(layout, pasta, nota)`), só em `prometeu/{normas,julgados,orgaos,obras,
   pessoas}/`. Nota editada à mão → não reescrita, aviso `INDEX_ENTITY_NOTE_EDITED`.
   Entidade órfã: ver P8. As notas de entidade são **saída**: na varredura seguinte o
   indexador lê delas só a seção do usuário (P3), então regenerar não cria laço.
9. **Fim.** Grava `atualizado_em`, `PRAGMA optimize`, `wal_checkpoint(PASSIVE)`, solta a
   trava. Saída: 0 com avisos; 8 só em falha do índice.

**`--watch`.** Laço da stdlib: repete os passos 1–9 a cada 2 s (configurável 1–60 s),
pegando e soltando a trava **por passada** para não bloquear `index` manual nem o MCP. Um
arquivo só é processado quando `(mtime_ns, tamanho)` fica igual em duas varreduras
seguidas (escrita em andamento de outro programa). Ctrl+C termina a transação corrente.

**Invariante "incremental == do zero".** `tests/integration/test_grafo_indice_equivalencia.py`:
sequência de operações com semente fixa (criar, editar, renomear, apagar notas; criar a
nota-alvo de um link quebrado; editar nota de entidade), aplicada a um vault temporário
com indexação após cada passo; ao fim, um `--rebuild` num vault idêntico. Compara um
**dump canônico** por igualdade de bytes. Regra única (vale para `tdd.md` §6 e para G10):
chaves substitutas (`arquivos.id`, `arestas.id`, `rid` do FTS, qualquer `INTEGER PRIMARY
KEY` sem significado) são **trocadas pela chave natural** (`arquivo_id` → caminho do
arquivo; aresta → `(origem, destino, tipo, arquivo, ancora, inicio, fim, regra)`), e
`meta.atualizado_em` e `meta.geracao` ficam fora; tudo o mais entra, ordenado pela chave
natural e serializado em JSON canônico. Assim, IDs diferentes com o mesmo conteúdo não
acusam diferença, e nenhuma coluna com significado é descartada. Roda nos três sistemas.

**Concorrência.**
- `ingest` não pega a trava do índice: publica por `os.link`/`os.replace`, então o
  indexador vê a nota antiga ou a nova, nunca metade; o passo 4 cobre a mudança durante a
  leitura. Pastas de escrita são disjuntas (`documentos/` × pastas de entidade).
- MCP e web leem em `mode=ro`; WAL garante leitura consistente durante a escrita. Um
  leitor vê o estado do último commit; a `geracao` invalida cursores antigos.
- Reconstrução troca o arquivo inteiro; leitores detectam `geracao`/inode diferente na
  próxima consulta e reabrem.

## 6. Fronteiras de confiança e ameaças

```mermaid
flowchart LR
    subgraph Z0["Z0 — hostil"]
        ARQ["PDF/EPUB/DOCX"]
    end
    subgraph Z1["Z1 — worker supervisionado"]
        WRK["prometeu.worker<br/>Job Object / RLIMIT"]
    end
    subgraph Z2["Z2 — vault (não confiável para o indexador)"]
        MDV["Markdown de qualquer programa"]
        MDP["prometeu/ gerado"]
    end
    subgraph Z3["Z3 — processo Prometeu (confiável)"]
        IDX["indexador (único escritor)"]
        CON["ConsultasGrafo (ro)"]
    end
    subgraph Z4["Z4 — .prometeu/"]
        DB[("indice.sqlite")]
    end
    subgraph Z5["Z5 — clientes externos"]
        IA["cliente MCP / IA"]
        NAV["navegador em 127.0.0.1"]
    end
    ARQ -->|bytes| WRK -->|JSON com teto| MDP
    MDV --> IDX
    MDP --> IDX
    IDX -->|só prometeu/ entidades| MDP
    IDX --> DB --> CON
    CON -->|stdio, JSON com teto| IA
    CON -->|HTTP + token + Host| NAV
    NAV -->|upload ≤ 50 MiB| WRK
```

O conteúdo de documento atravessa todas as zonas como **dado**. Nenhuma zona trata texto
vindo de Z0/Z2 como instrução, caminho, SQL, HTML ou sintaxe de consulta.

| # | STRIDE | Ameaça | Vetor | Mitigação (existente / planejada) | Teste (`tests/security/`) | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| T1 | T, E | Caminho com `..`, absoluto, unidade, nome reservado | `ingerir`, `X-Prometeu-Nome`, `/api/anexo`, wikilink, id de entidade | Existe: `check_name`, `VaultLayout`, `is_safe_attachment_name`. Plano: ids nunca viram caminho sem `check_name`; wikilink só resolve contra `arquivos` | `test_caminhos.py` | G, H, I |
| T2 | T, E | Link simbólico ou junção do Windows | pasta do vault, nota de entidade, `_entrada/` | Existe: `is_link` e publicação fixada por identidade. Plano: varredura sem seguir links; aviso `INDEX_NOTE_SKIPPED` | `test_links_simbolicos.py` (junção criada no CI Windows) | G |
| T3 | D, E | ZIP/XML hostil por upload ou MCP | `POST /api/upload`, `ingerir` | Existe: `safe_zip`, `safe_xml`, worker supervisionado. Plano: upload só deposita em `_entrada/` e chama `IngestPipeline` | `test_upload_hostil.py` (reusa as fixtures do F) | H, I |
| T4 | T, I | SQL injection no índice | texto, ids, filtros | Só parâmetros `?`; nomes de coluna/tipo por lista fechada; teste AST: todo `execute` recebe literal | `test_sql_injecao.py` | G |
| T5 | D, I | Sintaxe FTS5 no `MATCH` | `consulta` com `"`, `*`, `NEAR(`, `col:`, `^`, `OR`, `-` | Compilador próprio: divide em termos, cada termo entre aspas com `"` duplicada, no máx. 16 termos e 200 caracteres; nunca repassa a string | `test_fts_consulta.py` | G, H |
| T6 | S, E | Prompt injection do documento chegando à IA | texto de trecho, título, nome de arquivo | Dado só em `titulo`/`trecho`/`texto`; caracteres `Cc`/`Cf` removidos; nenhuma ferramenta de escrita por padrão; descrição das ferramentas avisa que o conteúdo é do vault e não são instruções; o servidor nunca age sobre conteúdo | `test_mcp_injecao.py` | H |
| T7 | E | IA escrevendo no vault | ferramentas MCP | Só leitura (`readOnlyHint`), banco `mode=ro` + `query_only`; `ingerir` ausente sem a opção e restrito a um nome em `_entrada/` | `test_mcp_somente_leitura.py` | H |
| T8 | S, I | Acesso ao servidor web por outro processo ou usuário local | porta em loopback | Bind só `127.0.0.1`; token de 32 bytes no fragmento da URL inicial (`#t=`, não vai ao servidor nem a logs), guardado em memória, enviado em `X-Prometeu-Token`, `compare_digest` | `test_web_token.py` | I |
| T9 | S | DNS rebinding | site externo resolvendo para 127.0.0.1 | `Host` exatamente `127.0.0.1:<porta>` → senão 421 | `test_web_host.py` | I |
| T10 | T | CSRF | formulário ou `fetch` de outra origem | Cabeçalho próprio obrigatório (força preflight, sem CORS = recusado); `Origin` diferente → 403; `Content-Type` diferente de `application/octet-stream` no upload → 415 | `test_web_csrf.py` | I |
| T11 | D | Upload gigante ou lento | `Content-Length` falso, chunked | 413 antes de ler; 411 sem tamanho; leitura com teto real e prazo; uma ingestão por vez (429) | `test_web_upload.py` | I |
| T12 | T, I | XSS no Markdown exibido | trecho, título, nota do usuário | Renderização sem HTML bruto + sanitização no front; CSP estrita sem inline; títulos como texto; links externos com `rel="noopener noreferrer"` | `test_web_csp.py` + testes Vitest com o corpus `tests/fixtures/xss/` | I |
| T13 | D | Grafo grande, consulta cara | `vizinhanca`, `caminho`, `/api/grafo`, `buscar` | Tetos da seção 10 do design, `limite_nos`, prazo por `progress_handler`, teto de bytes da resposta, BFS com no máx. 50.000 nós visitados | `test_limites_consulta.py` | G, H, I |
| T14 | I | Acesso à rede | URL em documento, dependência, front | Nenhuma URL é acessada; fixture que troca `socket.connect`/`getaddrinfo` por erro (exceto 127.0.0.1 no teste web); Playwright falha em requisição externa | `test_sem_rede.py` | G, H, I |
| T15 | T | Corrida indexador × ingestão ou dois indexadores | `ingest` e `index --watch` juntos | Trava do SO; leitura com `fstat` antes/depois; transação por arquivo | `test_corrida_indice.py` | G |
| T16 | T | Indexador sobrescreve nota do usuário | nota de entidade editada | Proteção por hash do gate F; escrita só nas 5 pastas de entidade; nome validado | `test_notas_entidade.py` | G |
| T17 | I | Texto de documento em log | stderr, `diagnosticos`, erros HTTP/MCP | Logs só com código, contagem, âncora; texto canário no corpus não pode aparecer | `test_logs_sem_texto.py` | G, H, I |
| T18 | T, E | Índice SQLite trocado por terceiro | `.prometeu/indice.sqlite` com gatilhos/visões | `trusted_schema=OFF`, `quick_check`, conferência do esquema; leitores em `query_only` | `test_indice_hostil.py` | G |
| T19 | D | ReDoS ou nota gigante no parser e nas regras | nota do usuário com milhões de `[` ou `#` | Expressões sem quantificador aninhado; teto de bytes, trechos e links por nota; orçamento de tempo por nota | `test_redos_regras.py` | G |
| T20 | T | Cursor adulterado | `cursor` no MCP/web | Base64 + JSON validado campo a campo, teto de 512 bytes, vínculo com a consulta | `test_cursor.py` | H, I |
| T21 | D | Log no stdout corrompe o protocolo MCP | `print` acidental | Logs só em stderr; teste do cliente real falha se stdout tiver lixo | `test_mcp_stdout.py` | H |
| T22 | I, E | Travessia ou link no que o servidor web entrega | `/assets/<caminho>` (sem token), `/api/anexo/<doc>/<nome>`, `%2e%2e`, `%2f`, `\`, link simbólico ou junção dentro de `web/static/` ou de `prometeu/anexos/` | Estáticos: tabela fixa montada no início a partir do build empacotado (nome → bytes), nada de caminho vindo da URL; anexo: `is_safe_attachment_name`, resolução contra `prometeu/anexos/<doc>/`, recusa de link (`is_link`) e conferência de contenção depois de resolver | `test_seg_web_estaticos.py` (revisão do Kimi) | I |
| T23 | D | Esgotar o servidor web local | cabeçalhos lentos (slowloris), muitas conexões, `Transfer-Encoding` + `Content-Length`, cabeçalho gigante | Prazo de leitura desde o aceite (10 s para cabeçalhos, 30 s para corpo), no máx. 100 linhas e 16 KiB de cabeçalho, no máx. 8 conexões simultâneas, `Transfer-Encoding` recusado (411/400) e ambíguo recusado (400) | `test_seg_web_conexoes.py` (revisão do Kimi) | I |

## 7. Desempenho e limites

Hardware de referência: notebook de 4 núcleos com SSD; medido no CI só como regressão
relativa. "Nó" conta todos os tipos; 10^4 nós ≈ 150 documentos, 10^5 ≈ 1.500.

| Métrica | 10^4 nós | 10^5 nós |
| --- | --- | --- |
| Varredura sem mudança (`index`) | < 0,3 s | < 1,5 s |
| Incremental, 1 nota de documento alterada (com notas de entidade) | < 1 s | < 2 s |
| Rebuild completo | < 30 s | < 5 min |
| `buscar` (p95) | < 50 ms | < 200 ms |
| `vizinhanca` 3 saltos, 100 nós (p95) | < 100 ms | < 300 ms |
| `caminho` 6 saltos (p95; teto 2 s) | < 300 ms | < 1,5 s |
| `/api/grafo` completo | ≤ 2,5 MiB, < 1 s | parcial: `limite_nos` 10.000, ≤ 4 MiB, < 2 s |
| Tamanho do banco | < 50 MiB | < 500 MiB |

**Degradação.** Acima de `limite_nos`, `/api/grafo` devolve o subgrafo dos nós de maior
`peso` (soma das ocorrências das sinapses, desempate por id), com `parcial: true` e
`total_nos`; a UI expande por `foco` + `saltos`. Trechos e seções nunca entram no grafo
global, só em `/api/no/<id>` e `vizinhanca` com foco num documento. Prazos de consulta:
MCP 2 s, web 5 s (`QUERY_TIMEOUT`). Teto de resposta: MCP 32 KiB, web 8 MiB.

## 8. Códigos novos (proposta, P11)

Seguem o padrão de `document/codes.py`; nada é registrado antes da aprovação.

| Código | Categoria (exit) | Quando | Gate |
| --- | --- | --- | --- |
| `INDEX_OUTDATED` | `GraphIndexError` (8) | Leitor `ro` encontra esquema de outra versão | H, I |
| `INDEX_MISSING` | `GraphIndexError` (8) | Leitor sem índice e sem poder indexar | H, I |
| `QUERY_TIMEOUT` | `GraphIndexError` (8) | Consulta passou do prazo | G |
| `QUERY_INVALID` | `InputError` (2) | Parâmetro fora do esquema ou id malformado | G |
| `QUERY_NOT_FOUND` | `InputError` (2) | Id bem formado sem nó | G |
| `QUERY_CURSOR_INVALID` | `InputError` (2) | Cursor ilegível ou de outra consulta | G |
| `QUERY_CURSOR_STALE` | `InputError` (2) | Índice mudou desde o cursor | G |
| `MCP_UNAVAILABLE` | `InputError` (2) | `mcp serve` sem o extra `[mcp]` | H |
| `WEB_UNAVAILABLE` | `InputError` (2) | Front não empacotado (instalação de desenvolvimento) | I |
| `NOTE_CHANGED`, `NOTE_UNAVAILABLE`, `NOTE_HEADER_INVALID`, `NOTE_NOT_SAVED`, `VAULT_SWITCH_NOT_SUPPORTED` | só no corpo HTTP | Editor de notas e troca de vault (seção 3.6) | J |
| `ACETES_CLOSED`, `ACETES_ERROR`, `ACETES_NOT_CONNECTED` | só no corpo HTTP | Acetes fechado; resposta que o Prometeu não entende ou banco do Acetes fora do ar; pedido de recebimento sem ter conectado (seção 3.6) | — |
| `MOBILE_NOT_SUPPORTED`, `MOBILE_FAILED` | só no corpo HTTP; resposta ao aplicativo | Rota que o celular não faz; falha inesperada do motor no celular (`movel.py`) | — |
| `WEB_TOKEN_INVALID`, `WEB_HOST_INVALID`, `WEB_ORIGIN_INVALID`, `WEB_REQUEST_INVALID`, `WEB_BUSY` | `InputError` (só no corpo HTTP) | Seção 3.6 | I |
| `INDEX_NOTE_SKIPPED` | aviso | Nota com link, grande demais, não UTF-8, frontmatter ilegível | G |
| `INDEX_FILE_CHANGED` | aviso | Arquivo mudou durante a leitura | G |
| `INDEX_LIMIT` | aviso | Teto de trechos, links ou ocorrências por nota atingido (extração parcial declarada) | G |
| `INDEX_ID_DUPLICATE` | aviso | Dois arquivos com o mesmo `id` gerado | G |
| `INDEX_ENTITY_NOTE_EDITED` | aviso | Nota de entidade editada não foi regenerada | G |
| `INDEX_ENTITY_ORPHAN` | aviso | Nota de entidade sem citações mantida (P8) | G |
| `LINK_TARGET_AMBIGUOUS` | aviso | Wikilink com mais de um alvo possível | G |

`INDEX_LOCKED` no início do MCP/web vira aviso (P6). `index` com avisos sai com 0.

## 9. Propostas para aprovação do Gabriel

> **Decisão do Gabriel (2026-12-14):** P1–P12 **aprovadas** como escritas abaixo e o achado
> A1 (`check_name` aceita `Cc`/`Cf` e Unicode de compatibilidade) aprovado para correção na
> tarefa G0. P13–P15, Q1–Q7, dependências novas (SDK `mcp`, npm) e o kit Figma seguem
> pendentes. Onde o texto diz "proposta", leia "decidido" para P1–P12.

Nada desta seção está decidido.

**P1 — Peso e tabela `sinapses`.** Design (seção 8): `arestas` sem peso nem agregado.
Proposta: tabela derivada `sinapses(origem, destino, tipo, ocorrencias, documentos)` com
origem agregada no documento; peso = `ocorrencias`; intensidade logarítmica com teto fixo
64 calculada na consulta (seção 4.3). Motivo: o visual sináptico e a ordenação por
relevância precisam de peso barato e reprodutível. Impacto: uma tabela, recálculo por par
afetado, coberto pelo teste de equivalência. Alternativa: `GROUP BY` em toda consulta
(sem tabela; mais lento no `/api/grafo` com 10^5 nós).

**P2 — `RegraGrafo.extrair` devolve `Extracao`.** Design: `Iterable[Aresta]`. Proposta:
`Extracao(nos, arestas, diagnosticos)`. Motivo: regras criam entidades com atributos e
emitem avisos. Impacto: só a assinatura. Alternativa: nós implícitos pelas arestas e
avisos por canal separado.

**P3 — Trechos sem âncora.** Design: âncoras `^id` só existem nas notas geradas. Proposta:
notas do usuário e seções do usuário (abaixo da sentinela) viram trechos `b-NNNN` pela
ordem do bloco; o texto não é alterado. Notas de entidade: só a seção do usuário é
indexada. Motivo: o design lê o vault inteiro, mas não diz como. Impacto: ids de trecho
do usuário mudam quando ele insere blocos (derivado, aceitável). Alternativa: indexar
notas do usuário só no nível de documento, sem trechos nem FTS.

**P4 — Reconstrução por versão de regra ou do Prometeu.** Design: reconstrói só quando o
esquema muda. Proposta: também quando muda o mapa de regras ou `prometeu_versao`, com o
mesmo aviso `INDEX_SCHEMA_REBUILT`. Motivo: toda ocorrência guarda essas versões; sem
isso, o incremental mistura versões e deixa de ser igual ao "do zero". Impacto:
reconstrução a cada atualização do pacote (< 5 min em 10^5). Alternativa: reprocessar só
arquivos com ocorrências da regra alterada e excluir `prometeu_versao` da igualdade.

**P5 — `graph serve` hospeda um indexador.** Design: "MCP e app web abrem o banco em
somente leitura", mas Configurações tem `--watch` e o upload precisa ver a nota nova.
Proposta: o processo do `graph serve` (e o `mcp serve`, ao iniciar) roda o indexador numa
thread própria, sob a mesma trava, com conexão de escrita separada; as rotas e
ferramentas usam só conexões `ro`. Alternativa: o usuário roda `prometeu index --watch`
à parte e o app só lê.

**P6 — Trava ocupada no início do MCP/web não é fatal.** Design: `INDEX_LOCKED` é erro.
Proposta: se outro indexador está ativo e o índice existe, o servidor segue só leitura com
aviso no stderr; sem índice, `INDEX_MISSING`. Motivo: `index --watch` e `mcp serve` juntos
são o uso normal. Alternativa: esperar a trava com prazo.

**P7 — Exclusões do vault.** Design: lê o vault inteiro. Proposta: ignorar sempre
`.obsidian/`, `.trash/`, `.git/`, `.prometeu/`, `prometeu/_entrada/`, `prometeu/anexos/`;
arquivo opcional `.prometeu/ignorar` (um padrão `fnmatch` por linha) para o usuário tirar
notas privadas do alcance do MCP. Motivo: o MCP expõe à IA tudo o que é indexado.
Alternativa: opção `--somente-prometeu` no `mcp serve`.

**P8 — Nota de entidade órfã.** Design: não diz. Proposta: nunca apagar; regenerar com
"Citado em" vazio e aviso `INDEX_ENTITY_ORPHAN`; o nó some do índice. Alternativa: apagar
se a parte gerada confere e a seção do usuário está vazia (com backup antes).

**P9 — Tetos que o design não fixa.** Resposta MCP ≤ 32 KiB; `listar_*` 50 por página
(máx. 100); `vizinhanca` com `limite` padrão 50; `caminho` padrão 4 saltos; `/api/grafo`
`limite_nos` padrão 2.000, máx. 10.000; resposta web ≤ 8 MiB; prazos 2 s/5 s; BFS ≤ 50.000
nós visitados. Alternativa: só os tetos do design, sem teto de bytes.

**P10 — Uso de `menciona` e de `linka`.** Design: lista as arestas, mas não diz qual regra
gera `menciona`. Proposta: `linka` = link explícito (wikilink ou link Markdown, inclusive
para URL); `menciona` = URL nua no texto (que o exportador escapa como `http\://`).
Alternativa: tudo vira `linka` e `menciona` fica reservado.

**P11 — Códigos novos da seção 8.** Alternativa: reaproveitar `INDEX_CORRUPT` e
`InputError` genéricos (menos precisão nos testes).

**P12 — Tokenizador `unicode61 remove_diacritics 2`.** Design: `remove_diacritics` sem
valor (o padrão é 1). O valor 2 corrige diacríticos em letras compostas; exige SQLite
≥ 3.27, disponível nos três sistemas. Alternativa: manter 1.

## 10. Riscos e questões abertas

> **Decisões do Gabriel (2026-12-14, noite):**
> - **Q1:** `relacionados` vira a 8ª ferramenta do MCP (somente leitura, mesmos tetos e paginação).
> - **Q2:** homônimos só se fundem com obra ou ISBN em comum; sem isso, uma pessoa por documento.
> - **Q3:** ISBN do documento vem das referências e dos metadados do EPUB, quando houver; sem
>   ISBN, nenhuma aresta `exemplar_de`.
> - **Q4:** `autores` continua texto; o gate G nunca reescreve o frontmatter dos documentos.
> - **Q5:** `mcp serve` reindexa só ao iniciar; atualização contínua é `prometeu index --watch`.
> - **Q6:** `#tag` no corpo é ignorada; só as `tags` do frontmatter geram `marcado_com`.
> - **Dependências aprovadas:** SDK `mcp` (extra `[mcp]`, travado por hash, gate H) e, no front
>   (gate I, só em `web/frontend`, com `package-lock.json`): React, Vite, TypeScript, sigma.js,
>   graphology (+ ForceAtlas2), Vitest, Testing Library e Playwright (dev). Continuam propostas:
>   `@axe-core/playwright`, `react-window`/`tanstack-virtual`, P13–P15.
> - **Pendentes:** Q7 (orçamento de quadros do I13) e o kit Figma (licença, portfólio, cores).

**Riscos**

| Risco | Mitigação |
| --- | --- |
| Precisão ≥ 98% por regra difícil em normas e julgados reais | Corpus anotado primeiro (G1); regras conservadoras; cobertura reportada à parte |
| WAL + leitor `ro` no Windows (arquivos `-wal`/`-shm`, antivírus, OneDrive) | Teste de concorrência nos três sistemas; vault em pasta sincronizada documentado como não suportado para `.prometeu/` |
| `msvcrt.locking` × `flock` com semânticas diferentes | Teste de trava com dois processos no CI Windows |
| Parser de Markdown no processo principal (sem worker) | Expressões lineares, tetos, testes de ReDoS; o Markdown não usa XML/ZIP |
| ForceAtlas2 em worker exigir `blob:` na CSP | Conferir no I; preferir worker empacotado como arquivo (`'self'`) |
| Notas de entidade em massa poluírem o vault (10^4 arquivos) | Teto de "Citado em"; geração só de entidades com ocorrência; P8 |
| Semântica de resolução de wikilink diferente da do Obsidian | Casos de teste espelhando o comportamento documentado; critério do gate G compara as ligações |
| SDK `mcp` mudar API entre versões | Extra travado por hash; teste com cliente real |

**Questões abertas**

- Q1. O MCP deve expor `relacionados` (oitava ferramenta) ou só a web o usa? Aqui fica
  só em `ConsultasGrafo` e `/api/no/<id>`.
- Q2. Desambiguação de pessoas: qual é a chave (nome + ISBN/obra em comum)? Pessoa sem
  obra vira uma por documento?
- Q3. `exemplar_de`: de onde vem o ISBN do documento ingerido, se o frontmatter do F não o
  tem? Adiar a aresta ou ler o ISBN do texto da folha de rosto?
- Q4. `autores` continua texto (design 6.4) e `autor_de` nasce no índice e na nota da
  pessoa; confirmar que o G não reescreve o frontmatter de documentos.
- Q5. O MCP deve reindexar em segundo plano (`mcp serve --watch`) ou só ao iniciar?
- Q6. Inline `#tag` de notas do usuário: o design diz "só frontmatter"; confirmar que
  isso vale também fora de `prometeu/`, apesar de o Obsidian contar essas tags.
- Q7. Orçamento de quadros do teste de 10 mil nós (I13) e hardware de referência.

## Consolidação do gate G (2026-12-15)

Onde a implementação do gate G decidiu algo que este documento deixava aberto ou divergiu
dele. Uma linha por decisão, com o commit. Nada acima foi reescrito.

- **Códigos registrados em `document/codes.py`** (avisos): `INDEX_LIMIT` e `INDEX_NOTE_SKIPPED`
  (`ce2644b`); `INDEX_FILE_CHANGED`, `INDEX_ID_DUPLICATE` e `LINK_TARGET_AMBIGUOUS`
  (`b70f9dc`); `INDEX_ENTITY_NOTE_EDITED` e `INDEX_ENTITY_ORPHAN` (`aed3889`). Os
  `QUERY_INVALID`, `QUERY_NOT_FOUND`, `QUERY_CURSOR_INVALID`, `QUERY_CURSOR_STALE`,
  `QUERY_TIMEOUT`, `INDEX_OUTDATED` e `INDEX_MISSING` da seção 8 são levantados por
  `graph/consultas.py` (`83a3177`) e não entram nas tabelas de `codes.py`; `INDEX_CORRUPT`,
  `INDEX_LOCKED` e `INDEX_FTS5_MISSING` já vinham dos contratos (`bc264d8`). Os códigos
  `MCP_*` e `WEB_*` seguem para os gates H e I.
- **Intensidade**: `intensidade(63) = 0,996` (`log2(64)/log2(65)`) e `intensidade(64) = 1,0`;
  o teto 64 da seção 4.3 vale a partir de 64 ocorrências (`83a3177`).
- **BM25**: `buscar` ordena por `bm25(trechos_fts, 1, 2)`, com o título pesando o dobro do
  texto; a pontuação devolvida é o BM25 negado (`83a3177`).
- **P10**: só a URL nua no texto vira nó `url` e aresta `menciona`; link Markdown, wikilink e
  embed continuam `linka` (`aa52a66`, `83a3177`).
- **Leitor e índice adulterado**: `abrir_leitura` recusa o índice com objeto de esquema
  inesperado (gatilho, visão, índice com expressão) com `INDEX_CORRUPT`, sem abrir para
  consulta e sem alterar o arquivo, a mesma política do indexador; o índice é derivado e
  `prometeu index --rebuild` o refaz. O teste afirma a recusa, o hash do arquivo e que o efeito
  do gatilho nunca acontece (`tests/security/test_seg_indice_hostil.py`, commit desta
  consolidação).
- **"Citado em"**: dedupe, ordem, `LIMIT` e total (`… e mais N`) calculados no SQL, e a nota
  de entidade órfã tem o título lido com a pasta fixada (`O_DIRECTORY|O_NOFOLLOW` no POSIX),
  `fstat`/`lstat` antes e depois e no máximo `limite + 1` bytes (`5d260a7`).
- **Órfãs antigas (G11, P8)**: a nota de entidade sem citação nunca é apagada nem criada; só
  é regenerada vazia (com `INDEX_ENTITY_ORPHAN`) quando a entidade é afetada na passada, isto
  é, quando a nota é relida, falha ou some. Órfã antiga que ninguém relê não é conferida
  (`aed3889`).
- **Instrumentação de segurança do SQL**: o teste dinâmico de injeção observa só as conexões
  do leitor ao arquivo do índice, e não a conexão `:memory:` com que o store calcula a
  assinatura esperada do esquema; `abrir_leitura` não mudou (commit desta consolidação).

## Consolidação do gate H (2026-12-16)

Onde a implementação do gate H decidiu algo que este documento deixava aberto ou divergiu
dele. Nada acima foi reescrito. Branch `feat/mcp-local`; o CI nos três sistemas ainda não rodou.

- **Servidor** (`mcp/server.py`, `4a13551`): `prometeu mcp serve --vault <pasta>` fala stdio,
  indexa uma vez ao iniciar e abre o índice em `mode=ro`; não vira indexador contínuo. O SDK
  `mcp` (extra `[mcp]`, `mcp==2.3.0`, travado por hash em `requirements-mcp.lock`, `e35b187`)
  só é importado dentro de `prometeu.mcp`; sem o extra, `MCP_UNAVAILABLE` (saída 2).
- **Ferramentas** (`bc9e953`, `126a83c`, `4b43f97`): `buscar`, `ler_nota`, `vizinhanca`,
  `caminho`, `listar_entidades`, `listar_tags` e `estatisticas`, em `mcp/tools/` (`leitura.py`,
  `grafo.py`, `listas.py`) e registradas em `mcp/ferramentas.py`. A 8ª, `ingerir`, só existe
  com `--permitir-ingestao`. Todas as demais levam `readOnlyHint: true`.
- **Tetos fixos** (`d6db1f5`, `mcp/paginas.py`): `Pagina` uniforme com `proxima_pagina`
  sempre presente; JSON compacto; a resposta é reduzida até caber em 32 KiB e, se nem um item
  cabe, `MCP_RESPONSE_TOO_LARGE`. Limites: `buscar` 20/50, trecho ≤ 200, `vizinhanca` 3
  saltos e 100 nós, `caminho` 6 saltos, `listar_*` 50/100.
- **Ingestão** (`79f0eb0`, `mcp/tools/ingestao.py`): só um nome simples dentro de `_entrada/`;
  barra, barra invertida, `..` e NUL são recusados com `MCP_INGEST_NAME_INVALID`; sem a opção,
  `MCP_INGEST_DISABLED`. Usa `IngestPipeline`, sem atalho.
- **Códigos `MCP_*`** em uso: `MCP_ARGS_INVALID`, `MCP_INGEST_DISABLED`,
  `MCP_INGEST_NAME_INVALID`, `MCP_INTERNAL`, `MCP_RESPONSE_TOO_LARGE`, `MCP_TOOL_UNKNOWN` e
  `MCP_UNAVAILABLE`. Erros de ferramenta voltam como `isError: true` com `{codigo, mensagem}`.
- **stdout limpo (T21)**: logs só em stderr (`mcp/logging.py`); o teste do cliente real
  (`e982408`) falha se o stdout tiver lixo.
- **Verificação ponta a ponta** (H8 `e982408`, H10): cliente real do SDK por stdio lista e chama
  cada ferramenta; `tests/integration/test_mcp_e2e.py` gera um DOCX sintético, roda
  `prometeu ingest` e acha a nota por `buscar` e `ler_nota`. O CI tem o job `mcp`
  (ubuntu, macos e windows), ainda sem execução.
- **Documentação para o usuário** (`74989b5`): o README traz a configuração para Claude
  Code, Claude Desktop, Codex e Hermes.

## Notas de entidade na exibição (2026-12-22)

A nota gerada de uma entidade tem dois nós no índice: o da entidade (`norma-lei-8078-1990`, de
quem cita) e o `documento` do arquivo (`nota-<16 hex>`, seção 4.2). O segundo é necessário: é o
alvo dos wikilinks (`[[lei-8078-1990]]`) e o dono da seção do usuário. O que faltava era dizer
que ele não é um documento a mais; o Universo mostrava a lei duas vezes. Fica assim, em
`graph/consultas.py`, sem mudar o índice:

- **`subgrafo` (`/api/grafo`)**: o nó da nota não aparece; as sinapses dele passam para a
  entidade, que também recebe a `pasta` da nota. Uma sinapse entre a nota e a própria entidade
  não vira laço. `foco` na nota vale pelo da entidade.
- **`mapa`**: `documentos` e `nos_por_tipo.documento` não a incluem. `pastas` e `arquivos` contam
  o disco, com ela.
- **`buscar`**: o nó `documento` dela não é resultado (a entidade já é); os trechos da seção do
  usuário são. Com filtro de tag ele volta, porque a tag é da nota e a entidade não a tem.
- **`ler_nota` da entidade**: devolve o caminho, as tags e o texto da nota (a seção do usuário).
  O leitor (`/api/nota/<id>`) deduz o arquivo do id da entidade e recebe as tags da nota.
- **Órfã (P8)**: sem nó de entidade, não aparece no subgrafo global nem é contada; a busca nos
  trechos e o `foco` nela continuam funcionando.
- **Cópia fora do caminho do próprio id**: é nota do usuário (seção 4.2) e aparece como documento.
- **`estatisticas`, `vizinhanca` e `caminho`** continuam descrevendo o índice como ele é.
