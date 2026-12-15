"""Regras de extração do grafo (arquitetura, seção 3.3; gate G).

Cada regra é um objeto **puro** — sem E/S, sem rede, sem estado entre notas — que lê uma
``NotaLida`` e devolve uma ``Extracao`` (nós, arestas-ocorrência com ``Evidencia`` completa e
avisos) em ordem determinística. O teto ``LimitesIndice.max_ocorrencias`` é recebido no
construtor (``extrair`` só recebe a nota) e, ao ser atingido, mantém as primeiras ocorrências
e avisa com ``INDEX_LIMIT``.

Nesta tarefa (G3): estrutura, links, tags e URLs. As regras de entidades (normas, julgados,
órgãos, obras, pessoas) entram nas tarefas G4–G8.
"""

from prometeu.graph.regras._base import Extracao, RegraGrafo
from prometeu.graph.regras.estrutura import RegraEstrutura
from prometeu.graph.regras.links import RegraLinks
from prometeu.graph.regras.tags import RegraTags
from prometeu.graph.regras.urls import RegraUrls

__all__ = [
    "Extracao",
    "RegraEstrutura",
    "RegraGrafo",
    "RegraLinks",
    "RegraTags",
    "RegraUrls",
]
