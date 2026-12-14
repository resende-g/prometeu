"""Testes de segurança T11: upload gigante ou lento.

413 antes de ler; 411 sem tamanho; leitura com teto real e prazo; uma ingestão por vez (429).

As recusas por tamanho e enquadramento são provadas por **HTTP real em socket cru**: o teste
envia só os cabeçalhos (nunca o corpo) e a resposta tem de chegar mesmo assim — se o servidor
tentasse ler o corpo antes de recusar, ficaria esperando e o teste falharia pelo prazo.

Nomes a confirmar na I7 (``prometeu.web.api``): ``validar_upload``, ``ler_corpo_upload``,
``IngestaoManager``, ``detectar_formato_upload``; a exceção carrega ``status`` e ``codigo``.
O estouro do prazo de leitura do corpo é 408 (``WEB_REQUEST_INVALID``); a arquitetura 3.6
não lista 408 — decisão a confirmar.
"""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import enviar_bruto, servidor_web, status_de
from tests.support.docx import paragraph, write_docx
from tests.support.epub import EpubChapter, write_epub
from tests.support.pdf import TextLine, write_pdf

_MIB = 1024 * 1024
_LIMITE = 50 * _MIB


def _import_web_api():
    from prometeu.web.api import (
        IngestaoManager,
        detectar_formato_upload,
        ler_corpo_upload,
        validar_upload,
    )

    return validar_upload, ler_corpo_upload, IngestaoManager, detectar_formato_upload


def _upload_bruto(servidor: Any, *cabecalhos: str, corpo: bytes = b"") -> bytes:
    """POST /api/upload em socket cru; ``cabecalhos`` são linhas extras (sem CRLF final)."""
    linhas = [
        "POST /api/upload HTTP/1.1",
        f"Host: {servidor.host}:{servidor.porta}",
        f"X-Prometeu-Token: {servidor.token}",
        "Content-Type: application/octet-stream",
        "X-Prometeu-Nome: doc.pdf",
        "Connection: close",
        *cabecalhos,
    ]
    return enviar_bruto(servidor, ("\r\n".join(linhas) + "\r\n\r\n").encode() + corpo, prazo_s=3)


def _corpo_json(resposta_bruta: bytes) -> dict[str, Any]:
    return json.loads(resposta_bruta.split(b"\r\n\r\n", 1)[1])


class TestWebUploadEnquadramentoHttp:
    """Web (gate I): 413, 411 e 400 decididos só pelos cabeçalhos (HTTP real)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I7 413 antes de ler corpo")
    @pytest.mark.parametrize("excesso", [1, 1024, 500 * _MIB], ids=["+1", "+1KiB", "500MiB"])
    def test_upload_acima_de_50mib_e_413_sem_enviar_o_corpo(
        self, tmp_path: Path, excesso: int
    ) -> None:
        with servidor_web(tmp_path) as servidor:
            resposta = _upload_bruto(servidor, f"Content-Length: {_LIMITE + excesso}")

        assert status_de(resposta) == 413  # chegou sem o servidor ter lido um byte do corpo
        assert _corpo_json(resposta)["codigo"] == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 411 sem Content-Length")
    def test_upload_sem_content_length_e_411(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            resposta = _upload_bruto(servidor)

        assert status_de(resposta) == 411
        assert _corpo_json(resposta)["codigo"] == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 Transfer-Encoding chunked é recusado (411)")
    def test_upload_chunked_e_411(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            resposta = _upload_bruto(
                servidor, "Transfer-Encoding: chunked", corpo=b"5\r\nhello\r\n0\r\n\r\n"
            )

        assert status_de(resposta) == 411
        assert _corpo_json(resposta)["codigo"] == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 enquadramento ambíguo é recusado (400)")
    @pytest.mark.parametrize(
        "cabecalhos",
        [
            ("Content-Length: 5", "Transfer-Encoding: chunked"),
            ("Transfer-Encoding: chunked", "Content-Length: 5"),
            ("Content-Length: 5", "Content-Length: 6"),
            ("Content-Length: -1",),
            ("Content-Length: abc",),
            ("Content-Length: 5, 5",),
            ("Content-Length: 0x10",),
        ],
        ids=["CL+TE", "TE+CL", "CL_duplicado", "negativo", "texto", "lista", "hexadecimal"],
    )
    def test_enquadramento_ambiguo_ou_invalido_e_400(
        self, tmp_path: Path, cabecalhos: tuple[str, ...]
    ) -> None:
        with servidor_web(tmp_path) as servidor:
            resposta = _upload_bruto(servidor, *cabecalhos, corpo=b"hello")

        assert status_de(resposta) == 400
        assert _corpo_json(resposta)["codigo"] == "WEB_REQUEST_INVALID"


class TestWebUploadLimites:
    """Web (gate I): limites de upload no módulo de API."""

    @pytest.mark.xfail(strict=True, reason="gate I: I7 413 acima de 50 MiB")
    def test_validar_upload_acima_de_50mib_levanta_413(self) -> None:
        validar_upload, _, _, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            validar_upload(
                headers={"Content-Type": "application/octet-stream"},
                content_length=_LIMITE + 1,
            )
        assert caught.value.status == 413
        assert caught.value.codigo == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 limite exato de 50 MiB passa na validação")
    def test_validar_upload_no_limite_exato_de_50mib_nao_recusa(self) -> None:
        validar_upload, _, _, _ = _import_web_api()
        # contrato: no limite exato não lança nem devolve valor; o 413 é só para > 50 MiB e
        # o teto real é reaplicado na leitura do corpo
        resultado = validar_upload(
            headers={"Content-Type": "application/octet-stream"},
            content_length=_LIMITE,
        )
        assert resultado is None

    @pytest.mark.xfail(strict=True, reason="gate I: I7 leitura com teto real e prazo")
    def test_leitura_do_corpo_para_no_teto_mesmo_com_fluxo_infinito(self) -> None:
        _, ler_corpo_upload, _, _ = _import_web_api()

        class FluxoInfinito:
            lidos = 0

            def read(self, size: int = -1) -> bytes:
                tamanho = 65536 if size < 0 else size
                self.lidos += tamanho
                return b"x" * tamanho

        fluxo = FluxoInfinito()
        with pytest.raises(Exception) as caught:
            ler_corpo_upload(fluxo, max_bytes=_LIMITE, timeout=5.0)

        assert caught.value.status == 413
        assert caught.value.codigo == "WEB_REQUEST_INVALID"
        assert fluxo.lidos <= _LIMITE + 2 * 65536  # parou logo depois do teto, sem ler tudo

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
        assert manager.iniciar("arquivo3.pdf")  # liberou: a próxima é aceita

    @pytest.mark.xfail(strict=True, reason="gate I: I7 prazo de leitura do corpo")
    def test_upload_lento_excede_prazo_e_e_recusado_logo(self) -> None:
        _, ler_corpo_upload, _, _ = _import_web_api()

        class FluxoLento:
            def read(self, size: int = -1) -> bytes:
                time.sleep(0.1)
                return b"x" * 1000

        inicio = time.monotonic()
        with pytest.raises(Exception) as caught:
            ler_corpo_upload(FluxoLento(), max_bytes=100_000, timeout=0.25)

        assert caught.value.status == 408
        assert caught.value.codigo == "WEB_REQUEST_INVALID"
        assert time.monotonic() - inicio < 2.0


def _bytes_pdf(pasta: Path) -> bytes:
    pdf = write_pdf(
        pasta / "a.pdf",
        [[TextLine("Título", 72, 770, 20), TextLine("Texto.", 72, 730)]],
        {"Title": "Obra"},
    )
    return pdf.read_bytes()


class TestWebUploadFormato:
    """Upload: formato verificado pelo conteúdo (bytes iniciais), nunca pela extensão."""

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato por conteúdo")
    def test_upload_pdf_real_e_reconhecido(self, tmp_path: Path) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        assert detectar_formato_upload(_bytes_pdf(tmp_path)) == "pdf"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato por conteúdo")
    def test_upload_epub_real_e_reconhecido(self, tmp_path: Path) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        epub = tmp_path / "a.epub"
        write_epub(epub, (EpubChapter("c1.xhtml", "<p>Texto.</p>"),))
        assert detectar_formato_upload(epub.read_bytes()) == "epub"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato por conteúdo")
    def test_upload_docx_real_e_reconhecido(self, tmp_path: Path) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        docx = tmp_path / "a.docx"
        write_docx(docx, paragraph("Texto."))
        assert detectar_formato_upload(docx.read_bytes()) == "docx"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 formato desconhecido é 415")
    @pytest.mark.parametrize(
        "conteudo",
        [b"nao e pdf nem zip", b"", b"MZ\x90\x00" + b"\x00" * 60, b"PK\x03\x04" + b"lixo" * 8],
        ids=["texto", "vazio", "executavel", "zip_truncado"],
    )
    def test_upload_formato_desconhecido_retorna_415(self, conteudo: bytes) -> None:
        _, _, _, detectar_formato_upload = _import_web_api()
        with pytest.raises(Exception) as caught:
            detectar_formato_upload(conteudo)
        assert caught.value.status == 415
        assert caught.value.codigo == "WEB_REQUEST_INVALID"
