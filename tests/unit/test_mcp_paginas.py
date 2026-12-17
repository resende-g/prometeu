"""Teto de 32 KiB e forma uniforme das respostas MCP (gate H, H6; P9)."""

import json
from typing import Any

import pytest

from prometeu.document.contracts import InputError
from prometeu.graph.limites import TETO_RESPOSTA_MCP_BYTES
from prometeu.mcp.paginas import Pagina, limitar_resposta


def _bytes(texto: str) -> int:
    return len(texto.encode("utf-8"))


def _gerador(tamanho_item: int, total: int) -> Any:
    """Consulta falsa: ``limite`` itens por página, cursor = posição da próxima."""

    def gerar(limite: int) -> dict[str, Any]:
        itens = ["á" * tamanho_item for _ in range(min(limite, total))]
        proxima = "c" if limite < total else None
        return Pagina(tuple(itens), proxima, limite).como_dict()

    return gerar


def test_teto_resposta_32kib() -> None:
    gerar = _gerador(tamanho_item=1000, total=100)
    assert _bytes(json.dumps(gerar(100), ensure_ascii=False)) > TETO_RESPOSTA_MCP_BYTES

    texto = limitar_resposta(gerar, limite=100)

    assert _bytes(texto) <= TETO_RESPOSTA_MCP_BYTES
    corpo = json.loads(texto)
    assert 0 < len(corpo["itens"]) < 100
    assert corpo["proxima_pagina"] is not None
    assert corpo["limite_aplicado"] == len(corpo["itens"])


def test_resposta_pequena_nao_e_cortada() -> None:
    corpo = json.loads(limitar_resposta(_gerador(10, 5), limite=50))
    assert len(corpo["itens"]) == 5
    assert corpo["proxima_pagina"] is None


def test_proxima_pagina_sempre_presente() -> None:
    assert Pagina((), None, 50).como_dict() == {
        "itens": [],
        "limite_aplicado": 50,
        "proxima_pagina": None,
    }


def test_item_unico_maior_que_o_teto_recusa_com_codigo_estavel() -> None:
    with pytest.raises(InputError) as erro:
        limitar_resposta(_gerador(tamanho_item=40_000, total=3), limite=10)
    assert erro.value.code == "MCP_RESPONSE_TOO_LARGE"
