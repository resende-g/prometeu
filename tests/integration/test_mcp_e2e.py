"""Fechamento do gate H (H10): ingestão → índice → cliente real do SDK MCP, tudo sintético."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tests.support.docx import paragraph, write_docx

_RAIZ = Path(__file__).resolve().parents[2]
_TERMO = "azulejaria"


def _ambiente() -> dict[str, str]:
    ambiente = os.environ.copy()
    ambiente["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(_RAIZ / "src"), ambiente.get("PYTHONPATH")))
    )
    ambiente["PYTHONUTF8"] = "1"
    return ambiente


def test_ingestao_indice_cliente_mcp(tmp_path: Path) -> None:
    """Vault gerado → ingest → mcp serve → ``buscar`` e ``ler_nota`` acham a nota."""
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    vault = tmp_path / "vault"
    vault.mkdir()
    docx = write_docx(
        tmp_path / "fundamentos.docx",
        paragraph("Fundamentos", style="Heading1")
        + paragraph(f"Texto sintético sobre {_TERMO} para o teste de fechamento do gate H."),
    )
    ambiente = _ambiente()
    ingestao = subprocess.run(
        [sys.executable, "-m", "prometeu", "ingest", str(docx), "--vault", str(vault)],
        env=ambiente,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert ingestao.returncode == 0, ingestao.stderr

    parametros = StdioServerParameters(
        command=sys.executable,
        args=["-m", "prometeu", "mcp", "serve", "--vault", str(vault)],
        env=ambiente,
    )

    async def exercitar() -> tuple[dict[str, object], dict[str, object]]:
        async with stdio_client(parametros) as (leitura, escrita):
            async with ClientSession(leitura, escrita) as cliente:
                await asyncio.wait_for(cliente.initialize(), timeout=30)
                busca = await asyncio.wait_for(
                    cliente.call_tool("buscar", {"consulta": _TERMO}), timeout=30
                )
                assert not busca.is_error
                texto_busca = busca.content[0]
                assert isinstance(texto_busca, TextContent)
                corpo_busca = json.loads(texto_busca.text)
                assert corpo_busca["itens"], "a busca não achou a nota ingerida"
                leitura_nota = await asyncio.wait_for(
                    cliente.call_tool("ler_nota", {"id": corpo_busca["itens"][0]["id"]}),
                    timeout=30,
                )
                assert not leitura_nota.is_error
                texto_nota = leitura_nota.content[0]
                assert isinstance(texto_nota, TextContent)
                return corpo_busca, json.loads(texto_nota.text)

    busca, nota = asyncio.run(asyncio.wait_for(exercitar(), timeout=90))

    assert _TERMO in busca["itens"][0]["trecho"]  # type: ignore[index]
    assert _TERMO in nota["texto"]  # type: ignore[operator]
    assert nota["titulo"]
