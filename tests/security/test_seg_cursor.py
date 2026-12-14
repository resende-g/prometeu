"""Testes de segurança T20: cursor adulterado.

Base64url + JSON validado campo a campo, teto de 512 bytes, vínculo com a consulta.

O cursor é validado por ``ConsultasGrafo`` (última linha de defesa, arquitetura 3.4); MCP e
web só repassam o código. Contrato dos erros (classe e ``.code`` exatos, arquitetura seção 8):

- ``QUERY_CURSOR_INVALID`` — ``InputError``; HTTP 400; MCP ``isError`` com ``codigo``.
- ``QUERY_CURSOR_STALE`` — ``InputError``; o índice mudou desde o cursor (HTTP 400, o cliente
  refaz a consulta; status a confirmar na I6).

Nomes a confirmar na G12: ``prometeu.graph.consultas.codificar_cursor(consulta_sha256=,
geracao=, chave=)`` e ``decodificar_cursor(cursor, consulta_sha256, geracao_atual=)``.
"""

import base64
import json
import sqlite3
from pathlib import Path

import pytest
from seg_apoio import chamar_ferramenta, requisitar, semear_grafo, servidor_web

from prometeu.document.contracts import InputError

_CONSULTA = "abc123"
_DADOS = {"v": 1, "consulta": _CONSULTA, "geracao": 5, "chave": "doc-11111111"}


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode("ascii").rstrip("=")


def _cursor(dados: object) -> str:
    return _b64(json.dumps(dados, separators=(",", ":")).encode("utf-8"))


def _avancar_geracao(db: Path) -> None:
    """Simula um commit do indexador (``meta.geracao`` + 1), como na arquitetura 3.4."""
    with sqlite3.connect(db) as conexao:
        conexao.execute(
            "UPDATE meta SET valor = CAST(CAST(valor AS INTEGER) + 1 AS TEXT) "
            "WHERE chave = 'geracao'"
        )


class TestDecodificarCursor:
    """Validação campo a campo (gate G, G12)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor base64url JSON canônico")
    def test_cursor_codificado_e_base64url_sem_padding_e_json_canonico(self) -> None:
        from prometeu.graph.consultas import codificar_cursor

        cursor = codificar_cursor(consulta_sha256=_CONSULTA, geracao=5, chave="doc-11111111")

        assert not set(cursor) & set("=+/")
        bruto = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        assert bruto == json.dumps(_DADOS, sort_keys=True, separators=(",", ":")).encode()
        assert len(cursor.encode("ascii")) <= 512

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor validado campo a campo")
    def test_cursor_valido_devolve_os_campos(self) -> None:
        from prometeu.graph.consultas import decodificar_cursor

        resultado = decodificar_cursor(_cursor(_DADOS), _CONSULTA, geracao_atual=5)

        assert resultado == _DADOS

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor teto 512 bytes")
    def test_cursor_acima_de_512_bytes_e_QUERY_CURSOR_INVALID(self) -> None:
        from prometeu.graph.consultas import decodificar_cursor

        grande = _cursor({**_DADOS, "chave": "x" * 600})
        assert len(grande.encode("ascii")) > 512

        with pytest.raises(InputError) as caught:
            decodificar_cursor(grande, _CONSULTA, geracao_atual=5)
        assert caught.value.code == "QUERY_CURSOR_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor vínculo com a consulta")
    def test_cursor_de_outra_consulta_e_QUERY_CURSOR_INVALID(self) -> None:
        from prometeu.graph.consultas import decodificar_cursor

        with pytest.raises(InputError) as caught:
            decodificar_cursor(_cursor(_DADOS), "consulta-diferente", geracao_atual=5)
        assert caught.value.code == "QUERY_CURSOR_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor de geração antiga é STALE")
    def test_cursor_de_geracao_antiga_e_QUERY_CURSOR_STALE(self) -> None:
        from prometeu.graph.consultas import decodificar_cursor

        antigo = _cursor({**_DADOS, "geracao": 3})

        with pytest.raises(InputError) as caught:
            decodificar_cursor(antigo, _CONSULTA, geracao_atual=5)
        assert caught.value.code == "QUERY_CURSOR_STALE"

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor ilegível ou malformado")
    @pytest.mark.parametrize(
        "cursor",
        [
            "!!!invalid!!!",  # não é base64url
            "",
            _b64(b"not json"),
            _b64(b"\xff\xfe\x00"),  # não é UTF-8
            _b64(b"[1,2,3]"),  # JSON, mas não é objeto
            _cursor({"v": 1, "consulta": _CONSULTA}),  # faltam geracao e chave
            _cursor({**_DADOS, "extra": "campo desconhecido"}),
            _cursor({**_DADOS, "v": 2}),  # versão desconhecida
            _cursor({**_DADOS, "geracao": "5"}),  # tipo errado
            _cursor({**_DADOS, "geracao": True}),  # bool não é inteiro
            _cursor({**_DADOS, "chave": 7}),
        ],
        ids=[
            "nao_base64",
            "vazio",
            "nao_json",
            "nao_utf8",
            "nao_objeto",
            "campos_faltando",
            "campo_extra",
            "versao_2",
            "geracao_texto",
            "geracao_bool",
            "chave_numero",
        ],
    )
    def test_cursor_malformado_e_QUERY_CURSOR_INVALID(self, cursor: str) -> None:
        from prometeu.graph.consultas import decodificar_cursor

        with pytest.raises(InputError) as caught:
            decodificar_cursor(cursor, _CONSULTA, geracao_atual=5)
        assert caught.value.code == "QUERY_CURSOR_INVALID"


class TestCursorNaConsulta:
    """O cursor adulterado chega pela API pública de consulta (gate G, G12)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 buscar recusa cursor adulterado")
    def test_buscar_recusa_cursor_forjado_de_outra_consulta_e_obsoleto(
        self, tmp_path: Path
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_grafo(db, nos=30, titulo_extra="termo")
        consultas = ConsultasSQLite(db)
        pagina = consultas.buscar("termo", limite=5)
        cursor = pagina.proxima_pagina
        assert cursor is not None
        assert len(consultas.buscar("termo", limite=5, cursor=cursor).itens) == 5  # cursor bom

        with pytest.raises(InputError) as lixo:
            consultas.buscar("termo", cursor="!!!")
        with pytest.raises(InputError) as outra:
            consultas.buscar("outra consulta", cursor=cursor)
        _avancar_geracao(db)
        with pytest.raises(InputError) as obsoleto:
            consultas.buscar("termo", limite=5, cursor=cursor)

        assert lixo.value.code == "QUERY_CURSOR_INVALID"
        assert outra.value.code == "QUERY_CURSOR_INVALID"
        assert obsoleto.value.code == "QUERY_CURSOR_STALE"


class TestCursorMCP:
    """MCP (gate H): erro de cursor volta como ``isError`` com o ``codigo`` exato."""

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor inválido e obsoleto no MCP")
    def test_mcp_devolve_isError_com_codigo_do_cursor(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_grafo(db, nos=30, titulo_extra="termo")
        consultas = ConsultasSQLite(db)
        _, primeira = chamar_ferramenta(consultas, "buscar", {"consulta": "termo", "limite": 5})
        cursor = primeira["proxima_pagina"]
        assert cursor

        erro_lixo, corpo_lixo = chamar_ferramenta(
            consultas, "buscar", {"consulta": "termo", "cursor": "!!!"}
        )
        _avancar_geracao(db)
        erro_stale, corpo_stale = chamar_ferramenta(
            consultas, "buscar", {"consulta": "termo", "limite": 5, "cursor": cursor}
        )

        assert erro_lixo is True
        assert corpo_lixo["codigo"] == "QUERY_CURSOR_INVALID"
        assert erro_stale is True
        assert corpo_stale["codigo"] == "QUERY_CURSOR_STALE"
        assert corpo_lixo["mensagem"] and corpo_stale["mensagem"]


class TestCursorWeb:
    """Web (gate I): mesma validação, traduzida para HTTP 400 com o ``codigo`` exato."""

    @pytest.mark.xfail(strict=True, reason="gate I: I6 cursor inválido e obsoleto viram 400")
    def test_web_cursor_invalido_e_obsoleto_retornam_400_com_codigo(self, tmp_path: Path) -> None:
        bancos: list[Path] = []

        def semear(vault: Path) -> None:
            bancos.append(vault / ".prometeu" / "indice.sqlite")
            semear_grafo(bancos[0], nos=30, titulo_extra="termo")

        with servidor_web(tmp_path, preparar=semear) as servidor:
            primeira = requisitar(servidor, "GET", "/api/buscar?q=termo&limite=5")
            cursor = primeira.json()["proxima_pagina"]
            lixo = requisitar(servidor, "GET", "/api/buscar?q=termo&cursor=!!!")
            grande = requisitar(servidor, "GET", f"/api/buscar?q=termo&cursor={'A' * 600}")
            _avancar_geracao(bancos[0])
            obsoleto = requisitar(servidor, "GET", f"/api/buscar?q=termo&limite=5&cursor={cursor}")

        assert (lixo.status, lixo.json()["codigo"]) == (400, "QUERY_CURSOR_INVALID")
        assert (grande.status, grande.json()["codigo"]) == (400, "QUERY_CURSOR_INVALID")
        assert (obsoleto.status, obsoleto.json()["codigo"]) == (400, "QUERY_CURSOR_STALE")
