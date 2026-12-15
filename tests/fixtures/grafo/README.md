# Corpus Anotado do Grafo — Fixtures para G1

## Formato

Arquivo: `corpus.jsonl` (JSON Lines, um registro por nota, LF, separadores compactos).

Cada registro:
```json
{
  "arquivo": "prometeu/documentos/norma-001.md",
  "markdown_completo": "Markdown completo da nota (frontmatter + corpo)",
  "texto": "Markdown do parágrafo anotado (informativo)",
  "esperado": {
    "normas": [
      {"regra": "normas", "tipo": "cita", "trecho": "p-0001", "texto": "art. 7º da Lei 13.709/2018",
       "inicio": 77, "fim": 103, "alvo": "norma-lei-13709-2018-art-7"}
    ],
    "julgados": [], "orgaos": [], "obras": [], "pessoas": [],
    "urls": [], "tags": [], "estrutura": [], "links": []
  }
}
```

Campos de cada aresta:

- `regra`: regra que deve extrair a aresta (`normas`, `julgados`, `orgaos`, `obras`, `pessoas`,
  `urls`, `tags`, `estrutura`, `links`).
- `tipo`: tipo da aresta (`cita`, `parte_de`, `julgado_por`, `emitida_por`, `exemplar_de`,
  `autor_de`, `marcado_com`, `menciona`, `linka`, `contem`).
- `trecho`: âncora local do trecho **como o `LeitorMarkdown` a devolve** (`p-0001` só em nota
  PROMETEU; `b-NNNN` nas notas do usuário e nos blocos sem âncora; `@tags` para as tags do
  frontmatter, cujo texto é as tags da nota juntas por `\n`).
- `texto`: o trecho anotado, **substring literal do texto plano** (`Trecho.texto`) daquela âncora.
  É a verdade da anotação; `inicio`/`fim` são derivados dele.
- `inicio`/`fim`: posições em code points dentro de `Trecho.texto` (texto plano, sem sintaxe),
  com `Trecho.texto[inicio:fim] == texto` e `inicio < fim`. Calculados por busca da substring;
  se ela não existe ou aparece mais de uma vez, a aresta vira `pendente` em vez de receber
  posição inventada.
- `alvo`: destino da aresta. Entidades: id estável (`arquitetura.md` §4.2). **`linka`: o destino
  cru, como escrito** (é o que a regra de links entrega; a resolução é do G10). **`menciona`
  de URL**: `url-` + 16 hex do SHA-256 da URL normalizada (§4.2). Vazio = **negativa**
  ("não liga"): não é aresta esperada, e se a regra ligar ali a aresta extraída é falso positivo.
- `resolvido`: (só em `linka`) o alvo resolvido que a primeira anotação guardava; informativo
  para o G10, não medido.
- `nota`: (opcional) descrição curta da armadilha das negativas.
- `pendente`: (opcional) `"Q2"`, `"Q3"` ou `"revisar-offset"`. O medidor ignora estas arestas
  (e `test_corpus_e_valido` não confere o offset delas). `revisar-offset`: o texto anotado não
  existe ou é ambíguo no texto plano.

## Convenções de anotação (o que `texto` cobre)

- **Normas**: da primeira palavra da citação (`art.`, `§`, `caput`, `Decreto`, `Lei`) até o fim
  do identificador da lei ou da sigla: `art. 7º da Lei 13.709/2018`, `§ 1º do art. 58 da CLT`,
  `art. 6º, III, do CDC`, `Decreto 10.000/2019, art. 1º`. Em enumeração com a lei no fim
  (`art. 7º e o art. 8º da Lei 13.709/2018`) cada artigo vai até o fim da lei: o do art. 7º cobre
  o trecho todo e o do art. 8º, só a sua parte. Artigo e lei em frases diferentes não ligam.
- **Julgados**: classe + número (+ `/UF` colado) com a cadeia de recursos (`AgInt no REsp
  111.111/SP`, `EDcl no RE 222.222/ES`, sem o `nos`/`no` que o antecede); súmula inclui o
  tribunal (`Súmula 123 do STJ`, `Súmula Vinculante 44 do STF`).
- **Órgãos**: a sigla entre parênteses quando existe (`Supremo Tribunal Federal (STF)` → `STF`);
  sem sigla no texto, o nome (`Congresso Nacional`).
- **Obras**: o `ISBN <número>` (rótulo incluso), em referência de seção Referências/Bibliografia/
  Obras Citadas; só ISBN com dígito verificador válido liga, e o alvo é `obra-isbn-<13 dígitos>`
  (ISBN-10 convertido). **Pessoas**: `autor_de` da referência ABNT; o texto é o autor como escrito
  na entrada (`DINIZ, Maria Helena`) e o `alvo` é a obra do ISBN dessa entrada. O campo
  informativo `origem` guarda o id da pessoa (`pessoa-<slug>-<8 hex>`, §4.2), calculado com o id
  do documento e o nome; o medidor não o compara.
- **Links**: o texto visível do link no texto plano (o apelido, ou o alvo com `#âncora` se não
  há apelido), igual ao `inicio`/`fim` do `Link` do parser.
- **URLs**: `menciona` cobre a URL solta; `linka` para URL (link Markdown) cobre o texto visível.
- **Tags**: cada tag do frontmatter, na posição dela em `\n`.join(tags).

## Origem dos textos

- **Atos oficiais** (sem proteção autoral, Lei 9.610/1998 art. 8º IV): Constituição Federal, leis, decretos, MPs, decisões de STF/STJ/TST/TRFs, súmulas.
- **Textos sintéticos**: escritos para este corpus, cobrindo armadilhas do `tdd.md` §4.1.
- **Nenhum** texto de doutrina, livro com direitos autorais, documento pessoal ou conteúdo de terceiros.

## Tipos de nota

- `prometeu/*`: documentos PROMETEU (frontmatter `prometeu: 1`, `tipo: documento`, `id:
  doc-<8 hex>`, âncoras `^p-NNNN`, sentinela e seção do usuário). 127 registros.
- `usuario/*`: **notas do usuário** (22): sem `prometeu: 1`, só `tags:` no frontmatter, sem
  âncoras geradas nem sentinela. O título é `b-0001` e o parágrafo anotado é `b-0002` (P3).
  Testam links e URLs sobre nota do usuário.
- `canario.md`: nota do usuário mínima com o texto canário (T17).

## Armadilhas cobertas por regra

### Normas (positivos 44 + negativos 14)
- ✅ Artigo e lei na mesma frase (liga) × em frases diferentes (não liga; `norma-004`)
- ✅ "desta Lei"/"da referida Lei"/"Este Código"/"Esta Constituição" sozinho (não liga)
- ✅ Sigla da tabela fechada (LGPD, CF/88, CDC, CLT, CPC, CC, Marco Civil) × sigla dentro de palavra (não liga)
- ✅ Várias normas na mesma frase
- ✅ Parágrafo (§), inciso (III), alínea (LIV), caput
- ✅ Número com e sem ponto de milhar (`13.709/2018`, `13709/2018`; `8.078/1990`, `8078/1990`; `10.406/2002`, `10406/2002`)
- ✅ Sigla sozinha sem artigo (CC, CLT, CP — não liga)

### Julgados (positivos 31 + negativos 11)
- ✅ REsp/AgInt/AREsp (STJ), ADI/ADPF/RE/HC (STF) com número
- ✅ Classe sem número (não liga): REsp, ADI, RE, HC, AI, MS, EDcl
- ✅ Súmula com tribunal explícito (liga) × sem tribunal (não liga)
- ✅ Súmula Vinculante (sempre STF)
- ✅ Classe ambígua (ex.: "AI", "HC") sem tribunal (não liga)
- ✅ Tribunal explícito diferente da classe (ex.: RE no STJ)
- ✅ EDcl seguem tribunal do recurso principal

### Órgãos (positivos 16 + negativo 1)
- ✅ Siglas canônicas: STF, STJ, CNJ, TRF1–5, TST, CNMP, Congresso Nacional, Presidência da República, Ministério da Justiça, ANPD, BACEN, BCB
- ✅ Sigla ambígua sozinha ignorada (TRF sem região)

### Links (positivos 11 + 1 negativa; mais 3 `linka` para URL anotados em `urls`)
- ✅ Wikilink simples, com apelido, com âncora `#s-0001`
- ✅ Embed (imagem/PDF) `![[...]]`
- ✅ Link Markdown `[texto](alvo)` com e sem título
- ✅ Link Markdown para URL externa (`linka`, alvo cru = a URL)
- ✅ Alvo inexistente (não liga; resolução é do G10)

### URLs (positivos 10: 7 `menciona` + 3 `linka`)
- ✅ URL solta (HTTP, HTTPS, www sem esquema) → `menciona`
- ✅ Link Markdown para URL → `linka` (extraído pela regra `links`)
- ✅ E-mail → `menciona`
- ✅ URL com porta (`localhost:8080`)

### Obras (positivos 5 + 1 negativa + 1 pendente Q3)
- ✅ ISBN-13 válido em seção Referências/Bibliografia/Obras Citadas
- ✅ ISBN-10 válido
- ✅ ISBN com dígito verificador inválido (não liga)
- ⏳ Referência ABNT fora de seção — pendente Q3 (ISBN do documento)

### Pessoas (positivos 7 + 2 pendentes Q2)
- ✅ Autores com obra/ISBN comum inequívoco
- ⏳ Homônimos sem obra/ISBN comum — pendente Q2

### Tags, Estrutura
- ✅ Tags do frontmatter (`marcado_com`): 8 arestas em `tags-001` a `003`, com pseudotrecho `@tags`.
- ❌ Estrutura não é anotada (0 arestas `contem`); fica em `test_grafo_parser.py` e `test_grafo_rules_estrutura.py`.

## Contagem atual (sem pendentes)

| Regra      | Positivos | Negativas | Pendentes |
|------------|-----------|-----------|-----------|
| normas     | 44        | 14        | 0         |
| julgados   | 31        | 11        | 0         |
| órgãos     | 16        | 1         | 0         |
| obras      | 5         | 1         | 1 (Q3)    |
| pessoas    | 7         | 0         | 2 (Q2)    |
| urls       | 10        | 0         | 0         |
| tags       | 8         | 0         | 0         |
| estrutura  | 0         | 0         | 0         |
| links      | 11        | 1         | 0         |
| notas do usuário | 23 (22 `usuario/*` + `canario.md`) | | |

`test_corpus_e_valido` exige esses mínimos sem contar pendentes: normas ≥ 40, julgados ≥ 30,
órgãos ≥ 15, links ≥ 10, URLs ≥ 8, obras ≥ 5, pessoas ≥ 5 e ≥ 10 notas do usuário.

## Baseline e medição G3

`baseline.json` (formato `tdd.md` §5.2, JSON canônico) guarda a medição das regras G3 sobre o
corpus; só muda por commit explícito, com a medição no corpo. O escopo da medição está no
docstring de `tests/unit/test_grafo_corpus_g3.py` (links e URLs no corpus inteiro; tags nos
registros com tags anotadas; `linka` é da regra `links`; estrutura não anotada).

| Regra | Precisão | Cobertura | tp | fp | fn |
|-------|----------|-----------|----|----|----|
| links | 1,0      | 1,0       | 14 | 0  | 0  |
| tags  | 1,0      | 1,0       | 8  | 0  | 0  |
| urls  | 1,0      | 0,714     | 5  | 0  | 2  |

Os 2 `fn` de URLs são `www.planalto.gov.br` e `douglas@example.com`: a regra de URLs só aceita
`http://`/`https://` (decisão do G3), mas o corpus os anota como `menciona`.

## Pendências

- **Q2** (desambiguação de pessoas): 2 registros `"pendente": "Q2"` — homônimos sem obra/ISBN comum.
- **Q3** (ISBN do documento): 1 registro `"pendente": "Q3"` — referência ABNT fora de seção Referências.
- **`revisar-offset`**: nenhum. Todas as arestas têm texto e posição conferidos.
- **Lacunas de anotação conhecidas** (as regras G4–G8 decidem): registros de um tipo citam
  entidades de outro sem anotá-las (ex.: `julgado-022` cita a Lei 13.709/2018; `norma-017` e
  `norma-018` têm `LGPD` sem aresta). Meça cada regra de entidade nos registros anotados para
  ela ou anote o que falta, com evidência.

## Licença

Textos de atos oficiais: domínio público (Lei 9.610/1998, art. 8º, IV).
Textos sintéticos: obra original do projeto Prometeu, licenciada sob Apache-2.0 (licença da raiz).
