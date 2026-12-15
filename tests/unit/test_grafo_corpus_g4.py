"""Regra de normas (G4) medida sobre o corpus anotado da G1.

Mede só a regra ``normas``, com ``tests/support/grafo_medidor.py``: precisão ≥ 0,98.

Escopo (decisões onde o corpus e a G4 se encontram):

* **Registros com ``esperado.normas`` não vazio** (``norma-001`` a ``norma-050``, positivos e
  negativas). Os demais registros (julgados, órgãos, obras, notas do usuário) citam normas sem
  anotá-las (lacuna conhecida do README); medir ali contaria a anotação, não a regra.
* **Só ``cita``**: o corpus não anota ``parte_de``; as arestas ``parte_de`` da regra ficam
  fora da medição (são conferidas em ``test_grafo_rules_normas.py``).
* **Negativas** (``alvo`` vazio) não são esperadas; se a regra ligar ali, é falso positivo.
* ``trecho`` das extraídas é a âncora local (``p-0001``).
"""

from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_medidor import Medida, carregar_corpus, extrair_arestas_do_corpus, medir

from prometeu.graph.modelo import LimitesIndice, TipoAresta
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras.normas import RegraNormas

FIXTURES = Path(__file__).parent.parent / "fixtures" / "grafo"
CORPUS = FIXTURES / "corpus.jsonl"
PRECISAO_MINIMA = 0.98


def _extraidas(registro: dict[str, Any]) -> list[dict[str, Any]]:
    dados = registro["markdown_completo"].encode("utf-8")
    nota = LeitorMarkdown().ler(registro["arquivo"], dados, LimitesIndice())
    return [
        {
            "arquivo": registro["arquivo"],
            "regra": RegraNormas.nome,
            "tipo": aresta.tipo.value,
            "trecho": aresta.evidencia.trecho.split("#", 1)[1].removeprefix("^"),
            "inicio": aresta.evidencia.inicio,
            "fim": aresta.evidencia.fim,
            "alvo": aresta.destino,
        }
        for aresta in RegraNormas().extrair(nota).arestas
        if aresta.tipo is TipoAresta.CITA
    ]


def medir_g4(registros: list[dict[str, Any]]) -> Medida:
    escopo = [r for r in registros if r["esperado"].get("normas")]
    esperadas = [a for a in extrair_arestas_do_corpus(escopo) if a["regra"] == RegraNormas.nome]
    extraidas = [a for registro in escopo for a in _extraidas(registro)]
    return medir(esperadas, extraidas)


@pytest.fixture(scope="module")
def registros() -> list[dict[str, Any]]:
    return carregar_corpus(CORPUS)


@pytest.fixture(scope="module")
def medida(registros: list[dict[str, Any]]) -> Medida:
    return medir_g4(registros)


def test_corpus_exercita_a_regra_de_normas(registros: list[dict[str, Any]]) -> None:
    anotadas = [a for r in registros for a in r["esperado"].get("normas", [])]
    assert len(anotadas) == 58
    assert sum(1 for a in anotadas if a["alvo"]) == 44


def test_precisao_normas_no_corpus(medida: Medida) -> None:
    m = medida.regras["normas"]
    assert m.tp > 0, "o corpus não exercita a regra"
    assert m.precisao >= PRECISAO_MINIMA, (
        f"normas: precisão {m.precisao:.3f} < {PRECISAO_MINIMA} (tp={m.tp} fp={m.fp} fn={m.fn})"
    )
