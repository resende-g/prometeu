"""Testes de segurança T3: ZIP/XML hostis por upload ou MCP.

Reusa fixtures existentes de `tests/support/` (archive.py, epub.py, docx.py).
Códigos esperados: ZIP_LIMIT, XML_DTD_FORBIDDEN, XML_MALFORMED, XML_LIMIT,
EPUB_MALFORMED, DOCX_MALFORMED.
"""

import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import conversar_mcp, encerrar, requisitar, servidor_web, vault_sintetico
from tests.support import archive, docx, epub

from prometeu.application.ingest import IngestPipeline
from prometeu.conversion.safe_xml import parse_xml
from prometeu.conversion.safe_zip import SafeZip, ZipLimits
from prometeu.document.contracts import ExtractionError
from prometeu.document.ingest import IngestRequest, IngestStatus
from prometeu.vault.layout import VaultLayout


class TestZipHostilJaValeHoje:
    """SafeZip já recusa ZIPs hostis (gate F)."""

    def test_bomba_zip_entrada_com_traversal(self, tmp_path: Path) -> None:
        path = archive.write_zip(tmp_path / "a.zip", [("../fora.txt", b"x")])
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.read("../fora.txt", max_bytes=10)
        assert caught.value.code == "ZIP_LIMIT"

    def test_bomba_zip_nome_com_backslash(self, tmp_path: Path) -> None:
        path = archive.write_zip(tmp_path / "a.zip", [("a\\b.txt", b"x")])
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.read("a\\b.txt", max_bytes=10)
        assert caught.value.code == "ZIP_LIMIT"

    def test_bomba_zip_nome_com_nul(self, tmp_path: Path) -> None:
        path = archive.write_zip(tmp_path / "a.zip", [("a\x00b.txt", b"x")])
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.read("a\x00b.txt", max_bytes=10)
        assert caught.value.code == "ZIP_LIMIT"

    def test_bomba_zip_nome_reservado_windows(self, tmp_path: Path) -> None:
        path = archive.write_zip(tmp_path / "a.zip", [("CON.txt", b"x")])
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.read("CON.txt", max_bytes=10)
        assert caught.value.code == "ZIP_LIMIT"

    def test_bomba_zip_duplicado_case_insensitive(self, tmp_path: Path) -> None:
        path = archive.write_zip(tmp_path / "a.zip", [("A.txt", b"1"), ("a.txt", b"2")])
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.names()
        assert caught.value.code == "ZIP_LIMIT"

    def test_bomba_zip_ratio_compressao(self, tmp_path: Path) -> None:
        path = archive.write_zip(tmp_path / "a.zip", [("b.bin", b"\0" * (5 * 1024 * 1024))])
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits(max_ratio=100)) as z:
                z.read("b.bin", max_bytes=10_000_000)
        assert caught.value.code == "ZIP_LIMIT"

    # ZIP criptografado (bit 0 das flags): coberto por
    # tests/unit/test_safe_zip.py::test_encrypted_entries_are_refused. O `zipfile` zera
    # `flag_bits` ao gravar; por isso o bit só pode ser ligado nos bytes dos cabeçalhos.

    def test_bomba_zip_symlink_entry(self, tmp_path: Path) -> None:
        import stat
        import zipfile

        path = tmp_path / "s.zip"
        with zipfile.ZipFile(path, "w") as zf:
            info = zipfile.ZipInfo("link")
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, b"/etc/passwd")
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.names()
        assert caught.value.code == "ZIP_LIMIT"

    def test_bomba_zip_unicode_path_extra_divergente(self, tmp_path: Path) -> None:
        # usa write_zip com extra field personalizado via archive.write_zip não suporta
        # então cria manualmente
        import struct
        import zipfile
        import zlib

        path = tmp_path / "u.zip"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("b.txt", b"x")
            info = zipfile.ZipInfo("c.txt")
            payload = struct.pack("<BL", 1, zlib.crc32(b"b.txt")) + b"a.txt"
            info.extra = struct.pack("<HH", 0x7075, len(payload)) + payload
            zf.writestr(info, b"x")
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.names()
        assert caught.value.code == "ZIP_LIMIT"
        assert "nome divergente" in str(caught.value)

    def test_bomba_zip_limite_entradas(self, tmp_path: Path) -> None:
        entries = [(f"{i}.txt", b"x") for i in range(5)]
        path = archive.write_zip(tmp_path / "a.zip", entries)
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits(max_entries=4)) as z:
                z.names()
        assert caught.value.code == "ZIP_LIMIT"


class TestXmlHostilJaValeHoje:
    """safe_xml.parse_xml já recusa XMLs hostis (gate F)."""

    @pytest.mark.parametrize(
        "xml",
        [
            b'<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>',
            b'<!DOCTYPE a SYSTEM "http://exemplo.invalido/a.dtd"><a/>',
            (
                b'<?xml version="1.0"?>'
                b'<!DOCTYPE lolz [<!ENTITY a "aa"><!ENTITY b "&a;&a;">]>'
                b"<lolz>&b;</lolz>"
            ),
            b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>',
        ],
    )
    def test_xml_com_dtd_ou_entidade_externa_e_recusado(self, xml: bytes) -> None:
        with pytest.raises(ExtractionError) as caught:
            parse_xml(xml, max_bytes=10_000)
        assert caught.value.code == "XML_DTD_FORBIDDEN"

    @pytest.mark.parametrize(
        "xml",
        [
            b'<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>',
            b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>',
            b'<!DOCTYPE a [<!NOTATION n SYSTEM "x">]><a/>',
            b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "x.dtd"><a>&nbsp;</a>',
        ],
    )
    def test_entidades_e_subset_interno_recusados_mesmo_com_plain_doctype(self, xml: bytes) -> None:
        with pytest.raises(ExtractionError) as caught:
            parse_xml(xml, max_bytes=10_000, allow_plain_doctype=True)
        assert caught.value.code == "XML_DTD_FORBIDDEN"

    def test_xml_stylesheet_pi_recusada(self) -> None:
        with pytest.raises(ExtractionError) as caught:
            parse_xml(b'<?xml-stylesheet href="x.xsl"?><a/>', max_bytes=1000)
        assert caught.value.code == "XML_DTD_FORBIDDEN"

    def test_xml_limite_bytes(self) -> None:
        with pytest.raises(ExtractionError) as caught:
            parse_xml(b"<a>" + b"x" * 100 + b"</a>", max_bytes=10)
        assert caught.value.code == "XML_LIMIT"

    def test_xml_limite_profundidade(self) -> None:
        with pytest.raises(ExtractionError) as caught:
            parse_xml(b"<a>" * 200 + b"</a>" * 200, max_bytes=100_000, max_depth=64)
        assert caught.value.code == "XML_LIMIT"

    def test_xml_limite_nos(self) -> None:
        with pytest.raises(ExtractionError) as caught:
            parse_xml(b"<a>" + b"<b/>" * 10 + b"</a>", max_bytes=1000, max_nodes=5)
        assert caught.value.code == "XML_LIMIT"

    def test_xml_malformado(self) -> None:
        with pytest.raises(ExtractionError) as caught:
            parse_xml(b"<a><b></a>", max_bytes=1000)
        assert caught.value.code == "XML_MALFORMED"

    def test_xml_mensagem_nunca_carrega_texto_do_documento(self) -> None:
        segredo = "SEGREDO-DO-DOCUMENTO"
        for xml in (
            f"<a><{segredo}></a>".encode(),
            f'<!DOCTYPE {segredo} [<!ENTITY e "x">]><a/>'.encode(),
            f"<?xml-stylesheet href='{segredo}'?><a/>".encode(),
        ):
            with pytest.raises(ExtractionError) as caught:
                parse_xml(xml, max_bytes=1000)
            assert segredo not in str(caught.value)


class TestEpubHostil:
    """Leitor EPUB nativo (gate F) recusa EPUBs hostis."""

    def test_epub_com_dtd_externo_recusado(self, tmp_path: Path) -> None:
        path = epub.write_hostile_epub(tmp_path / "a.epub", "dtd")
        from prometeu.conversion.epub_reader import EpubReader
        from prometeu.document.contracts import ConversionLimits

        reader = EpubReader()
        with pytest.raises(ExtractionError) as caught:
            reader.read(path, ConversionLimits())
        assert caught.value.code in {"XML_DTD_FORBIDDEN", "EPUB_MALFORMED"}

    def test_epub_com_entidade_externa_recusado(self, tmp_path: Path) -> None:
        path = epub.write_hostile_epub(tmp_path / "a.epub", "external_entity")
        from prometeu.conversion.epub_reader import EpubReader
        from prometeu.document.contracts import ConversionLimits

        reader = EpubReader()
        with pytest.raises(ExtractionError) as caught:
            reader.read(path, ConversionLimits())
        assert caught.value.code in {"XML_DTD_FORBIDDEN", "EPUB_MALFORMED"}

    def test_epub_zip_bomba_recusado_pelo_safezip(self, tmp_path: Path) -> None:
        path = epub.write_hostile_epub(tmp_path / "a.epub", "zip_bomb")
        from prometeu.conversion.epub_reader import EpubReader
        from prometeu.document.contracts import ConversionLimits

        reader = EpubReader()
        with pytest.raises(ExtractionError) as caught:
            reader.read(path, ConversionLimits())
        assert caught.value.code == "ZIP_LIMIT"


class TestDocxHostil:
    """Leitor DOCX nativo (gate F) recusa DOCXs hostis."""

    def test_docx_zip_bomba_recusado_pelo_safezip(self, tmp_path: Path) -> None:
        path = docx.write_hostile_docx(tmp_path / "a.docx", "zip_bomb")
        from prometeu.conversion.docx_reader import DocxReader
        from prometeu.document.contracts import ConversionLimits

        reader = DocxReader()
        with pytest.raises(ExtractionError) as caught:
            reader.read(path, ConversionLimits())
        assert caught.value.code == "ZIP_LIMIT"

    # Macro em DOCX: por decisão de design é ignorada com o aviso DOCX_MACROS_IGNORED e nunca
    # copiada; coberto por tests/unit/test_docx_reader.py::
    # test_macros_are_ignored_with_a_warning_and_never_copied e por
    # tests/unit/test_docx_reader_attacks.py::test_the_macro_part_is_never_read.


class TestPipelineRecusaZipCruEEmbrulhoHostil:
    """O pipeline de ingestão (gate F) é o que MCP e web reutilizam: contratos que já valem."""

    def test_zip_cru_nao_e_formato_aceito(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        zip_limpo = archive.write_zip(tmp_path / "pacote.zip", [("a.txt", b"x")])

        arquivo = IngestPipeline().run(IngestRequest((zip_limpo,), vault)).files[0]

        assert arquivo.status is IngestStatus.FAILED
        assert arquivo.code == "INPUT_FORMAT_UNKNOWN"  # recusa por formato, não por ZIP_LIMIT

    @pytest.mark.parametrize(
        ("nome", "gerar"),
        [
            ("bomba.epub", lambda p: epub.write_hostile_epub(p, "zip_bomb")),
            ("bomba.docx", lambda p: docx.write_hostile_docx(p, "zip_bomb")),
            ("dtd.epub", lambda p: epub.write_hostile_epub(p, "dtd")),
        ],
    )
    def test_epub_e_docx_hostis_falham_sem_escrever_nada(
        self, tmp_path: Path, nome: str, gerar: Callable[[Path], Path]
    ) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        hostil = gerar(tmp_path / nome)

        arquivo = IngestPipeline().run(IngestRequest((hostil,), vault)).files[0]

        assert arquivo.status is IngestStatus.FAILED
        assert arquivo.code in {"ZIP_LIMIT", "XML_DTD_FORBIDDEN", "EPUB_MALFORMED"}
        assert not (tmp_path / "fora.txt").exists() and not (tmp_path / "evil.txt").exists()
        assert not list((vault / "prometeu" / "documentos").glob("*.md"))


def _aguardar_ingestao(servidor: Any, id_: str, prazo_s: float = 30.0) -> dict[str, Any]:
    fim = time.monotonic() + prazo_s
    while time.monotonic() < fim:
        resposta = requisitar(servidor, "GET", f"/api/ingestoes/{id_}")
        estado = resposta.json()
        if estado["estado"] in ("concluida", "falhou"):
            return estado
        time.sleep(0.1)
    raise AssertionError(f"a ingestão {id_} não terminou em {prazo_s} s")


class TestUploadHostilMCPWeb:
    """Upload via MCP (gate H) e Web (gate I): depositam em ``_entrada/`` e usam o pipeline.

    ZIP hostil entra como EPUB/DOCX hostil (os geradores de ``tests/support``): um ``.zip`` cru
    nunca é formato aceito e é recusado por formato (MCP: ``INPUT_FORMAT_UNKNOWN``; web: 415).
    """

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir MCP usa IngestPipeline")
    def test_mcp_ingerir_epub_hostil_falha_com_ZIP_LIMIT_e_nao_escreve_nota(
        self, tmp_path: Path
    ) -> None:
        vault = vault_sintetico(tmp_path)
        epub.write_hostile_epub(VaultLayout(vault).entrada_path("bomba.epub"), "zip_bomb")
        proc = subprocess.Popen(
            [sys.executable, "-m", "prometeu", "mcp", "serve", "--vault", str(vault)]
            + ["--permitir-ingestao"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            respostas = conversar_mcp(
                proc,
                [("tools/call", {"name": "ingerir", "arguments": {"nome": "bomba.epub"}})],
                prazo_s=30.0,
            )
        finally:
            encerrar(proc)

        corpo = json.loads(respostas[1]["result"]["content"][0]["text"])
        assert corpo["codigo"] == "ZIP_LIMIT"
        assert corpo.get("nota") is None
        notas = [p.name for p in (vault / "prometeu" / "documentos").glob("*.md")]
        assert notas == ["doc-11111111.md"]  # só a nota-sentinela do vault sintético

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir MCP recusa .zip cru por formato")
    def test_mcp_ingerir_zip_cru_e_recusado_por_formato(self, tmp_path: Path) -> None:
        vault = vault_sintetico(tmp_path)
        archive.write_zip(VaultLayout(vault).entrada_path("pacote.zip"), [("a.txt", b"x")])
        proc = subprocess.Popen(
            [sys.executable, "-m", "prometeu", "mcp", "serve", "--vault", str(vault)]
            + ["--permitir-ingestao"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            respostas = conversar_mcp(
                proc,
                [("tools/call", {"name": "ingerir", "arguments": {"nome": "pacote.zip"}})],
                prazo_s=30.0,
            )
        finally:
            encerrar(proc)

        corpo = json.loads(respostas[1]["result"]["content"][0]["text"])
        assert corpo["codigo"] == "INPUT_FORMAT_UNKNOWN"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 upload de EPUB hostil falha com ZIP_LIMIT")
    def test_web_upload_epub_hostil_e_aceito_para_ingestao_e_falha_com_ZIP_LIMIT(
        self, tmp_path: Path
    ) -> None:
        bomba = epub.write_hostile_epub(tmp_path / "bomba.epub", "zip_bomb").read_bytes()
        cabecalhos = {"Content-Type": "application/octet-stream", "X-Prometeu-Nome": "bomba.epub"}

        with servidor_web(tmp_path) as servidor:
            envio = requisitar(servidor, "POST", "/api/upload", cabecalhos=cabecalhos, corpo=bomba)
            assert envio.status == 202
            estado = _aguardar_ingestao(servidor, envio.json()["id"])

        assert estado["estado"] == "falhou"
        assert estado["codigo"] == "ZIP_LIMIT"
        assert estado.get("nota") is None

    @pytest.mark.xfail(strict=True, reason="gate I: I7 upload recusa .zip cru com 415")
    def test_web_upload_zip_cru_e_415_por_formato(self, tmp_path: Path) -> None:
        zip_cru = archive.write_zip(tmp_path / "pacote.zip", [("a.txt", b"x")]).read_bytes()
        cabecalhos = {"Content-Type": "application/octet-stream", "X-Prometeu-Nome": "pacote.zip"}

        with servidor_web(tmp_path) as servidor:
            resposta = requisitar(
                servidor, "POST", "/api/upload", cabecalhos=cabecalhos, corpo=zip_cru
            )

        assert resposta.status == 415
        assert resposta.json()["codigo"] == "WEB_REQUEST_INVALID"
