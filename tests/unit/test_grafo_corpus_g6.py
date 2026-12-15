"""Regra de órgãos (G6) medida sobre o corpus anotado da G1.

Mede só a regra ``orgaos`` com ``tests/support/grafo_medidor.py`` (precisão ≥ 0,98).

Escopo da medição (como ``tags`` no G3): só os registros com ``esperado.orgaos`` anotado
(``orgao-001`` a ``017``, incluindo a negativa ``TRF`` sem região). Os demais registros citam
STF/STJ em julgados (``julgado_por``, regra G5) ou em links e tags sem anotar ``orgaos``;
contá-los como falso positivo mediria a anotação, não a regra.
"""

from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_medidor import Medida, carregar_corpus, extrair_arestas_do_corpus, medir

from prometeu.graph.modelo import LimitesIndice
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras.orgaos import RegraOrgaos

CORPUS = Path(__file__).parent.parent / "fixtures" / "grafo" / "corpus.jsonl"
PRECISAO_MINIMA = 0.98


def _ancora_local(trecho: str) -> str:
    return trecho.split("#", 1)[1].removeprefix("^")


def _extraidas(registro: dict[str, Any]) -> list[dict[str, Any]]:
    dados = registro["markdown_completo"].encode("utf-8")
    nota = LeitorMarkdown().ler(registro["arquivo"], dados, LimitesIndice())
    regra = RegraOrgaos()
    return [
        {
            "arquivo": registro["arquivo"],
            "regra": regra.nome,
            "tipo": aresta.tipo.value,
            "trecho": _ancora_local(aresta.evidencia.trecho),
            "inicio": aresta.evidencia.inicio,
            "fim": aresta.evidencia.fim,
            "alvo": aresta.destino,
        }
        for aresta in regra.extrair(nota).arestas
    ]


def escopo_g6(registros: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in registros if r["esperado"].get("orgaos")]


def medir_g6(registros: list[dict[str, Any]]) -> Medida:
    escopo = escopo_g6(registros)
    esperadas = [a for a in extrair_arestas_do_corpus(escopo) if a["regra"] == "orgaos"]
    extraidas = [a for registro in escopo for a in _extraidas(registro)]
    return medir(esperadas, extraidas)


@pytest.fixture(scope="module")
def escopo() -> list[dict[str, Any]]:
    return escopo_g6(carregar_corpus(CORPUS))


@pytest.fixture(scope="module")
def medida() -> Medida:
    return medir_g6(carregar_corpus(CORPUS))


def test_escopo_tem_os_17_registros_anotados(escopo: list[dict[str, Any]]) -> None:
    assert len(escopo) == 17


def test_precisao_orgaos_no_corpus(medida: Medida) -> None:
    m = medida.regras["orgaos"]
    assert m.tp > 0, "o corpus não exercita a regra"
    assert m.precisao >= PRECISAO_MINIMA, (
        f"orgaos: precisão {m.precisao:.3f} < {PRECISAO_MINIMA} (tp={m.tp} fp={m.fp} fn={m.fn})"
    )


def test_sigla_ambigua_do_corpus_nao_gera_aresta(escopo: list[dict[str, Any]]) -> None:
    (ambigua,) = [r for r in escopo if r["arquivo"].endswith("orgao-005.md")]

    assert _extraidas(ambigua) == []
