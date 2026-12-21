"""Servidor MCP local por stdio; o SDK externo só é importado sob demanda."""

import json
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

import prometeu
from prometeu.document.contracts import GraphIndexError, InputError
from prometeu.graph.consultas import ConsultasGrafo, ConsultasSQLite
from prometeu.graph.indexer import NOME_INDICE, indexar_vault
from prometeu.mcp.ferramentas import (
    AVISO_CONTEUDO,
    DESCRICAO_INGERIR,
    DESCRICOES,
    chamar_ferramenta,
    listar_ferramentas,
)
from prometeu.mcp.logging import configurar_logging
from prometeu.vault.layout import INDEX_FOLDER

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

__all__ = [
    "configurar_logging",
    "criar_servidor",
    "estatisticas",
    "listar_ferramentas",
    "servir",
]


def _descricao(nome: str) -> str:
    """Descrição da ferramenta, sempre com o aviso de que o conteúdo do vault é só dado."""
    return DESCRICOES[nome] + AVISO_CONTEUDO


def _classe_servidor() -> "type[MCPServer]":
    """Carrega o SDK opcional ou devolve o código de disponibilidade previsto na arquitetura."""
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError:
        raise InputError(
            "MCP_UNAVAILABLE",
            "O suporte MCP não está instalado; instale o extra opcional `prometeu[mcp]`.",
        ) from None
    return MCPServer


def estatisticas(consultas: ConsultasGrafo) -> str:
    """Devolve as contagens do índice no JSON compacto do contrato MCP."""
    return json.dumps(asdict(consultas.estatisticas()), ensure_ascii=False, separators=(",", ":"))


def criar_servidor(
    consultas: ConsultasGrafo, *, permitir_ingestao: bool = False, vault: Path | None = None
) -> Any:
    """Cria o servidor da SDK 2.x e registra as ferramentas já entregues neste gate."""
    servidor = _classe_servidor()(name="prometeu", version=prometeu.__version__)
    from mcp.types import CallToolResult, TextContent, ToolAnnotations

    somente_leitura = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )

    def _resultado(nome: str, argumentos: dict[str, Any]) -> CallToolResult:
        resposta = chamar_ferramenta(
            consultas, nome, argumentos, vault=vault, permitir_ingestao=permitir_ingestao
        )
        return CallToolResult(
            content=[TextContent(type="text", text=resposta.conteudo)], is_error=resposta.isError
        )

    @servidor.tool(
        name="mapa",
        description=_descricao("mapa"),
        annotations=somente_leitura,
        structured_output=False,
    )
    def mapa(limite: int = 12, entidades: int = 5) -> CallToolResult:
        return _resultado("mapa", {"limite": limite, "entidades": entidades})

    @servidor.tool(
        name="buscar",
        description=_descricao("buscar"),
        annotations=somente_leitura,
        structured_output=False,
    )
    def buscar(
        consulta: str,
        tipos: list[str] | None = None,
        tag: str | None = None,
        limite: int = 20,
        cursor: str | None = None,
    ) -> CallToolResult:
        return _resultado(
            "buscar",
            {"consulta": consulta, "tipos": tipos, "tag": tag, "limite": limite, "cursor": cursor},
        )

    @servidor.tool(
        name="ler_nota",
        description=_descricao("ler_nota"),
        annotations=somente_leitura,
        structured_output=False,
    )
    def ler_nota(id: str, cursor: str | None = None) -> CallToolResult:
        return _resultado("ler_nota", {"id": id, "cursor": cursor})

    @servidor.tool(
        name="vizinhanca",
        description=_descricao("vizinhanca"),
        annotations=somente_leitura,
        structured_output=False,
    )
    def vizinhanca(
        id: str,
        saltos: int = 1,
        tipos_aresta: list[str] | None = None,
        limite: int = 50,
        cursor: str | None = None,
    ) -> CallToolResult:
        return _resultado(
            "vizinhanca",
            {
                "id": id,
                "saltos": saltos,
                "tipos_aresta": tipos_aresta,
                "limite": limite,
                "cursor": cursor,
            },
        )

    @servidor.tool(
        name="caminho",
        description=_descricao("caminho"),
        annotations=somente_leitura,
        structured_output=False,
    )
    def caminho(origem: str, destino: str, saltos_max: int = 4) -> CallToolResult:
        return _resultado(
            "caminho", {"origem": origem, "destino": destino, "saltos_max": saltos_max}
        )

    @servidor.tool(
        name="listar_entidades",
        description=_descricao("listar_entidades"),
        annotations=somente_leitura,
        structured_output=False,
    )
    def listar_entidades(
        tipo: str,
        prefixo: str | None = None,
        ordem: str = "peso",
        limite: int = 50,
        cursor: str | None = None,
    ) -> CallToolResult:
        return _resultado(
            "listar_entidades",
            {
                "tipo": tipo,
                "prefixo": prefixo,
                "ordem": ordem,
                "limite": limite,
                "cursor": cursor,
            },
        )

    @servidor.tool(
        name="listar_tags",
        description=_descricao("listar_tags"),
        annotations=somente_leitura,
        structured_output=False,
    )
    def listar_tags(limite: int = 50, cursor: str | None = None) -> CallToolResult:
        return _resultado("listar_tags", {"limite": limite, "cursor": cursor})

    @servidor.tool(
        name="estatisticas",
        description=_descricao("estatisticas"),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
        structured_output=False,
    )
    def obter_estatisticas() -> str:
        return estatisticas(consultas)

    if permitir_ingestao:

        @servidor.tool(
            name="ingerir",
            description=DESCRICAO_INGERIR + AVISO_CONTEUDO,
            annotations=ToolAnnotations(
                read_only_hint=False,
                destructive_hint=False,
                idempotent_hint=True,
                open_world_hint=False,
            ),
            structured_output=False,
        )
        async def ingerir(nome: str) -> CallToolResult:
            # `async` de propósito: o SDK roda ferramentas síncronas numa thread de trabalho,
            # e o prazo da ingestão (`deadline`, SIGALRM) só existe na thread principal no
            # POSIX. Na corrotina a ingestão roda na thread principal, no laço do servidor.
            return _resultado("ingerir", {"nome": nome})

    else:
        chamar_original = servidor.call_tool

        async def chamar_sem_ingestao(
            nome: str, argumentos: dict[str, Any], contexto: Any = None
        ) -> Any:
            """``ingerir`` não é listada sem a opção; chamá-la devolve o código estável."""
            if nome == "ingerir":
                resposta = chamar_ferramenta(consultas, nome, argumentos)
                return CallToolResult(
                    content=[TextContent(type="text", text=resposta.conteudo)],
                    is_error=resposta.isError,
                )
            return await chamar_original(nome, argumentos, contexto)

        servidor.call_tool = chamar_sem_ingestao  # type: ignore[method-assign,assignment]
    return servidor


def servir(vault: Path, *, permitir_ingestao: bool = False) -> None:
    """Indexa uma vez, reabre o índice por ``ConsultasSQLite`` (mode=ro) e serve em stdio."""
    _classe_servidor()  # falha antes de escrever no vault se o extra estiver ausente
    logger = configurar_logging()
    try:
        resultado = indexar_vault(vault)
    except GraphIndexError as erro:
        if erro.code != "INDEX_LOCKED":
            raise
        logger.warning("INDEX_LOCKED; o MCP usará o índice existente somente para leitura.")
    else:
        logger.info(
            "Indexação inicial: %d novo(s), %d alterado(s), %d removido(s), "
            "%d inalterado(s), %d aviso(s).",
            resultado.novos,
            resultado.alterados,
            resultado.removidos,
            resultado.inalterados,
            len(resultado.avisos),
        )

    consultas = ConsultasSQLite(Path(vault) / INDEX_FOLDER / NOME_INDICE)
    try:
        criar_servidor(consultas, permitir_ingestao=permitir_ingestao, vault=Path(vault)).run(
            "stdio"
        )
    finally:
        consultas.fechar()
