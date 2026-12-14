"""Testes de segurança T20: cursor adulterado.

Base64 + JSON validado campo a campo, teto de 512 bytes, vínculo com a consulta.
"""

import base64
import json
import sys
from unittest.mock import MagicMock

import pytest

# Mock para testes antes da implementação
sys.modules.setdefault("prometeu.mcp.tools.paginas", MagicMock())
sys.modules.setdefault("prometeu.web.api", MagicMock())
sys.modules.setdefault("prometeu.graph.consultas", MagicMock())


class TestCursorMCP:
    """MCP (gate H): cursor opaco validado."""

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor validado campo a campo")
    def test_cursor_base64url_json_canonico_valido(self) -> None:
        from prometeu.mcp.tools.paginas import decodificar_cursor

        cursor_data = {"v": 1, "consulta": "abc123", "geracao": 5, "chave": "doc-11111111"}
        cursor = (
            base64.urlsafe_b64encode(json.dumps(cursor_data, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )

        resultado = decodificar_cursor(cursor, "abc123", geracao_atual=5)
        assert resultado == cursor_data

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor teto 512 bytes")
    def test_cursor_acima_512_bytes_recusado(self) -> None:
        from prometeu.mcp.tools.paginas import decodificar_cursor

        cursor_data = {"v": 1, "consulta": "a" * 1000, "geracao": 5, "chave": "x"}
        cursor = (
            base64.urlsafe_b64encode(json.dumps(cursor_data, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )

        with pytest.raises(ValueError) as caught:
            decodificar_cursor(cursor, "a" * 1000, geracao_atual=5)
        assert "512" in str(caught.value) or "tamanho" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor vínculo com consulta")
    def test_cursor_consulta_diferente_recusado_QUERY_CURSOR_INVALID(self) -> None:
        from prometeu.mcp.tools.paginas import decodificar_cursor

        cursor_data = {"v": 1, "consulta": "consulta-original", "geracao": 5, "chave": "doc-1"}
        cursor = (
            base64.urlsafe_b64encode(json.dumps(cursor_data, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )

        with pytest.raises(ValueError) as caught:
            decodificar_cursor(cursor, "consulta-diferente", geracao_atual=5)
        assert "consulta" in str(caught.value).lower() or "QUERY_CURSOR_INVALID" in str(
            caught.value
        )

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor geração stale")
    def test_cursor_geracao_antiga_recusado_QUERY_CURSOR_STALE(self) -> None:
        from prometeu.mcp.tools.paginas import decodificar_cursor

        cursor_data = {"v": 1, "consulta": "abc123", "geracao": 3, "chave": "doc-1"}
        cursor = (
            base64.urlsafe_b64encode(json.dumps(cursor_data, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )

        with pytest.raises(ValueError) as caught:
            decodificar_cursor(cursor, "abc123", geracao_atual=5)
        assert (
            "geração" in str(caught.value).lower()
            or "stale" in str(caught.value).lower()
            or "QUERY_CURSOR_STALE" in str(caught.value)
        )

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor JSON inválido")
    def test_cursor_json_invalido_recusado(self) -> None:
        from prometeu.mcp.tools.paginas import decodificar_cursor

        cursor = base64.urlsafe_b64encode(b"not json").decode().rstrip("=")

        with pytest.raises(ValueError) as caught:
            decodificar_cursor(cursor, "abc", geracao_atual=1)
        assert "json" in str(caught.value).lower() or "inválido" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor base64 inválido")
    def test_cursor_base64_invalido_recusado(self) -> None:
        from prometeu.mcp.tools.paginas import decodificar_cursor

        with pytest.raises(ValueError) as caught:
            decodificar_cursor("!!!invalid!!!", "abc", geracao_atual=1)
        assert "base64" in str(caught.value).lower() or "inválido" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4/H5 cursor campos obrigatórios")
    def test_cursor_campo_faltando_recusado(self) -> None:
        from prometeu.mcp.tools.paginas import decodificar_cursor

        cursor_data = {"v": 1, "consulta": "abc"}  # faltando geracao e chave
        cursor = (
            base64.urlsafe_b64encode(json.dumps(cursor_data, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )

        with pytest.raises(ValueError) as caught:
            decodificar_cursor(cursor, "abc", geracao_atual=1)
        assert "campo" in str(caught.value).lower() or "obrigatório" in str(caught.value).lower()


class TestCursorWeb:
    """Web (gate I): cursor validado igual ao MCP."""

    @pytest.mark.xfail(strict=True, reason="gate I: I6 cursor validado igual MCP")
    def test_web_cursor_mesma_validacao_mcp(self) -> None:
        from prometeu.web.api import decodificar_cursor_web

        cursor_data = {"v": 1, "consulta": "abc123", "geracao": 5, "chave": "doc-11111111"}
        cursor = (
            base64.urlsafe_b64encode(json.dumps(cursor_data, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )

        resultado = decodificar_cursor_web(cursor, "abc123", geracao_atual=5)
        assert resultado == cursor_data

    @pytest.mark.xfail(strict=True, reason="gate I: I6 cursor teto 512 bytes")
    def test_web_cursor_acima_512_bytes_recusado(self) -> None:
        from prometeu.web.api import decodificar_cursor_web

        cursor_data = {"v": 1, "consulta": "a" * 1000, "geracao": 5, "chave": "x"}
        cursor = (
            base64.urlsafe_b64encode(json.dumps(cursor_data, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )

        with pytest.raises(ValueError) as caught:
            decodificar_cursor_web(cursor, "a" * 1000, geracao_atual=5)
        assert "512" in str(caught.value) or "tamanho" in str(caught.value).lower()


class TestCursorEstrutura:
    """Estrutura do cursor (gate G/H/I)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor base64url JSON canônico")
    def test_cursor_usa_base64url_sem_padding(self) -> None:
        from prometeu.graph.consultas import codificar_cursor

        cursor = codificar_cursor(
            consulta_sha256="abc123",
            geracao=5,
            chave="doc-11111111",
        )

        # deve ser base64url sem padding
        assert "=" not in cursor
        assert "+" not in cursor
        assert "/" not in cursor
        # deve decodificar
        decoded = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        data = json.loads(decoded)
        assert data["v"] == 1
        assert data["consulta"] == "abc123"
        assert data["geracao"] == 5
        assert data["chave"] == "doc-11111111"

    @pytest.mark.xfail(strict=True, reason="gate G: G12 cursor versão para evolução futura")
    def test_cursor_tem_versao_para_evolucao(self) -> None:
        from prometeu.graph.consultas import codificar_cursor, decodificar_cursor

        cursor = codificar_cursor(
            consulta_sha256="abc123",
            geracao=5,
            chave="doc-11111111",
        )
        data = decodificar_cursor(cursor, "abc123", geracao_atual=5)
        assert data["v"] == 1  # versão atual


def decodificar_cursor(cursor: str, consulta_sha256: str, geracao_atual: int) -> dict:
    """Helper para testes que ainda não têm o módulo."""
    padding = "=" * (-len(cursor) % 4)
    decoded = base64.urlsafe_b64decode(cursor + padding)
    data = json.loads(decoded)
    if data.get("v") != 1:
        raise ValueError("Versão de cursor não suportada")
    if data.get("consulta") != consulta_sha256:
        raise ValueError("QUERY_CURSOR_INVALID: consulta divergente")
    if data.get("geracao") != geracao_atual:
        raise ValueError("QUERY_CURSOR_STALE: geração do cursor difere")
    return data
