"""Testes unitários do servidor MCP local (gate H, tarefa H2)."""

import asyncio
import logging
import re
import sys
from typing import Any

import pytest

# O que o roteiro põe entre crases e não é ferramenta: campos das respostas e a forma de citar.
_CAMPOS_DO_ROTEIRO = {"id", "nota", "ancora", "nota#^ancora"}


def test_logs_so_stderr() -> None:
    """Nenhum handler do MCP pode disputar o stdout com o protocolo JSON-RPC."""
    from prometeu.mcp.server import configurar_logging

    logger = configurar_logging()

    manipuladores = [
        handler for handler in logger.handlers if isinstance(handler, logging.StreamHandler)
    ]
    assert manipuladores, "o logger do MCP precisa de ao menos um handler de fluxo"
    assert all(handler.stream is sys.stderr for handler in manipuladores)
    assert logger.propagate is False


def test_roteiro_do_mapa_so_cita_ferramentas_registradas() -> None:
    """O agente segue o roteiro ao pé da letra: toda ferramenta citada precisa existir."""
    pytest.importorskip("mcp")
    from prometeu.mcp.server import criar_servidor
    from prometeu.mcp.tools.mapa import ROTEIRO

    consultas: Any = None  # listar as ferramentas não consulta o índice
    registradas = {f.name for f in asyncio.run(criar_servidor(consultas).list_tools())}
    citadas = set(re.findall(r"`([^`]+)`", " ".join(ROTEIRO))) - _CAMPOS_DO_ROTEIRO

    assert citadas, "o roteiro precisa dizer que ferramenta usar"
    assert citadas <= registradas, f"não registradas: {sorted(citadas - registradas)}"
