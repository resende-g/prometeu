"""Forma uniforme e teto de 32 KiB das respostas MCP (gate H, H6; P9).

``Pagina`` fixa o contrato das listas: ``itens``, ``limite_aplicado`` e ``proxima_pagina``
(sempre presente, ``null`` no fim). ``limitar_resposta`` garante o teto de
``TETO_RESPOSTA_MCP_BYTES`` serializados: se a página não cabe, refaz a consulta com um limite
menor, de modo que o cursor ``proxima_pagina`` seja sempre o da própria consulta (paginação por
chave) e nenhum item seja perdido. Nada aqui lê nem loga texto de documento.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from prometeu.document.contracts import InputError
from prometeu.graph.limites import TETO_RESPOSTA_MCP_BYTES

__all__ = ["Pagina", "compactar", "limitar_resposta"]


def compactar(corpo: object) -> str:
    """JSON compacto do contrato MCP: sem espaços e sem escape de não-ASCII."""
    return json.dumps(corpo, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class Pagina:
    itens: tuple[Any, ...]
    proxima_pagina: str | None
    limite_aplicado: int

    def como_dict(self) -> dict[str, Any]:
        return {
            "itens": list(self.itens),
            "limite_aplicado": self.limite_aplicado,
            "proxima_pagina": self.proxima_pagina,
        }


def limitar_resposta(
    gerar: Callable[[int], dict[str, Any]],
    *,
    limite: int,
    teto: int = TETO_RESPOSTA_MCP_BYTES,
) -> str:
    """Serializa ``gerar(limite)``; acima do ``teto`` reduz o limite pelo excesso e repete.

    Se nem uma página de 1 item cabe, recusa com ``MCP_RESPONSE_TOO_LARGE`` em vez de
    devolver mais que o teto.
    """
    atual = max(1, limite)
    while True:
        texto = compactar(gerar(atual))
        tamanho = len(texto.encode("utf-8"))
        if tamanho <= teto:
            return texto
        if atual == 1:
            raise InputError(
                "MCP_RESPONSE_TOO_LARGE",
                "A resposta excede o teto de 32 KiB mesmo com um único item.",
            )
        # proporcional ao excesso (aproveita o teto) e sempre estritamente menor
        atual = max(1, min(atual - 1, atual * teto // tamanho))
