"""Regras de extração do grafo (arquitetura, seção 3.3; gate G).

Cada regra é um objeto **puro** — sem E/S, sem rede, sem estado entre notas — que lê uma
``NotaLida`` e devolve uma ``Extracao`` (nós, arestas-ocorrência com ``Evidencia`` completa e
avisos) em ordem determinística. O teto ``LimitesIndice.max_ocorrencias`` é recebido no
construtor (``extrair`` só recebe a nota) e, ao ser atingido, mantém as primeiras ocorrências
e avisa com ``INDEX_LIMIT``.

Regras: estrutura, links, tags e URLs (G3) e as de entidades: normas (G4), julgados (G5),
órgãos (G6), obras (G7) e pessoas (G8).
"""

from prometeu.graph.regras._base import Extracao, RegraGrafo
from prometeu.graph.regras.estrutura import RegraEstrutura
from prometeu.graph.regras.julgados import RegraJulgados
from prometeu.graph.regras.links import RegraLinks
from prometeu.graph.regras.normas import RegraNormas
from prometeu.graph.regras.obras import RegraObras
from prometeu.graph.regras.orgaos import RegraOrgaos
from prometeu.graph.regras.pessoas import RegraPessoas
from prometeu.graph.regras.tags import RegraTags
from prometeu.graph.regras.urls import RegraUrls

__all__ = [
    "Extracao",
    "RegraEstrutura",
    "RegraGrafo",
    "RegraJulgados",
    "RegraLinks",
    "RegraNormas",
    "RegraObras",
    "RegraOrgaos",
    "RegraPessoas",
    "RegraTags",
    "RegraUrls",
]
