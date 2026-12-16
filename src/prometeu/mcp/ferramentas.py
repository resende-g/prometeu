"""Despacho das ferramentas MCP sobre ``ConsultasGrafo`` (gate H, H3).

``chamar_ferramenta`` é o único caminho entre o protocolo e o índice: devolve sempre um
``ResultadoFerramenta`` com o JSON compacto em ``conteudo``. Falhas viram ``isError`` com
``{codigo, mensagem}`` (códigos estáveis, mensagens em português sem texto de documento);
nenhuma exceção de consulta escapa para o cliente.
"""

import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from prometeu.document.contracts import PrometeuError
from prometeu.graph.consultas import ConsultasGrafo
from prometeu.mcp.tools import grafo, leitura, listas

__all__ = ["FERRAMENTAS_LEITURA", "ResultadoFerramenta", "chamar_ferramenta", "compactar"]

logger = logging.getLogger(__name__)

FERRAMENTAS_LEITURA: Final[Mapping[str, Callable[..., dict[str, Any]]]] = {
    "buscar": leitura.buscar,
    "ler_nota": leitura.ler_nota,
    "vizinhanca": grafo.vizinhanca,
    "caminho": grafo.caminho,
    "listar_entidades": listas.listar_entidades,
    "listar_tags": listas.listar_tags,
}


@dataclass(frozen=True, slots=True)
class ResultadoFerramenta:
    isError: bool  # noqa: N815  (nome do campo do protocolo MCP)
    conteudo: str  # JSON compacto


def compactar(corpo: object) -> str:
    """JSON compacto do contrato MCP: sem espaços e sem escape de não-ASCII."""
    return json.dumps(corpo, ensure_ascii=False, separators=(",", ":"))


def _erro(codigo: str, mensagem: str) -> ResultadoFerramenta:
    return ResultadoFerramenta(True, compactar({"codigo": codigo, "mensagem": mensagem}))


def chamar_ferramenta(
    consultas: ConsultasGrafo, nome: str, argumentos: Mapping[str, Any]
) -> ResultadoFerramenta:
    """Executa a ferramenta ``nome``; erros viram resultado ``isError``, nunca exceção."""
    ferramenta = FERRAMENTAS_LEITURA.get(nome)
    if ferramenta is None:
        return _erro("MCP_TOOL_UNKNOWN", "Ferramenta desconhecida.")
    try:
        corpo = ferramenta(consultas, **argumentos)
    except PrometeuError as erro:
        return _erro(erro.code, str(erro))
    except TypeError:
        return _erro("MCP_ARGS_INVALID", "Argumentos inválidos para a ferramenta.")
    except Exception as erro:
        logger.error("Falha inesperada na ferramenta %s: %s", nome, type(erro).__name__)
        return _erro("MCP_INTERNAL", "Falha interna ao executar a ferramenta.")
    return ResultadoFerramenta(False, compactar(corpo))
