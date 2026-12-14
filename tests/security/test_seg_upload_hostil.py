"""Testes de segurança T3: ZIP/XML hostis por upload ou MCP.

Reusa fixtures existentes de `tests/support/` (archive.py, epub.py, docx.py).
Códigos esperados: ZIP_LIMIT, XML_DTD_FORBIDDEN, XML_MALFORMED, XML_LIMIT,
EPUB_MALFORMED, DOCX_MALFORMED.
"""

from pathlib import Path

import pytest
from tests.support import archive, docx, epub

from prometeu.conversion.safe_xml import parse_xml
from prometeu.conversion.safe_zip import SafeZip, ZipLimits
from prometeu.document.contracts import ExtractionError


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

    @pytest.mark.xfail(
        strict=True, reason="achado: SafeZip não detecta flag de criptografia definida via zipfile"
    )
    def test_bomba_zip_entrada_criptografada(self, tmp_path: Path) -> None:
        # cria ZIP com flag de criptografia
        import zipfile

        path = tmp_path / "enc.zip"
        with zipfile.ZipFile(path, "w") as zf:
            info = zipfile.ZipInfo("a.txt")
            info.flag_bits = 0x1  # encrypted
            zf.writestr(info, b"segredo")
        with pytest.raises(ExtractionError) as caught:
            with SafeZip(path, ZipLimits()) as z:
                z.names()
        assert caught.value.code == "ZIP_LIMIT"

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

    @pytest.mark.xfail(strict=True, reason="achado: DocxReader não rejeita macros VBA")
    def test_docx_com_macro_recusado(self, tmp_path: Path) -> None:
        path = docx.write_hostile_docx(tmp_path / "a.docx", "macro")
        from prometeu.conversion.docx_reader import DocxReader
        from prometeu.document.contracts import ConversionLimits

        reader = DocxReader()
        with pytest.raises(ExtractionError) as caught:
            reader.read(path, ConversionLimits())
        assert caught.value.code in {"DOCX_MALFORMED", "XML_DTD_FORBIDDEN"}


class TestUploadHostilMCPWeb:
    """Upload via MCP (gate H) e Web (gate I) depositam em _entrada/ e usam SafeZip/XML."""

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir MCP usa IngestPipeline")
    def test_mcp_ingerir_deposita_em_entrada_e_valida_zip(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import ingerir_arquivo

        from prometeu.vault.layout import VaultLayout

        vault = tmp_path / "vault"
        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        # arquivo ZIP hostil em _entrada/
        entrada = layout.entrada_path("bomba.zip")
        entrada.parent.mkdir(parents=True, exist_ok=True)
        archive.write_zip(entrada, [("../fora.txt", b"x")])

        with pytest.raises(ExtractionError) as caught:
            ingerir_arquivo("bomba.zip", vault)
        assert caught.value.code == "ZIP_LIMIT"

    @pytest.mark.xfail(strict=True, reason="gate I: I7 upload valida formato por conteúdo")
    def test_web_upload_recusa_zip_hostil_antes_de_ler(self, tmp_path: Path) -> None:
        from prometeu.web.api import validar_e_processar_upload

        vault = tmp_path / "vault"
        vault.mkdir()
        # cria bytes de ZIP hostil
        import io

        io.BytesIO()
        # write_zip para arquivo temporário e lê bytes
        temp_path = tmp_path / "temp.zip"
        archive.write_zip(temp_path, [("../fora.txt", b"x")])
        zip_hostil = temp_path.read_bytes()

        with pytest.raises(ExtractionError) as caught:
            validar_e_processar_upload(zip_hostil, "bomba.zip", vault)
        assert caught.value.code == "ZIP_LIMIT"
