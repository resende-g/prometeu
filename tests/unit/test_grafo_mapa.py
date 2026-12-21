"""Mapa do vault (gate J): pastas, documentos centrais com caminho, entidades e tags.

Índices pequenos e exatos montados em ``Semente``; confere números, ordem e tetos.
"""

import json
from pathlib import Path

import pytest
from tests.support.grafo_semente import Semente

from prometeu.document.contracts import InputError
from prometeu.graph.consultas import ConsultasSQLite, FiltroGrafo
from prometeu.graph.limites import MAX_MAPA_DOCUMENTOS
from prometeu.mcp.ferramentas import chamar_ferramenta

D1, D2, D3 = "doc-00000001", "doc-00000002", "doc-00000003"


def _semente(tmp_path: Path) -> Semente:
    s = Semente(tmp_path / "indice.sqlite")
    s.no(D1, "documento", "Contrato de locação", arquivo="prometeu/documentos/d1.md")
    s.no(D2, "documento", "Parecer sobre aluguel", arquivo="prometeu/documentos/d2.md")
    s.no(D3, "documento", "Diário", arquivo="diario.md")
    s.no("norma-lei-8245", "norma", "Lei 8.245/1991", arquivo="prometeu/normas/lei-8245.md")
    s.no("pessoa-ana", "pessoa", "Ana")
    s.no("tag-locacao", "tag", "locacao")
    s.ligar(D1, "norma-lei-8245", "cita", ocorrencias=3)
    s.ligar(D2, "norma-lei-8245", "cita", ocorrencias=1)
    s.ligar(D2, "pessoa-ana", "menciona", ocorrencias=1)
    s.ligar(D1, "tag-locacao", "marcado_com")
    s.ligar(D2, "tag-locacao", "marcado_com")
    s.fechar()
    return s


def test_mapa_conta_pastas_e_ordena_documentos_por_peso(tmp_path: Path) -> None:
    s = _semente(tmp_path)
    with ConsultasSQLite(s.db) as c:
        m = c.mapa()

    pastas = {p.pasta: p.notas for p in m.pastas}
    # ``ligar`` grava a evidência em ``notas/<id>.md``: são arquivos do índice também.
    assert pastas["prometeu/documentos"] == 2
    assert pastas["prometeu/normas"] == 1
    assert pastas[""] == 1
    assert m.total_pastas == len(m.pastas)
    assert [d.id for d in m.documentos] == [D1, D2, D3]
    assert m.documentos[0].caminho == "prometeu/documentos/d1.md"
    assert (m.documentos[0].grau, m.documentos[0].peso) == (2, 4)
    assert (m.documentos[2].grau, m.documentos[2].peso) == (0, 0)
    assert m.nos_por_tipo["documento"] == 3


def test_mapa_traz_entidades_e_tags_de_topo(tmp_path: Path) -> None:
    s = _semente(tmp_path)
    with ConsultasSQLite(s.db) as c:
        m = c.mapa(entidades=1)
        sem = c.mapa(entidades=0)

    assert set(m.entidades) == {"norma", "pessoa"}
    assert [e.id for e in m.entidades["norma"]] == ["norma-lei-8245"]
    assert [(t.tag, t.documentos) for t in m.tags] == [("locacao", 2)]
    assert sem.entidades == {}


def test_mapa_valida_limites(tmp_path: Path) -> None:
    s = _semente(tmp_path)
    with ConsultasSQLite(s.db) as c:
        assert len(c.mapa(documentos=1).documentos) == 1
        assert len(c.mapa(documentos=10_000).documentos) <= MAX_MAPA_DOCUMENTOS
        for ruim in ({"documentos": 0}, {"documentos": True}, {"entidades": 11}):
            with pytest.raises(InputError) as caught:
                c.mapa(**ruim)  # type: ignore[arg-type]
            assert caught.value.code == "QUERY_INVALID"


def test_subgrafo_informa_a_pasta_de_cada_no(tmp_path: Path) -> None:
    s = _semente(tmp_path)
    with ConsultasSQLite(s.db) as c:
        sub = c.subgrafo(FiltroGrafo())

    pastas = {n.id: n.pasta for n in sub.nos}
    assert pastas[D1] == "prometeu/documentos"
    assert pastas[D3] == ""
    assert pastas["pessoa-ana"] is None


def test_ferramenta_mcp_mapa_tem_roteiro_e_caminhos(tmp_path: Path) -> None:
    s = _semente(tmp_path)
    with ConsultasSQLite(s.db) as c:
        resultado = chamar_ferramenta(c, "mapa", {"limite": 2})
        ruim = chamar_ferramenta(c, "mapa", {"limite": 0})

    assert resultado.isError is False
    corpo = json.loads(resultado.conteudo)
    assert [d["caminho"] for d in corpo["documentos_centrais"]] == [
        "prometeu/documentos/d1.md",
        "prometeu/documentos/d2.md",
    ]
    assert corpo["roteiro"] and all("`" in passo for passo in corpo["roteiro"])
    assert corpo["entidades_centrais"]["norma"][0]["titulo"] == "Lei 8.245/1991"
    assert ruim.isError is True
    assert json.loads(ruim.conteudo)["codigo"] == "QUERY_INVALID"
