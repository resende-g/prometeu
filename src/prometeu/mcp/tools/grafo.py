"""Ferramentas de grafo ``vizinhanca`` e ``caminho`` (gate H, H4).

Devolvem estruturas prontas para o JSON compacto do contrato MCP. Os tetos (3 saltos e 100 nós
na vizinhança, 6 saltos no caminho) são aplicados por ``ConsultasGrafo`` com os valores de
``graph.limites``; aqui só se traduz o resultado, sem logar nem executar texto de documento.
"""

from collections.abc import Iterable
from typing import Any

from prometeu.document.contracts import InputError
from prometeu.graph.consultas import ConsultasGrafo, EvidenciaPasso
from prometeu.graph.limites import (
    LIMITE_VIZINHANCA_PADRAO,
    SALTOS_CAMINHO_PADRAO,
    SALTOS_VIZINHANCA_PADRAO,
)
from prometeu.graph.modelo import TipoAresta

__all__ = ["caminho", "vizinhanca"]


def _tipos_aresta(valores: Iterable[str] | None) -> frozenset[TipoAresta]:
    """Converte nomes em ``TipoAresta``; nome desconhecido é ``QUERY_INVALID``."""
    try:
        return frozenset(TipoAresta(valor) for valor in valores or ())
    except ValueError:
        raise InputError(
            "QUERY_INVALID", "Tipo de aresta desconhecido; use um dos tipos da ontologia."
        ) from None


def _evidencia(evidencia: EvidenciaPasso | None) -> dict[str, Any] | None:
    if evidencia is None:
        return None
    return {
        "nota": evidencia.nota,
        "ancora": evidencia.ancora,
        "inicio": evidencia.inicio,
        "fim": evidencia.fim,
        "regra": evidencia.regra,
        "regra_versao": evidencia.regra_versao,
    }


def vizinhanca(
    consultas: ConsultasGrafo,
    *,
    id: str,
    saltos: int = SALTOS_VIZINHANCA_PADRAO,
    tipos_aresta: Iterable[str] | None = None,
    limite: int = LIMITE_VIZINHANCA_PADRAO,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Vizinhos até 3 saltos e 100 nós por página; continua por ``cursor``."""
    sub = consultas.vizinhanca(
        id,
        saltos=saltos,
        tipos_aresta=_tipos_aresta(tipos_aresta),
        limite=limite,
        cursor=cursor,
    )
    return {
        "centro": sub.centro,
        "nos": [
            {
                "id": no.id,
                "tipo": no.tipo.value,
                "titulo": no.titulo,
                "distancia": no.distancia,
                "grau": no.grau,
                "peso": no.peso,
            }
            for no in sub.nos
        ],
        "arestas": [
            {
                "origem": aresta.origem,
                "destino": aresta.destino,
                "tipo": aresta.tipo.value,
                "ocorrencias": aresta.ocorrencias,
            }
            for aresta in sub.arestas
        ],
        "truncado": sub.truncado,
        "limite_aplicado": sub.limite_aplicado,
        "proxima_pagina": sub.proxima_pagina,
    }


def caminho(
    consultas: ConsultasGrafo,
    *,
    origem: str,
    destino: str,
    saltos_max: int = SALTOS_CAMINHO_PADRAO,
) -> dict[str, Any]:
    """Caminho mínimo de até 6 saltos; ``passos`` é ``null`` quando não há caminho."""
    achado = consultas.caminho(origem, destino, saltos_max=saltos_max)
    passos = (
        None
        if achado is None
        else [
            {
                "origem": passo.origem,
                "destino": passo.destino,
                "tipo": passo.tipo.value,
                "invertido": passo.invertido,
                "evidencia": _evidencia(passo.evidencia),
            }
            for passo in achado.passos
        ]
    )
    return {"origem": origem, "destino": destino, "passos": passos, "proxima_pagina": None}
