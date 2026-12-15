"""Regra de obras: ``cita`` (trecho → obra) e ``exemplar_de`` (documento → obra), por ISBN.

Puro: sem E/S, sem rede e sem estado entre notas.

Decisões onde a arquitetura não fixa:

* **Só ISBN com dígito verificador válido** vira obra, ISBN-10 ou ISBN-13. Inválido é
  ignorado, sem aviso. **Referência ABNT sem ISBN não vira obra**: a chave
  ``obra-<slug>-<8 hex>`` (arquitetura 4.2) fica fora do G7, pois o título e o autor de uma
  referência livre não têm delimitação confiável (não ligar na dúvida).
* **Onde extrair**: só em trecho cuja seção, ou uma seção ancestral dela, se chama
  Referências, Referências bibliográficas, Bibliografia ou Obras citadas (sem distinguir
  maiúsculas e acentos; numeração inicial e ``:``/``.`` finais são ignorados). ISBN fora delas,
  em nota sem seção ou em título de seção, é ignorado. O título de seção irmã não herda.
* **Formas aceitas**: o rótulo ``ISBN``, ``ISBN-10`` ou ``ISBN-13`` (sem distinguir
  maiúsculas, não colado em palavra), ``:`` e espaços opcionais, e o número com hifens
  opcionais entre dígitos (10 ou 13 dígitos; o último do ISBN-10 pode ser ``X``). Separador
  por espaço dentro do número não vale. Número colado em mais dígitos ou letras é ignorado.
  A evidência cobre o rótulo e o número (``ISBN 978-...``), como no corpus.
* **Id do nó** (arquitetura 4.2): ``obra-isbn-<13 dígitos>``. O ISBN-10 é convertido para
  ISBN-13 (prefixo 978 e novo dígito verificador), de modo que as duas formas do mesmo livro
  dão um nó só. (O corpus anota ``obra-isbn-<10 dígitos>``; ver ``test_grafo_corpus_g7.py``.)
* **``exemplar_de`` (Q3)**: o ISBN do documento vem dos metadados do EPUB, quando o conversor
  os grava em ``origem.isbn`` do frontmatter. Sem esse campo, ou com ISBN inválido, não há
  aresta. **O ISBN de uma referência nunca vira o do documento**: citar um livro não é ser o
  livro, e casar título de referência com o título do documento seria heurística frágil.
  A evidência usa o pseudotrecho ``<doc>#@isbn`` (como ``@tags``), cujo texto é o ISBN
  como escrito; ``inicio``/``fim`` cobrem o texto todo.
* O nó ``obra`` é entidade compartilhada (``arquivo`` nulo), com título ``ISBN <13 dígitos>``
  e o atributo ``isbn``. O mesmo ISBN repetido gera um nó e uma ocorrência por aparição. O
  teto ``max_ocorrencias`` mantém as primeiras (``INDEX_LIMIT``) e só os nós das ocorrências
  mantidas saem.

As expressões são lineares: repetições limitadas, sem quantificador aninhado.
"""

import re
import unicodedata
from collections.abc import Mapping

from prometeu.graph.modelo import Aresta, LimitesIndice, No, NotaLida, TipoAresta, TipoNo
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import evidencia, ids_dos_trechos, limitar, ordem_dos_trechos

_ISBN = re.compile(
    r"(?<![A-Za-z0-9])(?i:ISBN)(?:-1[03])?:?[ \t]*"
    r"(\d(?:-?\d){8}(?:(?:-?\d){4}|-?[\dXx]))(?!-?[0-9A-Za-z])"
)
_SO_O_NUMERO = re.compile(r"\d(?:-?\d){8}(?:(?:-?\d){4}|-?[\dXx])")
_NUMERACAO = re.compile(r"^[\d.)\s]+")
_SECOES = frozenset({"referencias", "referencias bibliograficas", "bibliografia", "obras citadas"})
_TAMANHO_ISBN_10 = 10
_TAMANHO_ISBN_13 = 13


def _normalizar_titulo(titulo: str) -> str:
    sem_marcas = "".join(
        c for c in unicodedata.normalize("NFKD", titulo) if not unicodedata.combining(c)
    )
    sem_numeracao = _NUMERACAO.sub("", sem_marcas.casefold().strip())
    return " ".join(sem_numeracao.strip(" :.").split())


def _digito_13(doze: str) -> int:
    soma = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(doze))
    return (10 - soma % 10) % 10


def isbn_13(escrito: str) -> str | None:
    """Os 13 dígitos do ISBN (convertido de ISBN-10 se preciso), ou ``None`` se inválido."""
    digitos = escrito.replace("-", "").upper()
    if len(digitos) == _TAMANHO_ISBN_13:
        if not digitos.isdigit():
            return None
        return digitos if _digito_13(digitos[:12]) == int(digitos[12]) else None
    if len(digitos) != _TAMANHO_ISBN_10 or not digitos[:9].isdigit():
        return None
    soma = sum((10 if c == "X" else int(c)) * (10 - i) for i, c in enumerate(digitos))
    if soma % 11 != 0:
        return None
    base = "978" + digitos[:9]
    return base + str(_digito_13(base))


def id_da_obra(isbn13: str) -> str:
    """Id estável do nó ``obra`` por ISBN (arquitetura 4.2)."""
    return f"obra-isbn-{isbn13}"


def _secoes_de_referencias(nota: NotaLida) -> frozenset[str]:
    """Ids das seções de referências e de todas as que descendem delas."""
    pai = {secao.id: secao.pai for secao in nota.secoes}
    raiz = {secao.id for secao in nota.secoes if _normalizar_titulo(secao.titulo) in _SECOES}
    dentro: set[str] = set()
    for secao in nota.secoes:
        atual: str | None = secao.id
        while atual is not None:
            if atual in raiz:
                dentro.add(secao.id)
                break
            atual = pai[atual]
    return frozenset(dentro)


def _isbn_do_documento(nota: NotaLida) -> tuple[str, str] | None:
    """``(isbn como escrito, 13 dígitos)`` de ``origem.isbn``, se houver e for válido."""
    origem = nota.frontmatter.get("origem")
    if not isinstance(origem, Mapping):
        return None
    escrito = origem.get("isbn")
    if not isinstance(escrito, str) or _SO_O_NUMERO.fullmatch(escrito) is None:
        return None
    valido = isbn_13(escrito)
    return (escrito, valido) if valido else None


class RegraObras:
    """``cita`` e ``exemplar_de`` para obras com ISBN válido. Sem estado entre notas."""

    __slots__ = ("_limites",)

    nome: str = "obras"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def _no(self, isbn13: str) -> No:
        return No(
            id_da_obra(isbn13),
            TipoNo.OBRA,
            f"ISBN {isbn13}",
            None,
            None,
            {"isbn": isbn13},
        )

    def extrair(self, nota: NotaLida) -> Extracao:
        achadas: list[tuple[Aresta, No]] = []
        proprio = _isbn_do_documento(nota)
        if proprio is not None:
            escrito, isbn_proprio = proprio
            no = self._no(isbn_proprio)
            aresta = Aresta(
                nota.id,
                no.id,
                TipoAresta.EXEMPLAR_DE,
                evidencia(nota, f"{nota.id}#@isbn", 0, len(escrito), self.nome, self.versao),
            )
            achadas.append((aresta, no))

        validas = _secoes_de_referencias(nota)
        ids = ids_dos_trechos(nota)
        ordem = ordem_dos_trechos(nota)
        if validas:
            for trecho in sorted(nota.trechos, key=lambda t: ordem[t.ancora]):
                if trecho.secao not in validas or "isbn" not in trecho.texto.casefold():
                    continue
                for achado in _ISBN.finditer(trecho.texto):
                    isbn13 = isbn_13(achado.group(1))
                    if isbn13 is None:
                        continue
                    no = self._no(isbn13)
                    aresta = Aresta(
                        ids[trecho.ancora],
                        no.id,
                        TipoAresta.CITA,
                        evidencia(
                            nota,
                            ids[trecho.ancora],
                            achado.start(),
                            achado.end(),
                            self.nome,
                            self.versao,
                        ),
                    )
                    achadas.append((aresta, no))
        mantidas, avisos = limitar(self.nome, achadas, self._limites.max_ocorrencias)
        nos = {no.id: no for _, no in mantidas}
        return Extracao(tuple(nos.values()), tuple(aresta for aresta, _ in mantidas), avisos)
