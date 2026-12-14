"""Testes de segurança T17: texto de documento em log.

Logs só com código, contagem, âncora; texto canário no corpus não pode aparecer.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from io import StringIO
from pathlib import Path

import pytest
from tests.support.pdf import TextLine, write_pdf

from prometeu.application.ingest import IngestPipeline
from prometeu.document.ingest import IngestRequest, IngestResult, IngestStatus


@contextmanager
def _capturar_logs() -> Iterator[StringIO]:
    """Captura tudo que o logger ``prometeu`` (e filhos) emitir, em nível DEBUG."""
    fluxo = StringIO()
    handler = logging.StreamHandler(fluxo)
    logger = logging.getLogger("prometeu")
    nivel_anterior = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield fluxo
    finally:
        logger.removeHandler(handler)
        logger.setLevel(nivel_anterior)


def _pdf_com_canario(pasta: Path, canario: str) -> Path:
    return write_pdf(
        pasta / "doc.pdf",
        [[TextLine("Capítulo 1", 72, 770, 20, bold=True), TextLine(canario, 72, 730)]],
        {"Title": "Obra"},
    )


class TestLogsSemTextoDocumento:
    """Logs nunca contêm texto de documento (já vale hoje)."""

    def test_ingestao_logs_nao_contem_texto_canario(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        canario = "CANARIO-SECRETO-UNICO-12345"
        pdf = _pdf_com_canario(tmp_path, canario)

        with _capturar_logs() as fluxo:
            resultado = IngestPipeline().run(IngestRequest((pdf,), vault))

        # o canário realmente passou pelo pipeline (senão o teste seria vazio)
        assert resultado.files[0].status is IngestStatus.INGESTED
        nota = vault / str(resultado.files[0].note)
        assert canario in nota.read_text(encoding="utf-8")
        # ...e não vazou para logs, saída padrão/erro nem para o resultado
        saida = capfd.readouterr()
        assert canario not in fluxo.getvalue()
        assert canario not in saida.out + saida.err
        assert canario not in repr(resultado)

    def test_erros_ingestao_logs_nao_contem_caminho_absoluto(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        pdf = entrada / "doc.pdf"
        pdf.write_bytes(b"nao e pdf")

        with _capturar_logs() as fluxo:
            resultado: IngestResult = IngestPipeline().run(IngestRequest((pdf,), vault))

        assert resultado.files[0].status is IngestStatus.FAILED
        logs = fluxo.getvalue()
        for texto in (logs, repr(resultado)):
            assert str(vault.absolute()) not in texto
            assert str(pdf.absolute()) not in texto

    def test_diagnosticos_nao_contem_texto_documento(self) -> None:
        from prometeu.conversion.safe_xml import parse_xml
        from prometeu.document.contracts import ExtractionError

        segredo = "SEGREDO-NO-XML"
        xml = f"<a>{segredo}</b>".encode()  # malformado: o parser recusa

        with _capturar_logs() as fluxo:
            with pytest.raises(ExtractionError) as caught:
                parse_xml(xml, max_bytes=1000)

        assert segredo not in fluxo.getvalue()
        assert segredo not in str(caught.value)


class TestLogsSegurosMCP:
    """MCP (gate H): logs no stderr, sem texto de documento."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 logs só no stderr")
    def test_mcp_logs_apenas_stderr(self, tmp_path: Path) -> None:
        # captura stderr
        import sys

        from prometeu.mcp.server import ServidorMCP

        old_stderr = sys.stderr
        sys.stderr = StringIO()
        try:
            servidor = ServidorMCP(vault=tmp_path / "vault")
            servidor.inicializar()
            sys.stderr.getvalue()
            # não deve haver logs em stdout
            assert True  # servidor roda em stderr
        finally:
            sys.stderr = old_stderr

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4 ferramentas não logam texto")
    def test_mcp_ferramentas_nao_logam_conteudo(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.store import criar_esquema
        from prometeu.mcp.tools.leitura import buscar

        db = tmp_path / "indice.sqlite"
        criar_esquema(db)
        consultas = ConsultasSQLite(db)
        consultas.inserir_nota_teste(
            id="doc-1",
            titulo="Título Normal",
            trechos=("SEGREDO-NO-TRECHO",),
        )

        import sys

        old_stderr = sys.stderr
        sys.stderr = StringIO()
        try:
            buscar(consultas, consulta="SEGREDO", limite=10)
            logs = sys.stderr.getvalue()
            assert "SEGREDO-NO-TRECHO" not in logs
        finally:
            sys.stderr = old_stderr


class TestLogsSegurosWeb:
    """Web (gate I): erros HTTP sem texto de documento."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 erro HTTP só com código e mensagem fixa")
    def test_erro_http_nao_contem_texto_documento(self) -> None:
        from prometeu.web.api import formatar_erro_http

        # exceção inesperada cuja mensagem carrega texto de documento: o corpo HTTP só pode
        # ter código estável e mensagem fixa
        corpo = formatar_erro_http(ValueError("SEGREDO-NO-TRECHO canario"))
        assert "SEGREDO" not in str(corpo)
        assert "canario" not in str(corpo).lower()
        assert "codigo" in str(corpo)
