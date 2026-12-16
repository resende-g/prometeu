"""Integração do servidor MCP por stdio, sempre com vaults sintéticos (gate H)."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

_RAIZ = Path(__file__).resolve().parents[2]


def test_servidor_inicia_indexa_le(tmp_path: Path) -> None:
    """O servidor indexa uma vez, expõe estatísticas e não vira um indexador contínuo."""
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "Nota inicial.md").write_text(
        "# Nota inicial\n\nTexto sintético para a indexação inicial.\n",
        encoding="utf-8",
        newline="\n",
    )
    indice = vault / ".prometeu" / "indice.sqlite"
    assert not indice.exists()

    ambiente = os.environ.copy()
    ambiente["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(_RAIZ / "src"), ambiente.get("PYTHONPATH")))
    )
    parametros = StdioServerParameters(
        command=sys.executable,
        args=["-m", "prometeu", "mcp", "serve", "--vault", str(vault)],
        env=ambiente,
    )

    async def exercitar() -> tuple[set[str], dict[str, object], dict[str, object]]:
        async with stdio_client(parametros) as (leitura, escrita):
            async with ClientSession(leitura, escrita) as cliente:
                await asyncio.wait_for(cliente.initialize(), timeout=20)
                listadas = await asyncio.wait_for(cliente.list_tools(), timeout=20)
                primeira = await asyncio.wait_for(cliente.call_tool("estatisticas", {}), timeout=20)
                assert indice.is_file(), "a indexação inicial não criou o banco"
                (vault / "Nota posterior.md").write_text(
                    "# Nota posterior\n\nCriada depois da inicialização do servidor.\n",
                    encoding="utf-8",
                    newline="\n",
                )
                segunda = await asyncio.wait_for(cliente.call_tool("estatisticas", {}), timeout=20)
                assert not primeira.is_error and not segunda.is_error
                conteudo_inicial = primeira.content[0]
                conteudo_posterior = segunda.content[0]
                assert isinstance(conteudo_inicial, TextContent)
                assert isinstance(conteudo_posterior, TextContent)
                return (
                    {ferramenta.name for ferramenta in listadas.tools},
                    json.loads(conteudo_inicial.text),
                    json.loads(conteudo_posterior.text),
                )

    nomes, estatisticas_iniciais, estatisticas_posteriores = asyncio.run(
        asyncio.wait_for(exercitar(), timeout=60)
    )

    assert "estatisticas" in nomes
    assert estatisticas_iniciais["arquivos"] == 1
    assert estatisticas_iniciais["nos_por_tipo"]["documento"] == 1  # type: ignore[index]
    assert estatisticas_iniciais["indice"]["esquema"] == 1  # type: ignore[index]
    assert estatisticas_posteriores == estatisticas_iniciais
