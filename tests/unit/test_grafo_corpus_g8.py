"""Regra de pessoas (G8) medida sobre o corpus anotado da G1.

Mede só a regra ``pessoas`` com ``tests/support/grafo_medidor.py``: precisão ≥ 0,98.

Escopo:

* O corpus inteiro entra: registro sem ``pessoas`` anotadas é controle negativo (qualquer
  aresta extraída nele é falso positivo), e as pendentes Q2 (``pessoa-008`` e ``009``,
  homônimos sem obra/ISBN em comum) não são esperadas, então ligar ali também é falso positivo.
* As anotações positivas são as referências ABNT das seções ``Referências``/``Bibliografia``/
  ``Obras Citadas`` (``pessoa-001`` a ``007`` e ``obra-001`` a ``005``): o ``alvo`` é a obra
  (``obra-isbn-<13>``), o trecho é o autor na entrada. O id da pessoa (origem da aresta) não
  entra na chave do medidor; vai no campo informativo ``origem`` das anotações.
"""

from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_medidor import (
    Medida,
    carregar_corpus,
    extrair_arestas_do_corpus,
    medir,
)

from prometeu.graph.modelo import LimitesIndice
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras.pessoas import RegraPessoas

CORPUS = Path(__file__).parent.parent / "fixtures" / "grafo" / "corpus.jsonl"
PRECISAO_MINIMA = 0.98


def _extraidas(registro: dict[str, Any]) -> list[dict[str, Any]]:
    dados = registro["markdown_completo"].encode("utf-8")
    nota = LeitorMarkdown().ler(registro["arquivo"], dados, LimitesIndice())
    return [
        {
            "arquivo": registro["arquivo"],
            "regra": "pessoas",
            "tipo": aresta.tipo.value,
            "trecho": aresta.evidencia.trecho.split("#", 1)[1].removeprefix("^"),
            "inicio": aresta.evidencia.inicio,
            "fim": aresta.evidencia.fim,
            "alvo": aresta.destino,
        }
        for aresta in RegraPessoas().extrair(nota).arestas
    ]


@pytest.fixture(scope="module")
def registros() -> list[dict[str, Any]]:
    return carregar_corpus(CORPUS)


def medir_g8(registros: list[dict[str, Any]]) -> Medida:
    esperadas = [a for a in extrair_arestas_do_corpus(registros) if a["regra"] == "pessoas"]
    extraidas = [a for registro in registros for a in _extraidas(registro)]
    return medir(esperadas, extraidas)


@pytest.fixture(scope="module")
def medida(registros: list[dict[str, Any]]) -> Medida:
    return medir_g8(registros)


def test_precisao_pessoas_no_corpus(medida: Medida) -> None:
    m = medida.regras["pessoas"]
    assert m.precisao >= PRECISAO_MINIMA, (
        f"pessoas: precisão {m.precisao:.3f} < {PRECISAO_MINIMA} (tp={m.tp} fp={m.fp} fn={m.fn})"
    )


def test_homonimos_pendentes_q2_nao_ligam(registros: list[dict[str, Any]]) -> None:
    homonimos = [r for r in registros if r["arquivo"].endswith(("pessoa-008.md", "pessoa-009.md"))]

    assert len(homonimos) == 2
    assert all(_extraidas(r) == [] for r in homonimos)


def test_referencias_do_corpus_ligam_autor_a_obra(registros: list[dict[str, Any]]) -> None:
    extraidas = {
        (a["arquivo"].rsplit("/", 1)[-1], a["alvo"]) for r in registros for a in _extraidas(r)
    }

    assert len(extraidas) == 12
    assert ("obra-002.md", "obra-isbn-9788547201234") in extraidas
    assert ("pessoa-006.md", "obra-isbn-9788536112367") in extraidas


def test_autores_do_corpus_sao_links_e_nao_viram_pessoa(registros: list[dict[str, Any]]) -> None:
    # o frontmatter do corpus inteiro tem só [[congresso-nacional]] e [[presidencia-republica]]
    do_frontmatter = [a for r in registros for a in _extraidas(r) if a["trecho"] == "@autores"]

    assert do_frontmatter == []
