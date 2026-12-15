# Corpus Anotado do Grafo — Fixtures para G1

## Formato

Arquivo: `corpus.jsonl` (JSON Lines, um registro por documento).

Cada registro:
```json
{
  "arquivo": "nome-do-arquivo.md",
  "texto": "Markdown completo da nota (frontmatter + corpo)",
  "esperado": {
    "normas": [
      {"regra": "normas", "tipo": "cita", "trecho": "âncora do trecho", "inicio": 0, "fim": 10, "alvo": "norma-lei-13709-2018-art-7"}
    ],
    "julgados": [],
    "orgaos": [],
    "obras": [],
    "pessoas": [],
    "urls": [],
    "tags": [],
    "estrutura": [],
    "links": []
  }
}
```

- `regra`: nome da regra que deve extrair a aresta (`normas`, `julgados`, `orgaos`, `obras`, `pessoas`, `urls`, `tags`, `estrutura`, `links`).
- `tipo`: tipo da aresta (`cita`, `parte_de`, `julgado_por`, `emitida_por`, `exemplar_de`, `autor_de`, `marcado_com`, `menciona`, `linka`, `contem`).
- `trecho`: âncora do trecho de origem (ex.: `p-0001`, `b-0001`).
- `inicio`/`fim`: posições em code points dentro de `Trecho.texto` (texto plano, sem sintaxe).
- `alvo`: id estável do nó destino (conforme `arquitetura.md` §4.2).
- `nota`: (opcional) descrição curta da armadilha para casos negativos ("não liga").
- `pendente`: (opcional) `"Q2"` ou `"Q3"` — o medidor ignora estes registros.

## Origem dos textos

- **Atos oficiais** (sem proteção autoral, Lei 9.610/1998 art. 8º IV): Constituição Federal, leis, decretos, MPs, decisões de STF/STJ/TST/TRFs, súmulas.
- **Textos sintéticos**: escritos para este corpus, cobrindo armadilhas do `tdd.md` §4.1.
- **Nenhum** texto de doutrina, livro com direitos autorais, documento pessoal ou conteúdo de terceiros.

## Armadilhas cobertas por regra

### Normas (≥ 40 trechos positivos + 13 negativos)
- ✅ Artigo e lei na mesma frase (liga) × em frases diferentes (não liga)
- ✅ "desta Lei"/"da referida Lei"/"Este Código"/"Esta Constituição" sozinho (não liga)
- ✅ Sigla da tabela fechada (LGPD, CF/88, CDC, CLT, CPC, CC, Marco Civil) × sigla dentro de palavra (não liga)
- ✅ Várias normas na mesma frase
- ✅ Parágrafo (§), inciso (III), alínea (LIV), caput
- ✅ Número com e sem ponto de milhar (`13.709/2018`, `13709/2018`; `8.078/1990`, `8078/1990`; `10.406/2002`, `10406/2002`)
- ✅ Sigla sozinha sem artigo (CC, CLT, CP, CPC, CDC — não liga)

### Julgados (≥ 30 trechos positivos + 11 negativos)
- ✅ REsp/AgInt/AREsp (STJ), ADI/ADPF/RE/HC (STF) com número
- ✅ Classe sem número (não liga): REsp, ADI, RE, HC, AREsp, AI, MS, EDcl
- ✅ Súmula com tribunal explícito (liga) × sem tribunal (não liga)
- ✅ Súmula Vinculante (sempre STF)
- ✅ Classe ambígua (ex.: "AI", "HC") sem tribunal (não liga)
- ✅ Tribunal explícito diferente da classe (ex.: RE no STJ)
- ✅ EDcl seguem tribunal do recurso principal

### Órgãos (≥ 15 trechos positivos + 1 negativo)
- ✅ Siglas canônicas: STF, STJ, CNJ, TRF1–5, TST, CNMP, Congresso Nacional, Presidência da República, Ministério da Justiça, ANPD, BACEN, BCB
- ✅ Sigla ambígua sozinha ignorada (TRF sem região)

### Links (≥ 10 trechos positivos + 1 negativo)
- ✅ Wikilink simples, com apelido, com âncora `#s-0001`
- ✅ Embed (imagem/PDF) `![[...]]`
- ✅ Link Markdown `[texto](alvo)` com e sem título
- ✅ Link Markdown para URL externa (vira `url` com tipo `linka`)
- ✅ Alvo inexistente (não liga)

### URLs (≥ 8 trechos positivos: `menciona` + `linka`)
- ✅ URL solta (HTTP, HTTPS, www sem esquema) → `menciona`
- ✅ Link Markdown para URL → `linka`
- ✅ E-mail escapado → `menciona`
- ✅ URL com porta (`localhost:8080`)

### Obras (≥ 5 trechos positivos + 2 negativos/pendentes)
- ✅ ISBN-13 válido em seção Referências/Bibliografia/Obras Citadas
- ✅ ISBN-10 válido
- ✅ ISBN com dígito verificador inválido (não liga)
- ⏳ Referência ABNT fora de seção — pendente Q3 (ISBN do documento)

### Pessoas (≥ 5 trechos positivos + 2 pendentes)
- ✅ Autores com obra/ISBN comum inequívoco
- ⏳ Homônimos sem obra/ISBN comum — pendente Q2

### Tags, Estrutura
- ✅ Tags do frontmatter (`marcado_com`)
- ✅ Estrutura hierárquica (seções, trechos) — testada em `test_grafo_parser.py`

## Contagem atual (mínimo G1)

| Regra      | Trechos positivos | Trechos negativos | Pendentes |
|------------|-------------------|-------------------|-----------|
| normas     | 45                | 13                | 0         |
| julgados   | 31                | 11                | 0         |
| órgãos     | 16                | 1                 | 0         |
| obras      | 5                 | 2                 | 1 (Q3)    |
| pessoas    | 7                 | 2                 | 2 (Q2)    |
| urls       | 10                | 0                 | 0         |
| tags       | 8                 | 0                 | 0         |
| estrutura  | 0*                | 0                 | 0         |
| links      | 11                | 1                 | 0         |

* Estrutura não tem arestas "positivas" no corpus; é testada em `test_grafo_parser.py::test_estrutura_gera_contem`.

## Pendências

- **Q2** (desambiguação de pessoas): 2 registros marcados com `"pendente": "Q2"` — homônimos sem obra/ISBN comum. O medidor ignora estes.
- **Q3** (ISBN do documento): 1 registro marcado com `"pendente": "Q3"` — referência ABNT fora de seção Referências. O medidor ignora este.

## Licença

Textos de atos oficiais: domínio público (Lei 9.610/1998, art. 8º, IV).
Textos sintéticos: obra original do projeto Prometeu, licenciada sob Apache-2.0 (licença da raiz).