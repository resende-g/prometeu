"""Configuração de logging do MCP: o stdout pertence exclusivamente ao JSON-RPC."""

import logging
import sys

_LOGGER_NAME = "prometeu.mcp"


def configurar_logging() -> logging.Logger:
    """Configura o logger do MCP somente no stderr, sem propagar para outro handler."""
    logger = logging.getLogger(_LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger
