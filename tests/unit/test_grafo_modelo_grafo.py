"""Tipos do grafo (arquitetura 3.3): nós, arestas, evidências e sinapses, imutáveis e validados."""

import dataclasses

import pytest

from prometeu.graph import limites
from prometeu.graph.modelo import (
    Aresta,
    Evidencia,
    LimitesIndice,
    No,
    Sinapse,
    TipoAresta,
    TipoNo,
)


def _evidencia(**mudancas: object) -> Evidencia:
    base: dict[str, object] = {
        "arquivo": "prometeu/documentos/a.md",
        "trecho": "doc-11111111#^p-0001",
        "inicio": 3,
        "fim": 9,
        "regra": "normas",
        "regra_versao": 1,
        "prometeu_versao": "0.2.1",
    }
    base.update(mudancas)
    return Evidencia(**base)  # type: ignore[arg-type]


def test_tipos_de_no_sao_os_dez_da_ontologia() -> None:
    assert {t.value for t in TipoNo} == {
        "documento",
        "secao",
        "trecho",
        "norma",
        "julgado",
        "orgao",
        "obra",
        "pessoa",
        "tag",
        "url",
    }


def test_tipos_de_aresta_sao_os_dez_da_ontologia() -> None:
    assert {t.value for t in TipoAresta} == {
        "contem",
        "cita",
        "parte_de",
        "linka",
        "menciona",
        "autor_de",
        "marcado_com",
        "julgado_por",
        "emitida_por",
        "exemplar_de",
    }


def test_tipos_aceitam_o_valor_como_texto() -> None:
    assert TipoNo("norma") is TipoNo.NORMA
    assert TipoAresta("julgado_por") is TipoAresta.JULGADO_POR


def test_no_congela_os_atributos_e_e_imutavel() -> None:
    no = No(
        id="norma-lei-13709-2018",
        tipo=TipoNo.NORMA,
        titulo="Lei 13.709/2018",
        arquivo=None,
        ancora=None,
        atributos={"especie": "lei", "numero": 13709, "siglas": ["lgpd"]},  # type: ignore[dict-item]
    )

    assert no.atributos["siglas"] == ("lgpd",)
    with pytest.raises(TypeError):
        no.atributos["novo"] = "x"  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        no.titulo = "outro"  # type: ignore[misc]


def test_evidencia_exige_intervalo_valido() -> None:
    assert _evidencia().fim == 9
    with pytest.raises(ValueError, match="Intervalo"):
        _evidencia(inicio=5, fim=5)
    with pytest.raises(ValueError, match="Intervalo"):
        _evidencia(inicio=-1, fim=2)


def test_aresta_e_uma_ocorrencia_com_evidencia() -> None:
    aresta = Aresta(
        origem="doc-11111111#^p-0001",
        destino="norma-lei-13709-2018",
        tipo=TipoAresta.CITA,
        evidencia=_evidencia(),
    )

    assert aresta.evidencia.regra == "normas"
    assert aresta.tipo is TipoAresta.CITA


def test_sinapse_exige_peso_e_documentos_positivos() -> None:
    sinapse = Sinapse("doc-11111111", "norma-lei-13709-2018", TipoAresta.CITA, 2, 1)
    assert (sinapse.ocorrencias, sinapse.documentos) == (2, 1)
    with pytest.raises(ValueError, match="positiv"):
        Sinapse("a", "b", TipoAresta.CITA, 0, 1)
    with pytest.raises(ValueError, match="positiv"):
        Sinapse("a", "b", TipoAresta.CITA, 1, 0)


def test_limites_do_indice_vem_de_graph_limites() -> None:
    padrao = LimitesIndice()

    assert padrao.max_nota_bytes == limites.MAX_NOTA_BYTES
    assert padrao.max_trechos == limites.MAX_TRECHOS
    assert padrao.max_links == limites.MAX_LINKS
    assert padrao.max_ocorrencias == limites.MAX_OCORRENCIAS
    assert padrao.max_titulo == limites.MAX_TITULO
    assert padrao.max_trecho_fts == limites.MAX_TRECHO_FTS
    assert padrao.max_citado_em == limites.MAX_CITADO_EM
    assert padrao.orcamento_regras_s == limites.ORCAMENTO_REGRAS_S


def test_tetos_de_consulta_seguem_a_arquitetura() -> None:
    assert limites.PRAZO_CONSULTA_MCP_S == 2.0
    assert limites.PRAZO_CONSULTA_WEB_S == 5.0
    assert limites.TETO_BFS_NOS == 50_000
    assert limites.TETO_RESPOSTA_MCP_BYTES == 32 * 1024
    assert limites.TETO_RESPOSTA_WEB_BYTES == 8 * 1024 * 1024
    assert limites.MAX_NOS_VIZINHANCA == 100
    assert limites.MAX_SALTOS_VIZINHANCA == 3
    assert limites.MAX_SALTOS_CAMINHO == 6
    assert limites.MAX_NOS_GRAFO == 10_000
    assert limites.LIMITE_NOS_GRAFO_PADRAO == 2_000
    assert limites.MAX_LIMITE_BUSCA == 50
    assert limites.MAX_LIMITE_LISTA == 100
    assert limites.MAX_CONSULTA_CARACTERES == 200
    assert limites.MAX_TERMOS_CONSULTA == 16
    assert limites.MAX_CURSOR_BYTES == 512
    assert limites.MAX_CANDIDATOS_RELACIONADOS == 1_000
    assert limites.TETO_INTENSIDADE_OCORRENCIAS == 64
