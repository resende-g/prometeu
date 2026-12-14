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

## Origem dos textos

- **Atos oficiais** (sem proteção autoral, Lei 9.610/1998 art. 8º IV): Constituição Federal, leis, decretos, MPs, decisões de STF/STJ/TST/TRFs, súmulas.
- **Textos sintéticos**: escritos para este corpus, cobrindo armadilhas do `tdd.md` §4.1.
- **Nenhum** texto de doutrina, livro com direitos autorais, documento pessoal ou conteúdo de terceiros.

## Como acrescentar casos

1. Adicione o texto no `tests/support/vault.py` nas listas `TEXTOS_NORMAS`, `TEXTOS_JULGADOS`, etc.
2. Rode o gerador para criar a nota Markdown.
3. Use o `LeitorMarkdown` para obter as âncoras e posições reais dos trechos.
4. Adicione o registro JSONL neste arquivo com as arestas esperadas.
5. Atualize este README com a contagem de trechos por regra.

## Contagem atual (mínimo G1)

| Regra      | Trechos anotados |
|------------|-----------------|
| normas     | 40+             |
| julgados   | 30+             |
| órgãos     | 15+             |
| obras      | 10+             |
| pessoas    | 15+             |
| urls       | 5+              |
| tags       | 10+             |
| estrutura  | 50+             |
| links      | 20+             |

## Licença

Textos de atos oficiais: domínio público (Lei 9.610/1998, art. 8º, IV).
Textos sintéticos: obra original do projeto Prometeu, licenciada sob Apache-2.0 (licença da raiz).