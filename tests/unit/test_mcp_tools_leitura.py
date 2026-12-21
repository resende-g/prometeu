"""Registro das ferramentas MCP: ``readOnlyHint`` e teto de resposta (gate H, H6)."""

import asyncio
import json
from pathlib import Path
from typing import Any

from prometeu.graph.limites import TETO_RESPOSTA_MCP_BYTES
from prometeu.mcp.ferramentas import chamar_ferramenta, listar_ferramentas

ESPERADAS = {
    "buscar",
    "ler_nota",
    "vizinhanca",
    "caminho",
    "listar_entidades",
    "listar_tags",
    "estatisticas",
    "mapa",
}


def test_readonly_hint_todas() -> None:
    ferramentas = listar_ferramentas(permitir_ingestao=False)
    assert {f.name for f in ferramentas} == ESPERADAS
    assert all(f.readOnlyHint is True for f in ferramentas)


def test_readonly_hint_no_servidor_registrado() -> None:
    from prometeu.mcp.server import criar_servidor

    servidor = criar_servidor(object())  # type: ignore[arg-type]
    registradas: Any = asyncio.run(servidor.list_tools())
    assert {t.name for t in registradas} == ESPERADAS
    assert all(t.annotations is not None and t.annotations.read_only_hint for t in registradas)


def test_resposta_de_ferramenta_respeita_teto(tmp_path: Path) -> None:
    from seg_apoio import semear_grafo

    from prometeu.graph.consultas import ConsultasSQLite

    db = tmp_path / "indice.sqlite"
    centro = semear_grafo(db, nos=200, concentrador=True, titulo_extra="é" * 280)
    consultas = ConsultasSQLite(db)
    try:
        resposta = chamar_ferramenta(consultas, "vizinhanca", {"id": centro, "limite": 100})
    finally:
        consultas.fechar()
    assert not resposta.isError
    assert len(resposta.conteudo.encode("utf-8")) <= TETO_RESPOSTA_MCP_BYTES
    assert json.loads(resposta.conteudo)["proxima_pagina"] is not None
