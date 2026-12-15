"""Regra de obras (G7) medida sobre o corpus anotado da G1 (``esperado.obras``).

Escopo e decisões onde o corpus e a regra se encontram:

* A medição lê o corpus inteiro: registro sem obra anotada é controle negativo (qualquer
  aresta extraída nele é falso positivo). Pendentes (``Q3``) o medidor ignora.
* **ISBN-10**: a arquitetura (4.2) manda ``obra-isbn-<13 dígitos>``; a regra converte o
  ISBN-10 em ISBN-13, e o corpus (``obra-004``, ``pessoa-006``) já anota o alvo em 13 dígitos.
* **Dígito verificador**: todos os ISBN anotados conferem (o corpus foi corrigido); o ISBN
  inválido de ``obra-005`` é negativa e não liga.
* O corpus não anota ``exemplar_de`` (o conversor ainda não grava ``origem.isbn``); a regra
  não emite essa aresta em nenhum registro do corpus.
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

from prometeu.graph.modelo import LimitesIndice, TipoAresta
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras.obras import RegraObras

CORPUS = Path(__file__).parent.parent / "fixtures" / "grafo" / "corpus.jsonl"
PRECISAO_MINIMA = 0.98


def _ancora_local(trecho: str) -> str:
    return trecho.split("#", 1)[1].removeprefix("^")


def _extraidas(registro: dict[str, Any]) -> list[dict[str, Any]]:
    dados = registro["markdown_completo"].encode("utf-8")
    nota = LeitorMarkdown().ler(registro["arquivo"], dados, LimitesIndice())
    return [
        {
            "arquivo": registro["arquivo"],
            "regra": "obras",
            "tipo": aresta.tipo.value,
            "trecho": _ancora_local(aresta.evidencia.trecho),
            "inicio": aresta.evidencia.inicio,
            "fim": aresta.evidencia.fim,
            "alvo": aresta.destino,
        }
        for aresta in RegraObras().extrair(nota).arestas
    ]


def medir_g7(registros: list[dict[str, Any]]) -> Medida:
    esperadas = [
        {**a, "regra": "obras"}
        for a in extrair_arestas_do_corpus(registros)
        if a["regra"] == "obras"
    ]
    extraidas = [a for registro in registros for a in _extraidas(registro)]
    return medir(esperadas, extraidas)


@pytest.fixture(scope="module")
def registros() -> list[dict[str, Any]]:
    return carregar_corpus(CORPUS)


def test_precisao_g7_no_corpus(registros: list[dict[str, Any]]) -> None:
    m = medir_g7(registros).regras["obras"]

    assert m.tp > 0, "o corpus não exercita a regra"
    assert m.precisao >= PRECISAO_MINIMA, (
        f"obras: precisão {m.precisao:.3f} < {PRECISAO_MINIMA} (tp={m.tp} fp={m.fp} fn={m.fn})"
    )


def test_cobertura_total_no_corpus(registros: list[dict[str, Any]]) -> None:
    m = medir_g7(registros).regras["obras"]

    assert m.fn == 0


def test_a_regra_nao_emite_exemplar_de_no_corpus(registros: list[dict[str, Any]]) -> None:
    tipos = {a["tipo"] for registro in registros for a in _extraidas(registro)}

    assert tipos <= {TipoAresta.CITA.value}
