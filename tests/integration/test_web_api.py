"""API de leitura do app web (I6, J): grafo, nó, busca, estatísticas e mapa."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import requisitar, semear_documentos, semear_grafo, servidor_web  # noqa: E402

_DOC = "doc-11111111"


def _semear_pequeno(vault: Path) -> None:
    semear_grafo(
        vault / ".prometeu" / "indice.sqlite", nos=30, arestas_por_no=3, titulo_extra="termo"
    )


def test_api_grafo_filtros(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        todos = requisitar(servidor, "GET", "/api/grafo")
        so_docs = requisitar(servidor, "GET", "/api/grafo?tipos=documento")
        sem_arestas = requisitar(servidor, "GET", "/api/grafo?tipos_aresta=cita")
        foco = requisitar(servidor, "GET", f"/api/grafo?foco={_DOC}&saltos=2&limite_nos=5")
        ruim = requisitar(servidor, "GET", "/api/grafo?tipos=inexistente")
        saltos = requisitar(servidor, "GET", f"/api/grafo?foco={_DOC}&saltos=abc")
        duplicado = requisitar(servidor, "GET", "/api/grafo?tag=a&tag=b")
        intensidade = requisitar(servidor, "GET", "/api/grafo?intensidade_min=2")
        post = requisitar(servidor, "POST", "/api/grafo", corpo=b"")

    assert todos.status == 200
    corpo = todos.json()
    assert {"nos", "arestas", "parcial", "total_nos", "total_arestas"} <= set(corpo)
    assert corpo["total_nos"] == len(corpo["nos"]) > 0
    assert {n["tipo"] for n in so_docs.json()["nos"]} == {"documento"}
    assert sem_arestas.status == 200
    assert {a["tipo"] for a in sem_arestas.json()["arestas"]} <= {"cita"}
    assert foco.status == 200
    assert foco.json()["centro"] == _DOC
    assert len(foco.json()["nos"]) <= 5
    for erro in (ruim, saltos, duplicado, intensidade):
        assert erro.status == 400
        assert erro.json()["codigo"] == "QUERY_INVALID"
    assert post.status == 405


def test_api_no_id(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        achado = requisitar(servidor, "GET", f"/api/no/{_DOC}")
        ausente = requisitar(servidor, "GET", "/api/no/doc-deadbeef")
        malformado = requisitar(servidor, "GET", "/api/no/Doc%20Ruim")
        sem_id = requisitar(servidor, "GET", "/api/no/")
        barra = requisitar(servidor, "GET", f"/api/no/{_DOC}/extra")
        sem_token = requisitar(servidor, "GET", f"/api/no/{_DOC}", token=False)

    assert achado.status == 200
    corpo = achado.json()
    assert corpo["id"] == _DOC
    assert corpo["tipo"] == "documento"
    assert "texto" in corpo
    assert (ausente.status, ausente.json()["codigo"]) == (404, "QUERY_NOT_FOUND")
    assert (malformado.status, malformado.json()["codigo"]) == (400, "QUERY_INVALID")
    assert sem_id.status == 404
    assert barra.status == 404
    assert sem_token.status == 401


def test_api_buscar(tmp_path: Path) -> None:
    with servidor_web(tmp_path, preparar=_semear_pequeno) as servidor:
        pagina = requisitar(servidor, "GET", "/api/buscar?q=termo&limite=5")
        segunda = requisitar(
            servidor,
            "GET",
            f"/api/buscar?q=termo&limite=5&cursor={pagina.json()['proxima_pagina']}",
        )
        sem_q = requisitar(servidor, "GET", "/api/buscar")
        limite_ruim = requisitar(servidor, "GET", "/api/buscar?q=termo&limite=zero")
        tipos = requisitar(servidor, "GET", "/api/buscar?q=termo&tipos=documento,tag")

    corpo = pagina.json()
    assert pagina.status == 200
    assert len(corpo["itens"]) == 5
    assert corpo["proxima_pagina"]
    assert {"id", "tipo", "titulo", "trecho", "pontuacao"} <= set(corpo["itens"][0])
    assert segunda.status == 200
    assert not {i["id"] for i in corpo["itens"]} & {i["id"] for i in segunda.json()["itens"]}
    assert (sem_q.status, sem_q.json()["codigo"]) == (400, "QUERY_INVALID")
    assert limite_ruim.status == 400
    assert tipos.status == 200


def test_api_buscar_prefixo(tmp_path: Path) -> None:
    def itens(servidor: object, query: str) -> list[dict[str, object]]:
        resposta = requisitar(servidor, "GET", f"/api/buscar?{query}")  # type: ignore[arg-type]
        assert resposta.status == 200
        return resposta.json()["itens"]  # type: ignore[no-any-return]

    with servidor_web(tmp_path, preparar=_semear_pequeno) as servidor:
        assert itens(servidor, "q=term") == []
        assert itens(servidor, "q=term&prefixo=0") == []
        assert itens(servidor, "q=term&prefixo=1")
        # Operador e pontuação continuam texto, e nada quebra.
        for q in ("-", "%22", "*", "term*", "NEAR("):
            itens(servidor, f"q={q}&prefixo=1")
        ruim = requisitar(servidor, "GET", "/api/buscar?q=term&prefixo=sim")
    assert (ruim.status, ruim.json()["codigo"]) == (400, "QUERY_INVALID")


def test_api_estatisticas_config(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        estatisticas = requisitar(servidor, "GET", "/api/estatisticas")
        config = requisitar(servidor, "GET", "/api/config")
        escrita = requisitar(servidor, "PUT", "/api/estatisticas", corpo=b"")

    corpo = estatisticas.json()
    assert estatisticas.status == 200
    assert corpo["nos_por_tipo"]["documento"] >= 1
    assert {"arestas_por_tipo", "arquivos", "avisos_por_codigo", "indice"} <= set(corpo)
    assert config.status == 200
    assert config.json()["watch"] is False
    assert escrita.status == 405


def test_api_sem_indice_vira_503(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        resposta = requisitar(servidor, "GET", "/api/estatisticas")
        config = requisitar(servidor, "GET", "/api/config")

    assert (resposta.status, resposta.json()["codigo"]) == (503, "INDEX_MISSING")
    assert config.status == 200  # /api/config não depende do índice


def test_api_resposta_acima_do_teto_vira_erro(tmp_path: Path) -> None:
    def semear(vault: Path) -> None:
        semear_documentos(vault / ".prometeu" / "indice.sqlite", ["alfa beta"])

    with servidor_web(tmp_path, preparar=semear, teto_resposta_bytes=10) as servidor:
        resposta = requisitar(servidor, "GET", "/api/estatisticas")

    assert resposta.status == 500
    assert resposta.json()["codigo"] == "WEB_RESPONSE_TOO_LARGE"


@pytest.mark.parametrize("nome", ["..", "CON.png", "a/b.png"])
def test_validar_nome_anexo_recusa(nome: str) -> None:
    from prometeu.document.contracts import InputError
    from prometeu.web.api import validar_nome_anexo

    with pytest.raises(InputError) as erro:
        validar_nome_anexo("doc" if nome != ".." else "..", nome)
    assert erro.value.code == "WEB_REQUEST_INVALID"


def test_api_mapa(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        mapa = requisitar(servidor, "GET", "/api/mapa?documentos=3")
        ruim = requisitar(servidor, "GET", "/api/mapa?documentos=zero")
        desconhecido = requisitar(servidor, "GET", "/api/mapa?outro=1")
        sem_token = requisitar(servidor, "GET", "/api/mapa", token=False)
        grafo = requisitar(servidor, "GET", "/api/grafo?tipos=documento")

    assert mapa.status == 200
    corpo = mapa.json()
    assert {"pastas", "documentos", "entidades", "tags", "nos_por_tipo", "geracao"} <= set(corpo)
    assert 0 < len(corpo["documentos"]) <= 3
    assert all(d["caminho"].endswith(".md") for d in corpo["documentos"])
    assert (ruim.status, ruim.json()["codigo"]) == (400, "QUERY_INVALID")
    assert desconhecido.status == 400
    assert sem_token.status == 401
    assert all(n["pasta"] is not None for n in grafo.json()["nos"])
