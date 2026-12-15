"""``citacoes_da_entidade``: dedupe, ordem e teto no SQL (nada além do teto vira objeto Python)."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from prometeu.graph.store import IndiceEscrita, abrir_escrita

ENTIDADE = "norma-lei-1"


@pytest.fixture
def indice(tmp_path: Path) -> Iterator[IndiceEscrita]:
    escrita = abrir_escrita(tmp_path / "indice.sqlite")
    try:
        yield escrita
    finally:
        escrita.fechar()


def _arquivo(indice: IndiceEscrita, caminho: str) -> int:
    cursor = indice.conexao.execute(
        "INSERT INTO arquivos (caminho, mtime_ns, tamanho, sha256, origem) "
        "VALUES (?, 0, 0, ?, 'usuario')",
        (caminho, "0" * 64),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def _aresta(
    indice: IndiceEscrita,
    arquivo_id: int,
    trecho: str,
    *,
    entidade: str = ENTIDADE,
    como_origem: bool = False,
    inicio: int = 0,
) -> None:
    origem, destino = (entidade, "doc-zzzzzzzz") if como_origem else ("doc-zzzzzzzz", entidade)
    indice.conexao.execute(
        "INSERT INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, inicio, fim, "
        "regra, regra_versao, prometeu_versao) VALUES (?, ?, 'cita', ?, ?, ?, ?, 'r', 1, '0')",
        (origem, destino, arquivo_id, trecho, inicio, inicio + 1),
    )


def test_sem_teto_dedupe_e_ordena_como_antes(indice: IndiceEscrita) -> None:
    b = _arquivo(indice, "prometeu/documentos/b.md")
    a = _arquivo(indice, "prometeu/documentos/a.md")
    _aresta(indice, b, "doc-bbbbbbbb#^p-0002")
    _aresta(indice, a, "doc-aaaaaaaa#^p-0001")
    _aresta(indice, a, "doc-aaaaaaaa#^p-0001", inicio=5)  # mesma ocorrência, outro trecho de texto
    _aresta(indice, a, "doc-aaaaaaaa#^p-0001", como_origem=True, inicio=9)  # como origem
    _aresta(indice, a, "doc-aaaaaaaa#@autores")
    _aresta(indice, a, "doc-aaaaaaaa#b-0003")
    _aresta(indice, a, "doc-aaaaaaaa#^p-0001", entidade="norma-outra")  # de outra entidade

    assert indice.citacoes_da_entidade(ENTIDADE) == (
        ("prometeu/documentos/a.md", "doc-aaaaaaaa#@autores"),
        ("prometeu/documentos/a.md", "doc-aaaaaaaa#b-0003"),
        ("prometeu/documentos/a.md", "doc-aaaaaaaa#^p-0001"),
        ("prometeu/documentos/b.md", "doc-bbbbbbbb#^p-0002"),
    )
    assert indice.total_de_citacoes_da_entidade(ENTIDADE) == 4


def test_ancora_numerada_ordena_como_numero(indice: IndiceEscrita) -> None:
    arquivo = _arquivo(indice, "prometeu/documentos/a.md")
    for trecho in ("doc-aaaaaaaa#^p-10000", "doc-aaaaaaaa#^p-9999", "doc-aaaaaaaa#^p-0009"):
        _aresta(indice, arquivo, trecho)

    assert [t for _, t in indice.citacoes_da_entidade(ENTIDADE)] == [
        "doc-aaaaaaaa#^p-0009",
        "doc-aaaaaaaa#^p-9999",
        "doc-aaaaaaaa#^p-10000",
    ]


def test_teto_limita_no_sql_e_o_total_conta_o_resto(indice: IndiceEscrita) -> None:
    arquivo = _arquivo(indice, "prometeu/documentos/a.md")
    for numero in range(1, 201):
        _aresta(indice, arquivo, f"doc-aaaaaaaa#^p-{numero:04d}")
        _aresta(indice, arquivo, f"doc-aaaaaaaa#^p-{numero:04d}", inicio=7)  # repetida

    primeiras = indice.citacoes_da_entidade(ENTIDADE, limite=3)

    assert [t for _, t in primeiras] == [f"doc-aaaaaaaa#^p-{n:04d}" for n in (1, 2, 3)]
    assert indice.total_de_citacoes_da_entidade(ENTIDADE) == 200
    assert len(indice.citacoes_da_entidade(ENTIDADE)) == 200


def test_teto_zero_nao_traz_nada_e_total_continua(indice: IndiceEscrita) -> None:
    arquivo = _arquivo(indice, "prometeu/documentos/a.md")
    _aresta(indice, arquivo, "doc-aaaaaaaa#^p-0001")

    assert indice.citacoes_da_entidade(ENTIDADE, limite=0) == ()
    assert indice.total_de_citacoes_da_entidade(ENTIDADE) == 1


def test_entidade_sem_citacao_tem_total_zero(indice: IndiceEscrita) -> None:
    assert indice.citacoes_da_entidade(ENTIDADE, limite=5) == ()
    assert indice.total_de_citacoes_da_entidade(ENTIDADE) == 0
