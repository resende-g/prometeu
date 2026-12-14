"""Testes de segurança T10: CSRF.

Cabeçalho próprio obrigatório (força preflight, sem CORS = recusado);
Origin diferente → 403; Content-Type diferente de application/octet-stream no upload → 415.
"""

from pathlib import Path

import pytest


def _import_web_api():
    pytest.importorskip(
        "prometeu.web.api", reason="módulo prometeu.web.api não existe ainda (gate I)"
    )
    from prometeu.web.api import validar_upload, verificar_csrf

    return verificar_csrf, validar_upload


def _import_web_server():
    pytest.importorskip(
        "prometeu.web.server", reason="módulo prometeu.web.server não existe ainda (gate I)"
    )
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

    @pytest.mark.xfail(strict=False, reason="gate I: I5/I11 header próprio + Origin bloqueia CSRF")
    def test_requisicao_api_origin_correto_header_proprio_passa(self) -> None:
        verificar_csrf, _ = _import_web_api()
        # não deve lançar
        verificar_csrf(
            headers={"X-Prometeu-Token": "token", "X-Prometeu-Request": "1"},
            origin="http://127.0.0.1:8080",
        )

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
        strict=False, reason="gate I: I7 upload Content-Type application/octet-stream"
    )
    def test_upload_content_type_octet_stream_passa(self) -> None:
        _, validar_upload = _import_web_api()
        # não deve lançar
        validar_upload(
            headers={"Content-Type": "application/octet-stream"},
            content_length=100,
        )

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


def _import_web_api():
    pytest.importorskip(
        "prometeu.web.api", reason="módulo prometeu.web.api não existe ainda (gate I)"
    )
    from prometeu.web.api import validar_upload, verificar_csrf

    return verificar_csrf, validar_upload


def _import_web_server():
    pytest.importorskip(
        "prometeu.web.server", reason="módulo prometeu.web.server não existe ainda (gate I)"
    )
    from prometeu.web.server import ServidorWeb

    return ServidorWeb
