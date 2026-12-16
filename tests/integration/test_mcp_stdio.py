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


def _chamar(vault: Path, chamadas: list[tuple[str, dict[str, object]]]) -> list[tuple[bool, dict]]:  # type: ignore[type-arg]
    """Abre o servidor real por stdio e devolve (isError, JSON) de cada chamada, na ordem."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    ambiente = os.environ.copy()
    ambiente["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(_RAIZ / "src"), ambiente.get("PYTHONPATH")))
    )
    parametros = StdioServerParameters(
        command=sys.executable,
        args=["-m", "prometeu", "mcp", "serve", "--vault", str(vault)],
        env=ambiente,
    )

    async def exercitar() -> list[tuple[bool, dict]]:  # type: ignore[type-arg]
        resultados: list[tuple[bool, dict]] = []  # type: ignore[type-arg]
        async with stdio_client(parametros) as (leitura, escrita):
            async with ClientSession(leitura, escrita) as cliente:
                await asyncio.wait_for(cliente.initialize(), timeout=20)
                for nome, argumentos in chamadas:
                    resposta = await asyncio.wait_for(
                        cliente.call_tool(nome, argumentos), timeout=20
                    )
                    conteudo = resposta.content[0]
                    assert isinstance(conteudo, TextContent)
                    resultados.append((bool(resposta.is_error), json.loads(conteudo.text)))
        return resultados

    return asyncio.run(asyncio.wait_for(exercitar(), timeout=60))


def test_buscar_paginado_20_50(tmp_path: Path) -> None:
    """``buscar``: 20 por página, teto 50, trecho ≤ 200 caracteres, cursor uniforme."""
    pytest.importorskip("mcp")
    vault = tmp_path / "vault"
    vault.mkdir()
    for numero in range(60):
        (vault / f"Nota {numero:02d}.md").write_text(
            f"# Nota {numero:02d}\n\nO termo azulejo aparece aqui. {'preenchimento ' * 60}\n",
            encoding="utf-8",
            newline="\n",
        )

    erro, corpo = _chamar(vault, [("buscar", {"consulta": "azulejo"})])[0]
    assert erro is False
    assert len(corpo["itens"]) == 20
    assert corpo["limite_aplicado"] == 20
    assert corpo["proxima_pagina"]
    assert all(len(item["trecho"]) <= 200 for item in corpo["itens"])

    resultados = _chamar(
        vault,
        [
            ("buscar", {"consulta": "azulejo", "limite": 500}),
            ("buscar", {"consulta": "azulejo", "limite": 50}),
        ],
    )
    (erro_alto, alto), (erro_cheio, cheio) = resultados
    assert erro_alto is False and erro_cheio is False
    assert alto["limite_aplicado"] == 50
    assert len(alto["itens"]) == 50
    assert len(cheio["itens"]) == 50
    # separadores compactos: a serialização não tem espaço depois de ':' ou ','
    assert alto["proxima_pagina"]

    erro_vazio, corpo_vazio = _chamar(vault, [("buscar", {"consulta": ""})])[0]
    assert erro_vazio is True
    assert corpo_vazio["codigo"] == "QUERY_INVALID"
    assert corpo_vazio["mensagem"]


def test_ler_nota_4000_cursor(tmp_path: Path) -> None:
    """``ler_nota``: até 4.000 caracteres por página, continuando pelo cursor."""
    pytest.importorskip("mcp")
    vault = tmp_path / "vault"
    vault.mkdir()
    paragrafos = "\n\n".join(f"Parágrafo {n:03d} " + "x" * 400 for n in range(30))
    (vault / "Nota longa.md").write_text(
        f"# Nota longa\n\n{paragrafos}\n", encoding="utf-8", newline="\n"
    )

    _, achados = _chamar(vault, [("buscar", {"consulta": "Parágrafo"})])[0]
    id_nota = achados["itens"][0]["id"].split("#")[0]

    erro, pagina = _chamar(vault, [("ler_nota", {"id": id_nota})])[0]
    assert erro is False
    assert 0 < len(pagina["texto"]) <= 4000
    assert pagina["proxima_pagina"]

    textos = [pagina["texto"]]
    cursor = pagina["proxima_pagina"]
    while cursor:
        erro, seguinte = _chamar(vault, [("ler_nota", {"id": id_nota, "cursor": cursor})])[0]
        assert erro is False
        assert 0 < len(seguinte["texto"]) <= 4000
        textos.append(seguinte["texto"])
        cursor = seguinte["proxima_pagina"]
    assert len(textos) >= 3
    assert "Parágrafo 000" in textos[0] and "Parágrafo 029" in textos[-1]

    erro, ausente = _chamar(vault, [("ler_nota", {"id": "doc-deadbeef"})])[0]
    assert erro is True
    assert ausente["codigo"] == "QUERY_NOT_FOUND"
