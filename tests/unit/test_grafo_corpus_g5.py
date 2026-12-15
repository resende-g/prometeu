"""Regra de julgados (G5) medida sobre o corpus anotado da G1.

Escopo: só os registros com ``esperado.julgados`` (42 anotações: 31 positivas e 11 negativas);
cada negativa é controle negativo (se a regra ligar ali, é falso positivo). Só as arestas
``cita`` entram: o corpus não anota ``julgado_por``.
"""

from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_medidor import Medida, carregar_corpus, extrair_arestas_do_corpus, medir

from prometeu.graph.modelo import LimitesIndice, TipoAresta
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras.julgados import RegraJulgados

CORPUS = Path(__file__).parent.parent / "fixtures" / "grafo" / "corpus.jsonl"
PRECISAO_MINIMA = 0.98
# O corpus anota o id de AREsp como "are" (julgado-011): parece truncado de "aresp".
REGISTRO_SUSPEITO = "prometeu/julgados/julgado-011.md"


def _ancora_local(trecho: str) -> str:
    return trecho.split("#", 1)[1].removeprefix("^")


def _extraidas(registro: dict[str, Any]) -> list[dict[str, Any]]:
    dados = registro["markdown_completo"].encode("utf-8")
    nota = LeitorMarkdown().ler(registro["arquivo"], dados, LimitesIndice())
    return [
        {
            "arquivo": registro["arquivo"],
            "regra": "julgados",
            "tipo": a.tipo.value,
            "trecho": _ancora_local(a.evidencia.trecho),
            "inicio": a.evidencia.inicio,
            "fim": a.evidencia.fim,
            "alvo": a.destino,
        }
        for a in RegraJulgados().extrair(nota).arestas
        if a.tipo is TipoAresta.CITA
    ]


def medir_g5(registros: list[dict[str, Any]]) -> Medida:
    escopo = [r for r in registros if r["esperado"].get("julgados")]
    esperadas = [{**a, "regra": "julgados"} for a in extrair_arestas_do_corpus(escopo)]
    esperadas = [a for a in esperadas if a["regra"] == "julgados"]
    extraidas = [a for r in escopo for a in _extraidas(r)]
    return medir(esperadas, extraidas)


@pytest.fixture(scope="module")
def registros() -> list[dict[str, Any]]:
    return carregar_corpus(CORPUS)


def test_corpus_tem_as_42_anotacoes(registros: list[dict[str, Any]]) -> None:
    assert sum(len(r["esperado"].get("julgados", [])) for r in registros) == 42


@pytest.mark.xfail(
    strict=True,
    reason="corpus: julgado-011 anota o id de AREsp como 'julgado-stj-are-555555' "
    "(truncado; a regra gera 'aresp')",
)
def test_precisao_g5_no_corpus(registros: list[dict[str, Any]]) -> None:
    m = medir_g5(registros).regras["julgados"]
    assert m.tp > 0
    assert m.precisao >= PRECISAO_MINIMA, (m.tp, m.fp, m.fn)


def test_precisao_g5_sem_a_anotacao_suspeita(registros: list[dict[str, Any]]) -> None:
    restantes = [r for r in registros if r["arquivo"] != REGISTRO_SUSPEITO]
    m = medir_g5(restantes).regras["julgados"]
    assert m.tp >= 25
    assert m.precisao >= PRECISAO_MINIMA, (m.tp, m.fp, m.fn)
    assert m.fp == 0
