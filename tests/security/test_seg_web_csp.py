"""Testes de segurança T12: XSS no Markdown exibido / CSP.

Renderização sem HTML bruto + sanitização no front; CSP estrita sem inline; títulos como
texto; links externos com ``rel="noopener noreferrer"`` (estes dois últimos são do Vitest e
do Playwright do front, com o corpus ``tests/fixtures/xss/``).

Aqui o servidor é exercitado por **HTTP real** (``http.client`` contra ``ServidorWeb`` em porta
livre) e os cabeçalhos são lidos da resposta, em respostas de sucesso e de erro.

CSP (arquitetura 3.6): ``default-src 'self'``, ``object-src 'none'``, ``frame-ancestors 'none'``,
``base-uri 'none'``, ``form-action 'none'``; nunca ``'unsafe-inline'``, ``'unsafe-eval'`` nem
curinga. O ``worker-src`` do ForceAtlas2 fica em aberto até a I9 (``'self'``, que é o preferido,
ou ``blob:``); o teste só exige que não seja ``*``.
"""

from pathlib import Path
from typing import Any

import pytest
from seg_apoio import Resposta, escrever_nota_documento, requisitar, servidor_web

_CSP_EXATA = {
    "default-src": ["'self'"],
    "object-src": ["'none'"],
    "frame-ancestors": ["'none'"],
    "base-uri": ["'none'"],
    "form-action": ["'none'"],
}
_PROIBIDOS = ("'unsafe-inline'", "'unsafe-eval'", "'unsafe-hashes'", "*", "http:", "https:")


def _diretivas(resposta: Resposta) -> dict[str, list[str]]:
    csp = resposta.cabecalhos.get("content-security-policy", "")
    diretivas: dict[str, list[str]] = {}
    for parte in csp.split(";"):
        itens = parte.split()
        if itens:
            diretivas[itens[0]] = itens[1:]
    return diretivas


def _respostas_de_varios_tipos(servidor: Any) -> dict[str, Resposta]:
    """Sucesso estático, sucesso de API e erros 401, 404, 405 e 421."""
    return {
        "estatico_200": requisitar(servidor, "GET", "/", token=False),
        "api_200": requisitar(servidor, "GET", "/api/config"),
        "api_401": requisitar(servidor, "GET", "/api/config", token=False),
        "api_404": requisitar(servidor, "GET", "/api/rota-inexistente"),
        "api_405": requisitar(servidor, "DELETE", "/api/config"),
        "host_421": requisitar(
            servidor, "GET", "/api/config", cabecalhos={"Host": "evil.example:80"}
        ),
    }


class TestWebCSP:
    """Web (gate I): cabeçalhos de segurança em toda resposta (HTTP real)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 CSP estrita em toda resposta")
    def test_toda_resposta_tem_a_csp_exata_da_arquitetura(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            respostas = _respostas_de_varios_tipos(servidor)

        assert {r.status for r in respostas.values()} >= {200, 401, 404, 405, 421}
        for nome, resposta in respostas.items():
            diretivas = _diretivas(resposta)
            for diretiva, valores in _CSP_EXATA.items():
                assert diretivas.get(diretiva) == valores, f"{nome}: {diretiva}"
            csp = resposta.cabecalhos["content-security-policy"]
            for proibido in _PROIBIDOS:
                assert proibido not in csp.split(), f"{nome}: {proibido} na CSP"
        assert len({r.cabecalhos["content-security-policy"] for r in respostas.values()}) == 1

    @pytest.mark.xfail(strict=True, reason="gate I: I5 worker-src nunca é curinga")
    def test_worker_src_do_forceatlas2_nao_e_curinga(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            resposta = requisitar(servidor, "GET", "/", token=False)

        worker = _diretivas(resposta).get("worker-src")
        assert worker is not None, "worker-src deve ser declarado (decisão da I9: 'self' ou blob:)"
        assert set(worker) <= {"'self'", "blob:"}
        assert "*" not in worker

    @pytest.mark.xfail(strict=True, reason="gate I: I5 nosniff e Referrer-Policy em toda resposta")
    def test_toda_resposta_tem_nosniff_e_referrer_policy_no_referrer(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            respostas = _respostas_de_varios_tipos(servidor)

        for nome, resposta in respostas.items():
            assert resposta.cabecalhos.get("x-content-type-options") == "nosniff", nome
            assert resposta.cabecalhos.get("referrer-policy") == "no-referrer", nome

    @pytest.mark.xfail(strict=True, reason="gate I: I5 Cache-Control no-store em /api/*")
    def test_respostas_da_api_tem_cache_control_no_store(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            respostas = _respostas_de_varios_tipos(servidor)

        for nome in ("api_200", "api_401", "api_404", "api_405"):
            assert respostas[nome].cabecalhos.get("cache-control") == "no-store", nome

    @pytest.mark.xfail(strict=True, reason="gate I: I5 nenhum cabeçalho CORS")
    def test_nenhuma_resposta_tem_cabecalho_cors_nem_para_preflight(self, tmp_path: Path) -> None:
        origem = {"Origin": "http://evil.example"}
        with servidor_web(tmp_path) as servidor:
            respostas = list(_respostas_de_varios_tipos(servidor).values())
            respostas.append(requisitar(servidor, "OPTIONS", "/api/config", cabecalhos=origem))
            respostas.append(requisitar(servidor, "GET", "/api/config", cabecalhos=origem))

        for resposta in respostas:
            cors = [nome for nome in resposta.cabecalhos if nome.startswith("access-control-")]
            assert cors == []

    @pytest.mark.xfail(strict=True, reason="gate I: I9 conteúdo do vault sai como JSON, não HTML")
    def test_titulo_hostil_sai_em_json_com_nosniff(self, tmp_path: Path) -> None:
        def hostil(vault: Path) -> None:
            escrever_nota_documento(
                vault, "doc-33333333", "<script>alert(1)</script>", "<img src=x onerror=alert(1)>"
            )

        with servidor_web(tmp_path, preparar=hostil, indexar=True) as servidor:
            resposta = requisitar(servidor, "GET", "/api/no/doc-33333333")

        assert resposta.status == 200
        assert resposta.cabecalhos["content-type"].startswith("application/json")
        assert resposta.cabecalhos["x-content-type-options"] == "nosniff"
        assert "html" not in resposta.cabecalhos["content-type"]
        assert resposta.json()["no"]["id"] == "doc-33333333"  # JSON válido, não HTML


def _import_web_api():
    from prometeu.web.api import sanitizar_links, sanitizar_para_frontend

    return sanitizar_para_frontend, sanitizar_links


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

    @pytest.mark.xfail(strict=True, reason="gate I: I9 links internos não têm target blank")
    def test_links_internos_nao_tem_target_blank(self) -> None:
        _, sanitizar_links = _import_web_api()
        html = sanitizar_links('<a href="/api/no/doc-123">interno</a>')
        # o link é preservado (não removido) e não ganha target/rel de link externo
        assert 'href="/api/no/doc-123"' in html
        assert "interno</a>" in html
        assert "target=" not in html
        assert "rel=" not in html
