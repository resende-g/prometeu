"""Testes de segurança T14: nenhum acesso à rede.

Fixture que substitui socket.connect, socket.create_connection e socket.getaddrinfo
por erro (exceto 127.0.0.1 onde o teste web precisar) e roda ingestão + index/consultas.
"""

import socket
from contextlib import contextmanager
from pathlib import Path

import pytest

from prometeu.application.ingest import ConversionLimits, IngestPipeline, IngestRequest
from prometeu.vault.layout import VaultLayout


@contextmanager
def sem_rede(except_loopback: bool = False):
    """Substitui funções de rede por erro, exceto 127.0.0.1 se permitido."""
    original_connect = socket.socket.connect
    original_create_connection = socket.create_connection
    original_getaddrinfo = socket.getaddrinfo

    def blocking_connect(self, address):
        host, _port = address[0], address[1]
        if except_loopback and host in ("127.0.0.1", "::1", "localhost"):
            return original_connect(self, address)
        raise OSError("Acesso à rede bloqueado pelo teste de segurança")

    def blocking_create_connection(address, *args, **kwargs):
        host = address[0]
        if except_loopback and host in ("127.0.0.1", "::1", "localhost"):
            return original_create_connection(address, *args, **kwargs)
        raise OSError("Acesso à rede bloqueado pelo teste de segurança")

    def blocking_getaddrinfo(host, port, *args, **kwargs):
        if except_loopback and host in ("127.0.0.1", "::1", "localhost"):
            return original_getaddrinfo(host, port, *args, **kwargs)
        raise OSError("Acesso à rede bloqueado pelo teste de segurança")

    socket.socket.connect = blocking_connect
    socket.create_connection = blocking_create_connection
    socket.getaddrinfo = blocking_getaddrinfo
    try:
        yield
    finally:
        socket.socket.connect = original_connect
        socket.create_connection = original_create_connection
        socket.getaddrinfo = original_getaddrinfo


class TestSemRedeIngestao:
    """Ingestão não acessa a rede (já vale hoje)."""

    def test_ingestao_pdf_local_sem_rede_funciona(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        pdf = entrada / "doc.pdf"
        pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")

        with sem_rede():
            request = IngestRequest(
                inputs=(pdf,),
                vault=vault,
                limits=ConversionLimits(),
                force=False,
            )
            pipeline = IngestPipeline()
            result = pipeline.run(request)
            # pode falhar por PDF inválido, mas não por rede
            assert result.files[0].code != "NETWORK_ERROR"

    def test_ingestao_epub_local_sem_rede_funciona(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        from tests.support.epub import EpubChapter, write_epub

        epub_path = entrada / "livro.epub"
        write_epub(epub_path, (EpubChapter("c1.xhtml", "<p>Texto.</p>"),))

        with sem_rede():
            request = IngestRequest(
                inputs=(epub_path,),
                vault=vault,
                limits=ConversionLimits(),
                force=False,
            )
            pipeline = IngestPipeline()
            result = pipeline.run(request)
            assert result.files[0].code != "NETWORK_ERROR"

    def test_ingestao_docx_local_sem_rede_funciona(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        from tests.support.docx import paragraph, write_docx

        docx_path = entrada / "doc.docx"
        write_docx(docx_path, paragraph("Texto."))

        with sem_rede():
            request = IngestRequest(
                inputs=(docx_path,),
                vault=vault,
                limits=ConversionLimits(),
                force=False,
            )
            pipeline = IngestPipeline()
            result = pipeline.run(request)
            assert result.files[0].code != "NETWORK_ERROR"


class TestSemRedeIndexador:
    """Indexador (gate G) não acessa a rede."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 indexador sem rede")
    def test_indexador_varredura_sem_rede(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: A\n---\n# A\n"
        )

        with sem_rede():
            avisos = indexar_vault(vault)
            # não deve ter erros de rede
            codigos = [a.codigo for a in avisos]
            assert "NETWORK_ERROR" not in codigos

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas sem rede")
    def test_consultas_sem_rede(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.store import criar_esquema

        db = tmp_path / "indice.sqlite"
        criar_esquema(db)
        consultas = ConsultasSQLite(db)

        with sem_rede():
            resultado = consultas.buscar("termo", limite=10)
            assert isinstance(resultado.itens, tuple)


class TestSemRedeMCP:
    """MCP (gate H) não acessa a rede."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2/H8 MCP stdio sem rede")
    def test_mcp_servidor_stdio_sem_rede(self, tmp_path: Path) -> None:
        from prometeu.mcp.server import iniciar_servidor_stdio

        with sem_rede():
            # servidor MCP usa stdio, não rede
            servidor = iniciar_servidor_stdio(vault=tmp_path / "vault")
            assert servidor is not None


class TestSemRedeWeb:
    """Web (gate I) só aceita 127.0.0.1 (teste com except_loopback)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 web bind 127.0.0.1")
    def test_web_servidor_so_loopback(self, tmp_path: Path) -> None:
        from prometeu.web.server import ServidorWeb

        with sem_rede(except_loopback=True):
            servidor = ServidorWeb(porta=0, vault=tmp_path / "vault")
            assert servidor.host == "127.0.0.1"
            # tenta conectar localmente
            import http.client

            conn = http.client.HTTPConnection("127.0.0.1", servidor.porta, timeout=1)
            conn.request("GET", "/api/config")
            resp = conn.getresponse()
            assert resp.status in (200, 401)  # 401 sem token é ok


class TestSemRedeURLsEmDocumentos:
    """URLs encontradas em documentos nunca são acessadas."""

    def test_urls_em_documento_nao_sao_acessadas_durante_ingestao(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        from tests.support.epub import EpubChapter, write_epub

        epub_path = entrada / "com_url.epub"
        write_epub(
            epub_path,
            (EpubChapter("c1.xhtml", '<p>Veja <a href="http://exemplo.com">link</a></p>'),),
        )

        with sem_rede():
            request = IngestRequest(
                inputs=(epub_path,),
                vault=vault,
                limits=ConversionLimits(),
                force=False,
            )
            pipeline = IngestPipeline()
            result = pipeline.run(request)
            # ingestão deve completar sem tentar acessar a URL
            assert result.files[0].status.name in ("INGESTED", "UNCHANGED", "FAILED")
            assert result.files[0].code != "NETWORK_ERROR"

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas não acessam URLs")
    def test_urls_no_indice_nao_sao_acessadas_durante_consulta(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.store import criar_esquema

        db = tmp_path / "indice.sqlite"
        criar_esquema(db)
        consultas = ConsultasSQLite(db)
        # insere nota com URL
        consultas.inserir_nota_com_url("doc-1", "http://exemplo.com/pagina")

        with sem_rede():
            resultado = consultas.buscar("exemplo", limite=10)
            assert isinstance(resultado.itens, tuple)


class TestPlaywrightFalhaRequisicaoExterna:
    """Playwright (gate I) falha com qualquer requisição fora de 127.0.0.1."""

    @pytest.mark.xfail(strict=True, reason="gate I: I12 Playwright bloqueia rede externa")
    def test_playwright_bloqueia_requisicao_externa(self, tmp_path: Path) -> None:
        # este teste seria executado no Vitest/Playwright, não aqui
        # documentamos a expectativa
        from prometeu.web.server import ServidorWeb

        with sem_rede(except_loopback=True):
            servidor = ServidorWeb(porta=0, vault=tmp_path / "vault")
            # em teste real Playwright, qualquer fetch para fora de 127.0.0.1 falharia
            assert servidor.host == "127.0.0.1"
