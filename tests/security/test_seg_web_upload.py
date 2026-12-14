"""Testes de segurança T11: upload gigante ou lento.

413 antes de ler; 411 sem tamanho; leitura com teto real e prazo; uma ingestão por vez (429).
"""

import pytest


def _import_web_api():
    pytest.importorskip(
        "prometeu.web.api", reason="módulo prometeu.web.api não existe ainda (gate I)"
    )
    from prometeu.web.api import (
        IngestaoManager,
        detectar_formato_upload,
        ler_corpo_upload,
        validar_upload,
    )

    return validar_upload, ler_corpo_upload, IngestaoManager, detectar_formato_upload


class TestWebUploadLimites:
    """Web (gate I): limites de upload."""

    @pytest.mark.xfail(strict=True, reason="gate I: I7 413 antes de ler corpo")
    def test_upload_acima_de_50mib_retorna_413_antes_de_ler(self) -> None:
        validar_upload, _, _, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            validar_upload(
                headers={"Content-Type": "application/octet-stream"},
                content_length=51 * 1024 * 1024,  # 51 MiB
            )
        assert caught.value.status == 413
        assert caught.value.codigo == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=False, reason="gate I: I7 413 no limite exato de 50 MiB")
    def test_upload_exato_50mib_passa_validacao_inicial(self) -> None:
        validar_upload, _, _, _ = _import_web_api()
        # não deve lançar na validação inicial (o teto real é aplicado na leitura)
        validar_upload(
            headers={"Content-Type": "application/octet-stream"},
            content_length=50 * 1024 * 1024,
        )

    @pytest.mark.xfail(strict=True, reason="gate I: I7 leitura com teto real e prazo")
    def test_upload_leitura_respeita_teto_por_chunk(self) -> None:
        _, ler_corpo_upload, _, _ = _import_web_api()

        # corpo maior que o teto deve ser cortado/recusado durante leitura
        class FakeStream:
            def __init__(self):
                self.data = b"x" * (60 * 1024 * 1024)
                self.pos = 0

            def read(self, size: int = -1) -> bytes:
                if self.pos >= len(self.data):
                    return b""
                end = min(self.pos + size, len(self.data))
                chunk = self.data[self.pos : end]
                self.pos = end
                return chunk

        stream = FakeStream()
        with pytest.raises(Exception) as caught:
            ler_corpo_upload(stream, max_bytes=50 * 1024 * 1024, timeout=5.0)
        assert caught.value.status == 413
        assert caught.value.codigo == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 uma ingestão por vez (429)")
    def test_segunda_ingestao_concorrente_retorna_429(self) -> None:
        _, _, IngestaoManager, _ = _import_web_api()
        manager = IngestaoManager()
        id1 = manager.iniciar("arquivo1.pdf")
        with pytest.raises(Exception) as caught:
            manager.iniciar("arquivo2.pdf")
        assert caught.value.status == 429
        assert caught.value.codigo == "WEB_BUSY"
        manager.finalizar(id1)

    @pytest.mark.xfail(strict=True, reason="gate I: I7 prazo de leitura")
    def test_upload_lento_excede_prazo_retorna_erro(self) -> None:
        _, ler_corpo_upload, _, _ = _import_web_api()
        import time

        class SlowStream:
            def __init__(self):
                self.count = 0

            def read(self, size: int = -1) -> bytes:
                time.sleep(0.1)
                self.count += 1
                if self.count > 5:
                    return b""
                return b"x" * 1000

        stream = SlowStream()
        with pytest.raises(Exception) as caught:
            ler_corpo_upload(stream, max_bytes=100_000, timeout=0.1)
        assert caught.value.codigo in ("WEB_REQUEST_INVALID", "WORKER_TIMEOUT")


class TestWebUploadFormato:
    """Upload: formato verificado pelo conteúdo (magic bytes)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato por conteúdo")
    def test_upload_pdf_magic_bytes_valido(self) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        assert detectar_formato_upload(b"%PDF-1.4\n%...") == "pdf"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato por conteúdo")
    def test_upload_epub_mimetype_valido(self) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        # ZIP com mimetype application/epub+zip
        zip_data = b"PK\x03\x04" + b"mimetype" + b"application/epub+zip"
        assert detectar_formato_upload(zip_data) == "epub"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato por conteúdo")
    def test_upload_docx_word_document_xml_valido(self) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        # ZIP com word/document.xml
        zip_data = b"PK\x03\x04" + b"word/document.xml" + b"<w:document>"
        assert detectar_formato_upload(zip_data) == "docx"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato por conteúdo")
    def test_upload_formato_desconhecido_retorna_415(self) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        with pytest.raises(Exception) as caught:
            detectar_formato_upload(b"nao e pdf nem zip")
        assert caught.value.status == 415
        assert caught.value.codigo == "WEB_REQUEST_INVALID"
