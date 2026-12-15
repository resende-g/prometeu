"""Contrato das regras de extração do grafo (arquitetura, seção 3.3).

Fica num módulo próprio só para que cada regra importe o contrato sem ciclo com o pacote;
``prometeu.graph.regras`` o reexporta (``Extracao`` e ``RegraGrafo``).
"""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from prometeu.document.contracts import Diagnostic
from prometeu.graph.modelo import Aresta, No, NotaLida


@dataclass(frozen=True, slots=True)
class Extracao:
    """Resultado de uma regra para uma nota (P2: o design devolvia ``Iterable[Aresta]``).

    ``nos`` e ``arestas`` saem em ordem determinística; ``diagnosticos`` só leva código,
    contagem e mensagem fixa, nunca texto da nota.
    """

    nos: tuple[No, ...]
    arestas: tuple[Aresta, ...]
    diagnosticos: tuple[Diagnostic, ...]


@runtime_checkable
class RegraGrafo(Protocol):
    """Regra pura: sem E/S, sem estado entre notas, saída ordenada e determinística."""

    nome: str  # "normas"
    versao: int  # sobe a cada mudança de comportamento

    def extrair(self, nota: NotaLida) -> Extracao: ...
