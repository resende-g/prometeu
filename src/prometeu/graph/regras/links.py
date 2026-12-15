"""Regra de links: ``linka`` com o alvo **cru** (arquitetura 3.3, 4.1 e 5, passo 6; P10).

Cada link explícito do parser (wikilink, link Markdown — inclusive para URL — e embed) vira
uma ocorrência ``linka`` do trecho de origem. **Nada é resolvido aqui**: a resolução (caminho
exato, nome único, ambíguo não liga) é do indexador (G10), que também recalcula as
ocorrências quando a nota-alvo nasce, some ou muda de nome.

Decisões onde a arquitetura não fixa:

* ``Aresta.destino`` é o alvo **como escrito**, sem o apelido, tal como o parser o entregou
  (sem normalizar maiúsculas, ``.md`` nem ``..``). Se o link tem âncora de destino, ela vem
  colada com ``#`` (``pasta/Outra#Seção``; ``#fim`` para o link da própria nota), porque a
  ``Evidencia`` não tem lugar para ela. O parser só separa a âncora no primeiro ``#`` e, para
  URL com esquema, deixa a URL inteira (com fragmento) no alvo; o G10 distingue pelo esquema.
* A regra não cria nós: o alvo pode não existir. As arestas gravadas pelo indexador são as
  resolvidas (G10); estas são a forma crua, de onde ele parte.
* A evidência cobre o texto visível do link dentro do texto plano do trecho.
"""

from prometeu.graph.modelo import Aresta, LimitesIndice, Link, NotaLida, TipoAresta
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import evidencia, ids_dos_trechos, limitar, ordem_dos_trechos


def _destino_cru(link: Link) -> str:
    if link.ancora_alvo is None:
        return link.alvo
    return f"{link.alvo}#{link.ancora_alvo}"


class RegraLinks:
    """``linka``: link explícito (wikilink, Markdown ou embed). Sem estado entre notas."""

    __slots__ = ("_limites",)

    nome: str = "links"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def extrair(self, nota: NotaLida) -> Extracao:
        ids = ids_dos_trechos(nota)
        ordem = ordem_dos_trechos(nota)
        ordenados = sorted(
            nota.links,
            key=lambda link: (ordem[link.trecho], link.inicio, link.fim, _destino_cru(link)),
        )
        arestas = [
            Aresta(
                ids[link.trecho],
                _destino_cru(link),
                TipoAresta.LINKA,
                evidencia(nota, ids[link.trecho], link.inicio, link.fim, self.nome, self.versao),
            )
            for link in ordenados
        ]
        mantidas, avisos = limitar(self.nome, arestas, self._limites.max_ocorrencias)
        return Extracao((), mantidas, avisos)
