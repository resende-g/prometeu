"""Ferramentas de lista ``listar_entidades`` e ``listar_tags`` (gate H, H5).

Devolvem estruturas prontas para o JSON compacto do contrato MCP. O limite (50 por padrão,
teto 100), a ordem e o cursor são validados por ``ConsultasGrafo``; aqui só se traduz o
resultado, sem logar nem executar texto de documento.
"""

from typing import Any

from prometeu.document.contracts import InputError
from prometeu.graph.consultas import ConsultasGrafo
from prometeu.graph.limites import LIMITE_LISTA_PADRAO
from prometeu.graph.modelo import TipoNo

__all__ = ["listar_entidades", "listar_tags"]


def listar_entidades(
    consultas: ConsultasGrafo,
    *,
    tipo: str,
    prefixo: str | None = None,
    ordem: str = "peso",
    limite: int = LIMITE_LISTA_PADRAO,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Entidades de um tipo, por ``peso`` ou ``nome``; 50 por página, teto 100."""
    try:
        tipo_no = TipoNo(tipo)
    except ValueError:
        raise InputError("QUERY_INVALID", "O tipo de entidade é inválido.") from None
    pagina = consultas.listar_entidades(
        tipo_no, prefixo=prefixo, ordem=ordem, limite=limite, cursor=cursor
    )
    return {
        "itens": [
            {
                "id": item.id,
                "titulo": item.titulo,
                "documentos": item.documentos,
                "ocorrencias": item.ocorrencias,
            }
            for item in pagina.itens
        ],
        "limite_aplicado": pagina.limite_aplicado,
        "proxima_pagina": pagina.proxima_pagina,
    }


def listar_tags(
    consultas: ConsultasGrafo, *, limite: int = LIMITE_LISTA_PADRAO, cursor: str | None = None
) -> dict[str, Any]:
    """Tags do índice com o número de documentos; 50 por página, teto 100."""
    pagina = consultas.listar_tags(limite=limite, cursor=cursor)
    return {
        "itens": [
            {"id": item.id, "tag": item.tag, "documentos": item.documentos} for item in pagina.itens
        ],
        "limite_aplicado": pagina.limite_aplicado,
        "proxima_pagina": pagina.proxima_pagina,
    }
