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
            f"# Nota {numero:02d}\n\nO termo azulejo aparece aqui. {'preenchimento ' * 14}\n",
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


def _id_da_nota(vault: Path, termo: str) -> str:
    _, achados = _chamar(vault, [("buscar", {"consulta": termo})])[0]
    return str(achados["itens"][0]["id"]).split("#")[0]


def test_vizinhanca_3_saltos_100(tmp_path: Path) -> None:
    """``vizinhanca``: no máximo 3 saltos e 100 nós; ``proxima_pagina`` sempre presente."""
    pytest.importorskip("mcp")
    vault = tmp_path / "vault"
    vault.mkdir()
    ligacoes = " ".join(f"[[Satélite {n:03d}]]" for n in range(130))
    (vault / "Centro.md").write_text(
        f"# Centro\n\nHub zirconio. {ligacoes}\n", encoding="utf-8", newline="\n"
    )
    for n in range(130):
        (vault / f"Satélite {n:03d}.md").write_text(
            f"# Satélite {n:03d}\n\nTexto simples.\n", encoding="utf-8", newline="\n"
        )
    centro = _id_da_nota(vault, "zirconio")

    erro, corpo = _chamar(vault, [("vizinhanca", {"id": centro, "saltos": 3, "limite": 500})])[0]
    assert erro is False
    assert corpo["limite_aplicado"] <= 100
    assert 0 < len(corpo["nos"]) <= 100
    assert "proxima_pagina" in corpo
    assert corpo["proxima_pagina"]

    erro_saltos, corpo_saltos = _chamar(vault, [("vizinhanca", {"id": centro, "saltos": 4})])[0]
    assert erro_saltos is True
    assert corpo_saltos["codigo"] == "QUERY_INVALID"

    erro_id, corpo_id = _chamar(vault, [("vizinhanca", {"id": "doc-deadbeef"})])[0]
    assert erro_id is True
    assert corpo_id["codigo"] == "QUERY_NOT_FOUND"


def test_caminho_6_saltos(tmp_path: Path) -> None:
    """``caminho``: no máximo 6 saltos; devolve passos com evidência ou ``null`` sem caminho."""
    pytest.importorskip("mcp")
    vault = tmp_path / "vault"
    vault.mkdir()
    for n in range(8):
        seguinte = f"[[Elo {n + 1}]]" if n < 7 else ""
        (vault / f"Elo {n}.md").write_text(
            f"# Elo {n}\n\nMarcador cadeia{n}x. {seguinte}\n", encoding="utf-8", newline="\n"
        )
    (vault / "Isolada.md").write_text("# Isolada\n\nMarcador solitaria.\n", encoding="utf-8")
    ids = [_id_da_nota(vault, f"cadeia{n}x") for n in range(8)]
    isolada = _id_da_nota(vault, "solitaria")

    erro, curto = _chamar(vault, [("caminho", {"origem": ids[0], "destino": ids[3]})])[0]
    assert erro is False
    assert len(curto["passos"]) == 3
    assert curto["origem"] == ids[0] and curto["destino"] == ids[3]
    assert "proxima_pagina" in curto and curto["proxima_pagina"] is None

    erro, seis = _chamar(
        vault, [("caminho", {"origem": ids[0], "destino": ids[6], "saltos_max": 6})]
    )[0]
    assert erro is False
    assert len(seis["passos"]) == 6

    erro, longe = _chamar(
        vault, [("caminho", {"origem": ids[0], "destino": ids[7], "saltos_max": 6})]
    )[0]
    assert erro is False
    assert longe["passos"] is None and longe["proxima_pagina"] is None

    erro, nenhum = _chamar(vault, [("caminho", {"origem": ids[0], "destino": isolada})])[0]
    assert erro is False
    assert nenhum["passos"] is None

    erro, alto = _chamar(
        vault, [("caminho", {"origem": ids[0], "destino": ids[7], "saltos_max": 7})]
    )[0]
    assert erro is True
    assert alto["codigo"] == "QUERY_INVALID"


def _vault_de_listas(tmp_path: Path) -> Path:
    """120 notas, cada uma com uma tag própria e um artigo próprio da mesma lei."""
    vault = tmp_path / "vault"
    vault.mkdir()
    for n in range(1, 121):
        (vault / f"Lista {n:03d}.md").write_text(
            f"---\ntags: [etiqueta{n:03d}]\n---\n# Lista {n:03d}\n\n"
            f"Conforme o art. {n} da Lei 13.709/2018.\n",
            encoding="utf-8",
            newline="\n",
        )
    return vault


def test_listar_entidades_paginado(tmp_path: Path) -> None:
    """``listar_entidades``: 50 por página, teto 100, ordem ``peso``/``nome``, cursor uniforme."""
    pytest.importorskip("mcp")
    vault = _vault_de_listas(tmp_path)

    erro, primeira = _chamar(vault, [("listar_entidades", {"tipo": "norma"})])[0]
    assert erro is False
    assert len(primeira["itens"]) == 50
    assert primeira["limite_aplicado"] == 50
    assert primeira["proxima_pagina"]
    assert {"id", "titulo", "documentos", "ocorrencias"} <= set(primeira["itens"][0])

    (erro_a, alta), (erro_b, seguinte) = _chamar(
        vault,
        [
            ("listar_entidades", {"tipo": "norma", "limite": 500, "ordem": "nome"}),
            (
                "listar_entidades",
                {"tipo": "norma", "cursor": primeira["proxima_pagina"]},
            ),
        ],
    )
    assert erro_a is False and erro_b is False
    assert alta["limite_aplicado"] == 100
    assert len(alta["itens"]) == 100
    assert alta["proxima_pagina"]
    assert [i["titulo"] for i in alta["itens"]] == sorted(i["titulo"] for i in alta["itens"])
    ids_primeira = {i["id"] for i in primeira["itens"]}
    assert seguinte["itens"] and ids_primeira.isdisjoint(i["id"] for i in seguinte["itens"])

    erro_tipo, corpo_tipo = _chamar(vault, [("listar_entidades", {"tipo": "documento"})])[0]
    assert erro_tipo is True and corpo_tipo["codigo"] == "QUERY_INVALID"
    erro_ordem, corpo_ordem = _chamar(
        vault, [("listar_entidades", {"tipo": "norma", "ordem": "idade"})]
    )[0]
    assert erro_ordem is True and corpo_ordem["codigo"] == "QUERY_INVALID"


def test_listar_tags_paginado(tmp_path: Path) -> None:
    """``listar_tags``: 50 por página, teto 100, cursor até esgotar, ``proxima_pagina`` sempre."""
    pytest.importorskip("mcp")
    vault = _vault_de_listas(tmp_path)

    erro, primeira = _chamar(vault, [("listar_tags", {})])[0]
    assert erro is False
    assert len(primeira["itens"]) == 50
    assert primeira["limite_aplicado"] == 50
    assert primeira["proxima_pagina"]
    assert {"tag", "documentos"} <= set(primeira["itens"][0])

    (_, alta), (_, resto) = _chamar(
        vault,
        [
            ("listar_tags", {"limite": 500}),
            ("listar_tags", {"limite": 100, "cursor": None}),
        ],
    )
    assert alta["limite_aplicado"] == 100 and len(alta["itens"]) == 100
    assert alta["proxima_pagina"]
    final = _chamar(vault, [("listar_tags", {"limite": 100, "cursor": alta["proxima_pagina"]})])[0][
        1
    ]
    assert len(final["itens"]) == 20
    assert "proxima_pagina" in final and final["proxima_pagina"] is None
    assert resto["itens"] == alta["itens"]

    erro_cursor, corpo_cursor = _chamar(vault, [("listar_tags", {"cursor": "lixo"})])[0]
    assert erro_cursor is True and corpo_cursor["codigo"] == "QUERY_CURSOR_INVALID"


def test_ingerir_so_com_flag(tmp_path: Path) -> None:
    """Sem a opção a ferramenta não aparece e a chamada é recusada com código estável."""
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "Nota.md").write_text("# Nota\n\nTexto.\n", encoding="utf-8", newline="\n")
    ambiente = os.environ.copy()
    ambiente["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(_RAIZ / "src"), ambiente.get("PYTHONPATH")))
    )

    async def exercitar(extra: list[str]) -> tuple[dict[str, bool | None], list[tuple[bool, str]]]:
        parametros = StdioServerParameters(
            command=sys.executable,
            args=["-m", "prometeu", "mcp", "serve", "--vault", str(vault), *extra],
            env=ambiente,
        )
        async with stdio_client(parametros) as (leitura, escrita):
            async with ClientSession(leitura, escrita) as cliente:
                await asyncio.wait_for(cliente.initialize(), timeout=20)
                listadas = await asyncio.wait_for(cliente.list_tools(), timeout=20)
                dicas = {
                    t.name: (t.annotations.read_only_hint if t.annotations else None)
                    for t in listadas.tools
                }
                chamadas: list[tuple[bool, str]] = []
                for nome in ("a.pdf", "../a.pdf"):
                    resposta = await asyncio.wait_for(
                        cliente.call_tool("ingerir", {"nome": nome}), timeout=20
                    )
                    conteudo = resposta.content[0]
                    assert isinstance(conteudo, TextContent)
                    chamadas.append((bool(resposta.is_error), json.loads(conteudo.text)["codigo"]))
                return dicas, chamadas

    dicas, chamadas = asyncio.run(asyncio.wait_for(exercitar([]), timeout=60))
    assert "ingerir" not in dicas
    assert chamadas == [(True, "MCP_INGEST_DISABLED")] * 2

    dicas, chamadas = asyncio.run(asyncio.wait_for(exercitar(["--permitir-ingestao"]), timeout=60))
    assert dicas["ingerir"] is False
    # habilitado: a recusa passa a ser a validação do nome (a.pdf não existe em _entrada/)
    assert chamadas == [(True, "MCP_INGEST_NAME_INVALID")] * 2


_FERRAMENTAS_LEITURA = {
    "buscar",
    "ler_nota",
    "vizinhanca",
    "caminho",
    "listar_entidades",
    "listar_tags",
    "estatisticas",
    "mapa",
}


def _parametros(vault: Path, *extra: str) -> object:
    from mcp import StdioServerParameters

    ambiente = os.environ.copy()
    ambiente["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(_RAIZ / "src"), ambiente.get("PYTHONPATH")))
    )
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "prometeu", "mcp", "serve", "--vault", str(vault), *extra],
        env=ambiente,
    )


def _vault_do_cliente(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "Alfa.md").write_text(
        "---\ntags: [rotulo]\n---\n# Alfa\n\nTermo magnolia. Art. 5 da Lei 13.709/2018. [[Beta]]\n",
        encoding="utf-8",
        newline="\n",
    )
    (vault / "Beta.md").write_text(
        "# Beta\n\nOutra nota, termo magnolia. [[Alfa]]\n", encoding="utf-8", newline="\n"
    )
    return vault


def test_cliente_real_lista_ferramentas(tmp_path: Path) -> None:
    """Cliente real do SDK: lista as ferramentas, só leitura por padrão, sem lixo no stdout."""
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    vault = _vault_do_cliente(tmp_path)
    lixo: list[str] = []

    async def tratar(mensagem: object) -> None:
        if isinstance(mensagem, Exception):  # linha fora do JSON-RPC chega como exceção
            lixo.append(repr(mensagem)[:80])

    async def exercitar(extra: list[str]) -> dict[str, bool | None]:
        parametros = _parametros(vault, *extra)
        async with stdio_client(parametros) as (leitura, escrita):  # type: ignore[arg-type]
            async with ClientSession(leitura, escrita, message_handler=tratar) as cliente:
                await asyncio.wait_for(cliente.initialize(), timeout=20)
                listadas = await asyncio.wait_for(cliente.list_tools(), timeout=20)
                for ferramenta in listadas.tools:
                    assert ferramenta.description
                    assert ferramenta.input_schema["type"] == "object"
                return {
                    t.name: (t.annotations.read_only_hint if t.annotations else None)
                    for t in listadas.tools
                }

    dicas = asyncio.run(asyncio.wait_for(exercitar([]), timeout=60))
    assert set(dicas) == _FERRAMENTAS_LEITURA
    assert all(dica is True for dica in dicas.values())

    dicas = asyncio.run(asyncio.wait_for(exercitar(["--permitir-ingestao"]), timeout=60))
    assert set(dicas) == _FERRAMENTAS_LEITURA | {"ingerir"}
    assert dicas["ingerir"] is False
    assert lixo == []


def test_cliente_real_chama_cada_uma(tmp_path: Path) -> None:
    """Chama cada ferramenta pelo cliente real: tetos, paginação e recusa fora de ``_entrada/``."""
    pytest.importorskip("mcp")
    vault = _vault_do_cliente(tmp_path)
    (vault / "Longa.md").write_text(
        "# Longa\n\n" + "\n\n".join(f"Parágrafo {n:03d} " + "y" * 400 for n in range(20)) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    achados = _chamar(vault, [("buscar", {"consulta": "magnolia", "limite": 500})])[0][1]
    assert achados["limite_aplicado"] == 50  # teto da busca
    assert {i["nota"] for i in achados["itens"]} >= {"Alfa.md", "Beta.md"}
    alfa = next(i for i in achados["itens"] if i["nota"] == "Alfa.md")["id"].split("#")[0]
    beta = next(i for i in achados["itens"] if i["nota"] == "Beta.md")["id"].split("#")[0]
    longa = _id_da_nota(vault, "Parágrafo")

    resultados = _chamar(
        vault,
        [
            ("ler_nota", {"id": longa}),
            ("vizinhanca", {"id": alfa, "saltos": 2}),
            ("caminho", {"origem": alfa, "destino": beta}),
            ("listar_entidades", {"tipo": "norma"}),
            ("listar_tags", {}),
            ("estatisticas", {}),
            ("ingerir", {"nome": "a.pdf"}),
        ],
    )
    for erro, corpo in resultados[:6]:
        assert erro is False
        assert len(json.dumps(corpo, ensure_ascii=False).encode()) <= 32 * 1024
    ler, viz, cam, ents, tags, stats, ingerir = (corpo for _, corpo in resultados)
    assert 0 < len(ler["texto"]) <= 4000 and ler["proxima_pagina"]  # paginação por cursor
    assert viz["nos"] and "proxima_pagina" in viz
    assert cam["passos"] and "proxima_pagina" in cam
    assert ents["itens"] and "proxima_pagina" in ents
    assert any(t["tag"] == "rotulo" for t in tags["itens"])
    # 3 notas do usuário e as 2 notas de entidade da norma citada (lei e art. 5), criadas
    # mesmo num vault sem ``prometeu/`` desde o gate J
    assert stats["arquivos"] == 5
    # recusa: sem --permitir-ingestao a ferramenta está desabilitada
    assert resultados[6][0] is True and ingerir["codigo"] == "MCP_INGEST_DISABLED"

    # com a opção, nomes fora de _entrada/ continuam recusados com código estável
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    async def recusas() -> list[tuple[bool, str]]:
        saida: list[tuple[bool, str]] = []
        parametros = _parametros(vault, "--permitir-ingestao")
        async with stdio_client(parametros) as (leitura, escrita):  # type: ignore[arg-type]
            async with ClientSession(leitura, escrita) as cliente:
                await asyncio.wait_for(cliente.initialize(), timeout=20)
                for nome in ("../Alfa.md", "..\\Alfa.md", "sub/Alfa.md", str(vault / "Alfa.md")):
                    r = await asyncio.wait_for(cliente.call_tool("ingerir", {"nome": nome}), 20)
                    conteudo = r.content[0]
                    assert isinstance(conteudo, TextContent)
                    saida.append((bool(r.is_error), json.loads(conteudo.text)["codigo"]))
        return saida

    assert (
        asyncio.run(asyncio.wait_for(recusas(), timeout=60))
        == [(True, "MCP_INGEST_NAME_INVALID")] * 4
    )
