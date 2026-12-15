"""Regra de pessoas (G8) medida sobre o corpus anotado da G1.

Mede só a regra ``pessoas`` com ``tests/support/grafo_medidor.py``: precisão ≥ 0,98.

Escopo e achados onde o corpus e a regra se encontram:

* O corpus inteiro entra: registros sem ``pessoas`` anotadas são controle negativo (qualquer
  aresta extraída neles é falso positivo), e as pendentes Q2 (``pessoa-008`` e ``009``,
  homônimos sem obra/ISBN em comum) não são esperadas, então ligar ali também é falso positivo.
* **Cobertura 0**: as 7 anotações positivas (``pessoa-001`` a ``007``) não são alcançáveis por
  uma regra pura e conservadora. O nome da pessoa só está no ``titulo`` da nota (``Maria Helena
  Diniz``); o ``autores`` dessas notas é ``[[congresso-nacional]]``, ``[[presidencia-republica]]``
  (links, não nomes) e o trecho anotado é a referência da *obra* (``Título (ISBN ...)``), sem o
  nome do autor. Além disso, o ``alvo`` anotado (``pessoa-maria-helena-diniz``) não tem o hex de
  desambiguação do id da arquitetura 4.2, e a maior parte dos ISBNs dessas notas não passa no
  dígito verificador. Ligar pelo ``titulo`` da nota seria adivinhar. A regra não liga, e a
  precisão fica em 1,0 nessas notas (sem tp e sem fp).
* **Anotação ausente em ``obra-002``**: a seção Bibliografia dessa nota tem a referência ABNT
  ``THEODORO JÚNIOR, Humberto. ... ISBN 978-85-472-0123-4`` (ISBN válido). É autoria real e a
  regra a liga (``Humberto Theodoro Júnior`` → ``obra-isbn-9788547201234``), mas o corpus só
  anota ``pessoas`` em ``pessoa-001`` a ``009``; essa aresta conta como falso positivo (1 em 1,
  precisão 0). Não edito o corpus: o teste de precisão é ``xfail(strict)`` até a anotação existir.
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


@pytest.fixture(scope="module")
def medida(registros: list[dict[str, Any]]) -> Medida:
    esperadas = [a for a in extrair_arestas_do_corpus(registros) if a["regra"] == "pessoas"]
    extraidas = [a for registro in registros for a in _extraidas(registro)]
    return medir(esperadas, extraidas)


@pytest.mark.xfail(
    strict=True,
    reason="corpus: obra-002 tem referência com ISBN válido sem anotação de pessoa (tp=0 fp=1)",
)
def test_precisao_pessoas_no_corpus(medida: Medida) -> None:
    m = medida.regras["pessoas"]
    assert m.precisao >= PRECISAO_MINIMA, (
        f"pessoas: precisão {m.precisao:.3f} < {PRECISAO_MINIMA} (tp={m.tp} fp={m.fp} fn={m.fn})"
    )


def test_homonimos_pendentes_q2_nao_ligam(registros: list[dict[str, Any]]) -> None:
    homonimos = [r for r in registros if r["arquivo"].endswith(("pessoa-008.md", "pessoa-009.md"))]

    assert len(homonimos) == 2
    assert all(_extraidas(r) == [] for r in homonimos)


def test_unica_aresta_extraida_no_corpus_e_autoria_real_nao_anotada(
    registros: list[dict[str, Any]],
) -> None:
    extraidas = [a for r in registros for a in _extraidas(r)]

    assert [(a["arquivo"], a["tipo"], a["alvo"]) for a in extraidas] == [
        ("prometeu/obras/obra-002.md", "autor_de", "obra-isbn-9788547201234")
    ]


def test_autores_do_corpus_sao_links_e_nao_viram_pessoa(registros: list[dict[str, Any]]) -> None:
    # o frontmatter do corpus inteiro tem só [[congresso-nacional]] e [[presidencia-republica]]
    do_frontmatter = [a for r in registros for a in _extraidas(r) if a["trecho"] == "@autores"]

    assert do_frontmatter == []
