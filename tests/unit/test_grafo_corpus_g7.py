"""Regra de obras (G7) medida sobre o corpus anotado da G1 (``esperado.obras``).

Escopo e decisões onde o corpus e a regra se encontram:

* A medição lê o corpus inteiro: registro sem obra anotada é controle negativo (qualquer
  aresta extraída nele é falso positivo). Pendentes (``Q3``) o medidor ignora.
* **ISBN-10**: a arquitetura (4.2) manda ``obra-isbn-<13 dígitos>``, e a regra converte o
  ISBN-10 em ISBN-13 para que as duas formas do livro sejam um nó só. O corpus anota
  ``obra-isbn-<10 dígitos>`` (``obra-004``). A medição pura, com o id do corpus, falha por
  isso e fica marcada ``xfail(strict=True)``; a medição seguinte converte o alvo anotado
  para ISBN-13 e é a que exige precisão ≥ 0,98.
* **Dígito verificador**: a maioria dos ISBN anotados em ``obra-001`` a ``obra-005`` tem
  dígito verificador inválido (só o de ``obra-002`` confere). A regra os ignora, como o
  plano manda; isso derruba a cobertura, não a precisão.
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
from prometeu.graph.regras.obras import RegraObras, isbn_13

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


def _alvo_em_isbn_13(alvo: str) -> str:
    """``obra-isbn-8536112369`` → ``obra-isbn-9788536112367`` (ISBN-10 anotado como 10 dígitos)."""
    digitos = alvo.removeprefix("obra-isbn-")
    convertido = isbn_13(digitos) if len(digitos) == 10 else digitos  # noqa: PLR2004
    return f"obra-isbn-{convertido or digitos}"


def medir_g7(registros: list[dict[str, Any]], *, alvos_em_isbn_13: bool) -> Medida:
    esperadas = [
        {
            **a,
            "regra": "obras",
            "alvo": _alvo_em_isbn_13(a["alvo"]) if alvos_em_isbn_13 else a["alvo"],
        }
        for a in extrair_arestas_do_corpus(registros)
        if a["regra"] == "obras"
    ]
    extraidas = [a for registro in registros for a in _extraidas(registro)]
    return medir(esperadas, extraidas)


@pytest.fixture(scope="module")
def registros() -> list[dict[str, Any]]:
    return carregar_corpus(CORPUS)


def test_precisao_g7_no_corpus_com_alvos_em_isbn_13(registros: list[dict[str, Any]]) -> None:
    m = medir_g7(registros, alvos_em_isbn_13=True).regras["obras"]

    assert m.tp > 0, "o corpus não exercita a regra"
    assert m.precisao >= PRECISAO_MINIMA, (
        f"obras: precisão {m.precisao:.3f} < {PRECISAO_MINIMA} (tp={m.tp} fp={m.fp} fn={m.fn})"
    )


@pytest.mark.xfail(
    strict=True,
    reason="corpus: ISBN anotados em obra-001/003/004/005 têm dígito verificador inválido",
)
def test_cobertura_total_com_alvos_como_anotados(registros: list[dict[str, Any]]) -> None:
    # Documenta a divergência corpus × regra: 4 dos 5 ISBN anotados não passam no dígito
    # verificador (e o de obra-004 é ISBN-10 com id de 10 dígitos). Sai quando o corpus for
    # corrigido com ISBN válidos.
    m = medir_g7(registros, alvos_em_isbn_13=False).regras["obras"]

    assert m.fn == 0


def test_a_regra_nao_emite_exemplar_de_no_corpus(registros: list[dict[str, Any]]) -> None:
    tipos = {a["tipo"] for registro in registros for a in _extraidas(registro)}

    assert tipos <= {TipoAresta.CITA.value}
