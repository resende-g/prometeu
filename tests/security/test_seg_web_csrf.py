"""Testes de segurança T10: CSRF.

Cabeçalho próprio obrigatório (força preflight, sem CORS = recusado);
Origin diferente → 403; Content-Type diferente de application/octet-stream no upload → 415.
"""

from pathlib import Path

import pytest
from seg_apoio import requisitar, servidor_web


def _import_web_api():
    from prometeu.web.api import validar_upload, verificar_csrf

    return verificar_csrf, validar_upload


def _import_web_server():
    from prometeu.web.server import ServidorWeb

    return ServidorWeb


class TestWebCSRF:
    """Web (gate I): proteção CSRF via header próprio + Origin."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I11 header próprio + Origin bloqueia CSRF")
    def test_requisicao_api_sem_header_proprio_retorna_403(self) -> None:
        verificar_csrf, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_csrf(headers={}, origin="http://127.0.0.1:8080")
        assert caught.value.status == 403
        assert caught.value.codigo == "WEB_ORIGIN_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I11 header próprio + Origin bloqueia CSRF")
    def test_requisicao_api_com_origin_diferente_retorna_403(self) -> None:
        verificar_csrf, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_csrf(
                headers={"X-Prometeu-Token": "token"},
                origin="http://evil.com",
            )
        assert caught.value.status == 403
        assert caught.value.codigo == "WEB_ORIGIN_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I11 header próprio + Origin bloqueia CSRF")
    def test_requisicao_api_origin_correto_header_proprio_passa(self) -> None:
        verificar_csrf, _ = _import_web_api()
        # contrato: origem e cabeçalho próprio corretos não lançam e não devolvem valor
        resultado = verificar_csrf(
            headers={"X-Prometeu-Token": "token", "X-Prometeu-Request": "1"},
            origin="http://127.0.0.1:8080",
        )
        assert resultado is None

    @pytest.mark.xfail(strict=True, reason="gate I: I5 sem CORS configurado")
    def test_servidor_nao_envia_cabecalho_cors(self) -> None:
        ServidorWeb = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        # http.server não envia CORS por padrão
        # verifica que não há middleware CORS configurado
        assert not hasattr(servidor, "cors_origins")


class TestWebUploadCSRF:
    """Upload: Content-Type deve ser application/octet-stream."""

    @pytest.mark.xfail(
        strict=True, reason="gate I: I7 upload Content-Type application/octet-stream"
    )
    def test_upload_sem_content_type_retorna_415(self) -> None:
        _, validar_upload = _import_web_api()
        with pytest.raises(Exception) as caught:
            validar_upload(headers={}, content_length=100)
        assert caught.value.status == 415
        assert caught.value.codigo == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(
        strict=True, reason="gate I: I7 upload Content-Type application/octet-stream"
    )
    def test_upload_content_type_multipart_retorna_415(self) -> None:
        _, validar_upload = _import_web_api()
        with pytest.raises(Exception) as caught:
            validar_upload(
                headers={"Content-Type": "multipart/form-data; boundary=xyz"},
                content_length=100,
            )
        assert caught.value.status == 415
        assert caught.value.codigo == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(
        strict=True, reason="gate I: I7 upload Content-Type application/octet-stream"
    )
    def test_upload_content_type_octet_stream_passa(self) -> None:
        _, validar_upload = _import_web_api()
        # contrato: Content-Type e Content-Length corretos não lançam e não devolvem valor
        resultado = validar_upload(
            headers={"Content-Type": "application/octet-stream"},
            content_length=100,
        )
        assert resultado is None

    @pytest.mark.xfail(strict=True, reason="gate I: I7 upload sem Content-Length retorna 411")
    def test_upload_sem_content_length_retorna_411(self) -> None:
        _, validar_upload = _import_web_api()
        with pytest.raises(Exception) as caught:
            validar_upload(
                headers={"Content-Type": "application/octet-stream"},
                content_length=None,
            )
        assert caught.value.status == 411
        assert caught.value.codigo == "WEB_REQUEST_INVALID"


class TestWebCSRFEmHttp:
    """``Origin`` de outra origem é 403 ``WEB_ORIGIN_INVALID`` (HTTP real)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I11 Origin diferente vira 403 em HTTP")
    @pytest.mark.parametrize(
        "origem",
        ["http://evil.example", "http://localhost:80", "null", "https://127.0.0.1", "file://"],
        ids=["outro_dominio", "localhost", "null", "https", "file"],
    )
    def test_origin_de_outra_origem_e_403(self, tmp_path: Path, origem: str) -> None:
        with servidor_web(tmp_path) as servidor:
            propria = f"http://127.0.0.1:{servidor.porta}"
            recusada = requisitar(servidor, "GET", "/api/config", cabecalhos={"Origin": origem})
            aceita = requisitar(servidor, "GET", "/api/config", cabecalhos={"Origin": propria})
            sem_origin = requisitar(servidor, "GET", "/api/config")

        assert recusada.status == 403
        assert recusada.json()["codigo"] == "WEB_ORIGIN_INVALID"
        assert aceita.status == 200
        assert sem_origin.status == 200  # cliente que não é navegador não envia Origin

    @pytest.mark.xfail(strict=True, reason="gate I: I7 upload com Content-Type errado é 415")
    @pytest.mark.parametrize(
        "tipo",
        ["multipart/form-data; boundary=x", "application/x-www-form-urlencoded", "text/plain"],
        ids=["multipart", "formulario", "texto"],
    )
    def test_upload_com_content_type_de_formulario_e_415_sem_ler_o_corpo(
        self, tmp_path: Path, tipo: str
    ) -> None:
        with servidor_web(tmp_path) as servidor:
            resposta = requisitar(
                servidor,
                "POST",
                "/api/upload",
                cabecalhos={"Content-Type": tipo, "X-Prometeu-Nome": "a.pdf"},
                corpo=b"%PDF-1.4",
            )

        assert resposta.status == 415
        assert resposta.json()["codigo"] == "WEB_REQUEST_INVALID"
