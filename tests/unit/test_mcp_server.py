"""Testes unitários do servidor MCP local (gate H, tarefa H2)."""

import logging
import sys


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
