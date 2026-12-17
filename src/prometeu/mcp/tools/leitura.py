"""Ferramentas de leitura ``buscar`` e ``ler_nota`` (gate H, H3).

Devolvem estruturas prontas para o JSON compacto do contrato MCP. O conteúdo de documento só
aparece em ``titulo``, ``trecho`` e ``texto`` e já chega sem caracteres ``Cc``/``Cf`` de
``ConsultasGrafo``; aqui nada é executado, interpretado nem registrado em log.
"""

from collections.abc import Iterable
from typing import Any

from prometeu.document.contracts import InputError
from prometeu.graph.consultas import ConsultasGrafo
from prometeu.graph.limites import LIMITE_BUSCA_PADRAO
from prometeu.graph.modelo import TipoNo

__all__ = ["buscar", "ler_nota"]


def _tipos(valores: Iterable[str] | None) -> frozenset[TipoNo]:
    """Converte nomes de tipo em ``TipoNo``; nome desconhecido é ``QUERY_INVALID``."""
    try:
        return frozenset(TipoNo(valor) for valor in valores or ())
    except ValueError:
        raise InputError(
            "QUERY_INVALID", "Tipo de nó desconhecido; use um dos tipos da ontologia."
        ) from None


def buscar(
    consultas: ConsultasGrafo,
    *,
    consulta: str,
    tipos: Iterable[str] | None = None,
    tag: str | None = None,
    limite: int = LIMITE_BUSCA_PADRAO,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Busca textual paginada (20 por página, teto 50); ``trecho`` tem até 200 caracteres."""
    pagina = consultas.buscar(consulta, tipos=_tipos(tipos), tag=tag, limite=limite, cursor=cursor)
    return {
        "itens": [
            {
                "id": item.id,
                "tipo": item.tipo.value,
                "titulo": item.titulo,
                "nota": item.nota,
                "ancora": item.ancora,
                "trecho": item.trecho,
                "pontuacao": item.pontuacao,
            }
            for item in pagina.itens
        ],
        "limite_aplicado": pagina.limite_aplicado,
        "proxima_pagina": pagina.proxima_pagina,
    }


def ler_nota(consultas: ConsultasGrafo, *, id: str, cursor: str | None = None) -> dict[str, Any]:
    """Lê uma nota em páginas de até 4.000 caracteres, continuando por ``cursor``."""
    pagina = consultas.ler_nota(id, cursor=cursor)
    return {
        "id": pagina.id,
        "titulo": pagina.titulo,
        "caminho": pagina.caminho,
        "tipo": pagina.tipo.value,
        "tags": list(pagina.tags),
        "atributos": dict(pagina.atributos),
        "texto": pagina.texto,
        "proxima_pagina": pagina.proxima_pagina,
    }
