"""Testes de segurança T12: XSS no Markdown exibido / CSP.

Renderização sem HTML bruto + sanitização no front; CSP estrita sem inline;
títulos como texto; links externos com rel="noopener noreferrer".
"""

from pathlib import Path

import pytest


def _import_web_api():
    pytest.importorskip(
        "prometeu.web.api", reason="módulo prometeu.web.api não existe ainda (gate I)"
    )
    from prometeu.web.api import sanitizar_links, sanitizar_para_frontend

    return sanitizar_para_frontend, sanitizar_links


def _import_web_server():
    pytest.importorskip(
        "prometeu.web.server", reason="módulo prometeu.web.server não existe ainda (gate I)"
    )
    from prometeu.web.server import ServidorWeb

    return ServidorWeb


class TestWebCSP:
    """Web (gate I): headers CSP e sanitização."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 CSP estrita em toda resposta")
    def test_todas_respostas_tem_csp_estrita(self) -> None:
        ServidorWeb = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        headers = servidor.cabecalhos_padrao()
        csp = headers.get("Content-Security-Policy", "")
        assert "default-src 'self'" in csp
        assert "object-src 'none'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "base-uri 'none'" in csp
        assert "form-action 'none'" in csp
        # sem 'unsafe-inline', sem 'unsafe-eval'

    @pytest.mark.xfail(strict=True, reason="gate I: I5 nosniff em toda resposta")
    def test_todas_respostas_tem_nosniff(self) -> None:
        ServidorWeb = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        headers = servidor.cabecalhos_padrao()
        assert headers.get("X-Content-Type-Options") == "nosniff"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 Referrer-Policy no-referrer")
    def test_todas_respostas_tem_referrer_policy_no_referrer(self) -> None:
        ServidorWeb = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        headers = servidor.cabecalhos_padrao()
        assert headers.get("Referrer-Policy") == "no-referrer"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 Cache-Control no-store em /api/*")
    def test_respostas_api_tem_cache_control_no_store(self) -> None:
        ServidorWeb = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        headers = servidor.cabecalhos_api()
        assert headers.get("Cache-Control") == "no-store"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 nenhum cabeçalho CORS")
    def test_nenhum_cabecalho_cors_presente(self) -> None:
        ServidorWeb = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        headers = servidor.cabecalhos_padrao()
        assert "Access-Control-Allow-Origin" not in headers
        assert "Access-Control-Allow-Methods" not in headers
        assert "Access-Control-Allow-Headers" not in headers


class TestWebSanitizacaoMarkdown:
    """Front-end (gate I): sanitização de Markdown hostil."""

    @pytest.mark.xfail(strict=True, reason="gate I: I9 HTML bruto desligado e sanitização")
    def test_titulo_com_script_escapado_no_frontend(self) -> None:
        sanitizar_para_frontend, _ = _import_web_api()
        resultado = sanitizar_para_frontend({"titulo": "<script>alert(1)</script>"})
        assert "<script>" not in resultado["titulo"]
        assert "&lt;script&gt;" in resultado["titulo"]

    @pytest.mark.xfail(strict=True, reason="gate I: I9 HTML bruto desligado e sanitização")
    def test_texto_com_onerror_escapado_no_frontend(self) -> None:
        sanitizar_para_frontend, _ = _import_web_api()
        resultado = sanitizar_para_frontend({"texto": "<img src=x onerror=alert(1)>"})
        assert "onerror=" not in resultado["texto"]
        assert "&lt;img" in resultado["texto"]

    @pytest.mark.xfail(strict=True, reason="gate I: I9 links externos com rel noopener noreferrer")
    def test_links_externos_tem_rel_noopener_noreferrer(self) -> None:
        _, sanitizar_links = _import_web_api()
        html = sanitizar_links('<a href="https://exemplo.com">link</a>')
        assert 'rel="noopener noreferrer"' in html
        assert 'target="_blank"' in html

    @pytest.mark.xfail(strict=False, reason="gate I: I9 links internos não têm target blank")
    def test_links_internos_nao_tem_target_blank(self) -> None:
        _, sanitizar_links = _import_web_api()
        html = sanitizar_links('<a href="/api/no/doc-123">interno</a>')
        assert "target=" not in html
        assert "rel=" not in html


class TestWebCSPWorker:
    """CSP para worker do ForceAtlas2 (gate I)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 worker-src a conferir com ForceAtlas2")
    def test_csp_inclui_worker_src_para_forceatlas2(self) -> None:
        ServidorWeb = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        headers = servidor.cabecalhos_padrao()
        csp = headers.get("Content-Security-Policy", "")
        # worker-src deve permitir 'self' ou blob: conforme decisão
        assert "worker-src" in csp


def _import_web_api():
    pytest.importorskip(
        "prometeu.web.api", reason="módulo prometeu.web.api não existe ainda (gate I)"
    )
    from prometeu.web.api import sanitizar_links, sanitizar_para_frontend

    return sanitizar_para_frontend, sanitizar_links


def _import_web_server():
    pytest.importorskip(
        "prometeu.web.server", reason="módulo prometeu.web.server não existe ainda (gate I)"
    )
    from prometeu.web.server import ServidorWeb

    return ServidorWeb
