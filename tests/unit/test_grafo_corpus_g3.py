"""Regras G3 (links, tags, URLs, estrutura) medidas sobre o corpus anotado da G1.

Mede com ``tests/support/grafo_medidor.py`` e compara com ``tests/fixtures/grafo/baseline.json``
(``tdd.md`` 5.2 a 5.4): precisão ≥ 0,98 por regra e "precisão não cai".

Como o corpus é lido aqui (escopo da medição, decisões onde o corpus e o G3 se encontram):

* **links, urls**: o corpus inteiro. Registros sem link ou URL anotados são controle negativo:
  qualquer aresta extraída neles é falso positivo.
* **tags**: só os registros com ``tags`` anotadas (``tags-001`` a ``003``). Os demais têm tags no
  frontmatter que o corpus não anota; contar como falso positivo mediria a anotação, não a regra.
* **estrutura**: o corpus não anota ``contem``; a regra não entra na medição nem no baseline
  (é coberta por ``test_grafo_rules_estrutura.py``).
* **``linka`` é da regra ``links``** (arquitetura 4.1), mesmo quando o corpus o lista em
  ``urls`` (link Markdown para URL): a regra de URLs só emite ``menciona``.
* **alvo cru**: a regra de links entrega o destino como escrito; o corpus guarda o resolvido
  (G10) em ``resolvido`` e o cru em ``alvo``.
* **link para alvo inexistente** (negativa ``linka`` do corpus): "não liga" é resolução, do G10.
  A regra G3 emite o link cru, então essas posições saem das extraídas.
* ``trecho`` das extraídas é a âncora local (``p-0001``, ``b-0002``, ``@tags``).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_medidor import (
    Baseline,
    Medida,
    carregar_baseline,
    carregar_corpus,
    extrair_arestas_do_corpus,
    medir,
    precisao_nao_cai,
)

import prometeu
from prometeu.graph.modelo import LimitesIndice
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras import RegraLinks, RegraTags, RegraUrls
from prometeu.graph.regras._base import RegraGrafo

FIXTURES = Path(__file__).parent.parent / "fixtures" / "grafo"
CORPUS = FIXTURES / "corpus.jsonl"
BASELINE = FIXTURES / "baseline.json"
PRECISAO_MINIMA = 0.98
REGRAS_G3 = ("links", "tags", "urls")


def _regra_de(aresta: dict[str, Any]) -> str:
    return "links" if aresta["tipo"] == "linka" else str(aresta["regra"])


def _ancora_local(trecho: str) -> str:
    """``<doc>#^p-0001`` → ``p-0001``; ``<doc>#b-0002`` → ``b-0002``; ``<doc>#@tags`` → ``@tags``"""
    return trecho.split("#", 1)[1].removeprefix("^")


def _extraidas(regra: RegraGrafo, registro: dict[str, Any]) -> list[dict[str, Any]]:
    dados = registro["markdown_completo"].encode("utf-8")
    nota = LeitorMarkdown().ler(registro["arquivo"], dados, LimitesIndice())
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


def _negativas_de_resolucao(registros: list[dict[str, Any]]) -> set[tuple[str, str, int, int]]:
    """Posições de ``linka`` anotadas como "não liga": resolução é do G10, não da regra G3."""
    return {
        (reg["arquivo"], a["trecho"], a["inicio"], a["fim"])
        for reg in registros
        for lista in reg["esperado"].values()
        for a in lista
        if a["tipo"] == "linka" and not a["alvo"] and not a.get("pendente")
    }


def medir_g3(registros: list[dict[str, Any]]) -> Medida:
    """Mede links, tags e URLs do G3 sobre o corpus (a estrutura não é anotada)."""
    regras: tuple[RegraGrafo, ...] = (RegraLinks(), RegraTags(), RegraUrls())
    negativas = _negativas_de_resolucao(registros)
    esperadas: list[dict[str, Any]] = []
    extraidas: list[dict[str, Any]] = []
    for regra in regras:
        escopo = registros
        if regra.nome == "tags":
            escopo = [r for r in registros if r["esperado"].get("tags")]
        esperadas += [
            {**a, "regra": regra.nome}
            for a in extrair_arestas_do_corpus(escopo)
            if _regra_de(a) == regra.nome
        ]
        for registro in escopo:
            for a in _extraidas(regra, registro):
                if (a["arquivo"], a["trecho"], a["inicio"], a["fim"]) not in negativas:
                    extraidas.append(a)
    return medir(esperadas, extraidas)


@pytest.fixture(scope="module")
def registros() -> list[dict[str, Any]]:
    return carregar_corpus(CORPUS)


@pytest.fixture(scope="module")
def medida(registros: list[dict[str, Any]]) -> Medida:
    return medir_g3(registros)


@pytest.mark.parametrize("regra", REGRAS_G3)
def test_precisao_g3_no_corpus(medida: Medida, regra: str) -> None:
    m = medida.regras[regra]
    assert m.tp > 0, f"{regra}: o corpus não exercita a regra"
    assert m.precisao >= PRECISAO_MINIMA, (
        f"{regra}: precisão {m.precisao:.3f} < {PRECISAO_MINIMA} (tp={m.tp} fp={m.fp} fn={m.fn})"
    )


def test_baseline_g3_cobre_as_regras_medidas() -> None:
    baseline = carregar_baseline(BASELINE)
    assert baseline.versao_prometeu == prometeu.__version__
    assert set(baseline.regras) == set(REGRAS_G3)
    texto = BASELINE.read_text(encoding="utf-8")
    assert "\r" not in texto
    assert texto == Baseline.from_json(texto).to_json()  # JSON canônico


def test_precisao_nao_cai_g3(medida: Medida) -> None:
    baseline = carregar_baseline(BASELINE)
    assert precisao_nao_cai(baseline, medida) == []
    for regra, anterior in baseline.regras.items():
        assert medida.regras[regra].cobertura >= float(anterior["cobertura"]) - 1e-6, (
            f"{regra}: a cobertura caiu"
        )


def gerar_baseline(registros: list[dict[str, Any]]) -> Baseline:
    """Baseline da medição atual; só entra em commit explícito, com a medição no corpo."""
    medida = medir_g3(registros)
    return Baseline(
        versao_prometeu=prometeu.__version__,
        regras={
            nome: {
                "precisao": medida.regras[nome].precisao,
                "cobertura": medida.regras[nome].cobertura,
                "tp": medida.regras[nome].tp,
                "fp": medida.regras[nome].fp,
                "fn": medida.regras[nome].fn,
            }
            for nome in REGRAS_G3
        },
    )


def test_baseline_g3_confere_com_a_medicao(registros: list[dict[str, Any]]) -> None:
    """O baseline só muda por commit explícito: a medição atual tem de bater com o arquivo."""
    atual = json.loads(gerar_baseline(registros).to_json())
    assert atual == json.loads(BASELINE.read_text(encoding="utf-8"))
