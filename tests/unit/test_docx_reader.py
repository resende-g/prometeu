import hashlib
import json
import os
import zipfile

import pytest
from tests.support.docx import (
    DocxCell,
    drawing,
    footnote_ref,
    hyperlink,
    paragraph,
    paragraph_xml,
    run,
    table,
    write_docx,
    write_hostile_docx,
)

from prometeu import worker
from prometeu.conversion.docx_reader import DocxReader
from prometeu.document.contracts import (
    ConversionLimits,
    ExtractionError,
    UnsupportedDocumentError,
)
from prometeu.document.model import Heading, Image, ListBlock, Paragraph, Table

LIMITS = ConversionLimits(timeout_seconds=20)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _read(path, tmp_path, limits=LIMITS):
    return DocxReader(attachments_dir=tmp_path / "anexos").read(path, limits)


def _doc(tmp_path, body, **options):
    return _read(write_docx(tmp_path / "a.docx", body, **options), tmp_path).document


def _codes(result):
    return {d.code: d.count for d in result.diagnostics}


def test_reads_headings_lists_tables_links_footnotes_and_images(tmp_path):
    body = (
        paragraph("Capítulo 1", style="Heading1")
        + paragraph_xml(
            run("Texto ", bold=True)
            + run("com nota")
            + footnote_ref(1)
            + run(" e ")
            + hyperlink("um link", "rId10")
            + run(" fim.")
        )
        + paragraph("Seção", style="Heading2")
        + paragraph("um", num=(1, 0))
        + paragraph("dois", num=(1, 0))
        + paragraph("filho", num=(2, 1))
        + paragraph("depois", num=(1, 0))
        + table(
            [
                [DocxCell("Cab", colspan=2)],
                ["x", "y"],
            ]
        )
        + paragraph_xml(drawing("rIdMedia1", "Figura um"))
        + paragraph("Capítulo 2", style="Heading1")
        + paragraph("Fim.")
    )
    path = write_docx(
        tmp_path / "a.docx",
        body,
        numbering=True,
        footnotes={1: "Nota."},
        links={"rId10": "https://exemplo.org"},
        media={"image1.png": PNG},
    )
    result = _read(path, tmp_path)
    doc = result.document
    assert [c.heading.text for c in doc.chapters] == ["Capítulo 1", "Capítulo 2"]
    blocks = doc.chapters[0].blocks
    assert [type(b) for b in blocks] == [Paragraph, Heading, ListBlock, Table, Image]
    first = blocks[0]
    assert first.runs[0].bold and first.runs[0].text == "Texto "
    assert any(r.note is not None for r in first.runs)
    assert next(r for r in first.runs if r.link).link.href == "https://exemplo.org"
    assert blocks[1].level == 2
    lst = blocks[2]
    assert not lst.ordered and [i.runs[0].text for i in lst.items] == ["um", "dois", "depois"]
    assert lst.items[1].children[0].ordered
    assert lst.items[1].children[0].items[0].runs[0].text == "filho"
    assert blocks[3].rows[0][0].colspan == 2 and len(blocks[3].rows) == 2
    image = blocks[4]
    assert image.alt == "Figura um" and image.media_type == "image/png"
    assert image.sha256 == hashlib.sha256(PNG).hexdigest()
    assert (tmp_path / "anexos" / image.attachment).read_bytes() == PNG
    assert doc.footnotes[0].blocks[0].text == "Nota."
    assert doc.id == "docx-" + hashlib.sha256(path.read_bytes()).hexdigest()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert doc.metadata.identifier == f"urn:prometeu:sha256:{digest}"


def test_ids_are_stable_and_unique(tmp_path):
    body = paragraph("A", style="Heading1") + paragraph("x") + paragraph("y", num=(1, 0))
    path = write_docx(tmp_path / "a.docx", body, numbering=True)
    assert _read(path, tmp_path).document == _read(path, tmp_path).document


def test_content_before_the_first_heading_goes_to_an_untitled_chapter(tmp_path):
    doc = _doc(tmp_path, paragraph("Prefácio.") + paragraph("Um", style="Heading1"))
    assert doc.chapters[0].heading is None
    assert doc.chapters[0].blocks[0].text == "Prefácio."
    assert doc.chapters[1].heading.text == "Um"


def test_macros_are_ignored_with_a_warning_and_never_copied(tmp_path):
    path = write_docx(
        tmp_path / "m.docx",
        paragraph("Texto.") + paragraph_xml(drawing("rIdMedia1")),
        macros=True,
        media={"a.png": PNG},
    )
    result = _read(path, tmp_path)
    assert _codes(result)["DOCX_MACROS_IGNORED"] == 1
    assert result.document.chapters[0].blocks[0].text == "Texto."
    names = [p.name for p in (tmp_path / "anexos").iterdir()]
    assert names and not any(n.lower().startswith("vba") or "vba" in n.lower() for n in names)


@pytest.mark.parametrize(
    ("kind", "code", "error"),
    [
        ("ole_object", "DOCX_UNSUPPORTED_CONTENT", UnsupportedDocumentError),
        ("inline_ole", "DOCX_UNSUPPORTED_CONTENT", UnsupportedDocumentError),
        ("not_a_zip", "DOCX_MALFORMED", ExtractionError),
        ("encrypted_package", "DOCX_MALFORMED", ExtractionError),
        ("wrong_extension", "DOCX_MALFORMED", ExtractionError),
        ("wrong_content_type", "DOCX_MALFORMED", ExtractionError),
        ("no_document_xml", "DOCX_MALFORMED", ExtractionError),
        ("dtd", "XML_DTD_FORBIDDEN", ExtractionError),
        ("zip_bomb", "ZIP_LIMIT", ExtractionError),
        ("path_traversal", "ZIP_LIMIT", ExtractionError),
    ],
)
def test_hostile_docx_is_refused_with_stable_codes(tmp_path, kind, code, error):
    path = write_hostile_docx(tmp_path / "h.docx", kind)
    with pytest.raises(error) as caught:
        DocxReader(attachments_dir=tmp_path / "anexos").read(path, LIMITS)
    assert caught.value.code == code
    assert "word/" not in str(caught.value)
    assert not (tmp_path / "anexos").exists()


def test_heading_styles_by_name_and_outline_level(tmp_path):
    extra = (
        '<w:style w:type="paragraph" w:styleId="Tit1"><w:name w:val="Título 1"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Tit2"><w:name w:val="heading 2"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Meu"><w:name w:val="Meu estilo"/>'
        '<w:basedOn w:val="Tit2"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Nivel3"><w:name w:val="Nivel"/>'
        '<w:pPr><w:outlineLvl w:val="2"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading7x"><w:name w:val="Corpo"/>'
        '<w:pPr><w:outlineLvl w:val="9"/></w:pPr></w:style>'
    )
    body = (
        paragraph("Cap", style="Tit1")
        + paragraph("Herdado", style="Meu")
        + paragraph("Por estilo", style="Nivel3")
        + paragraph_xml(run("Por parágrafo"), outline=3)
        + paragraph("Nível de corpo", style="Heading7x")
        + paragraph("Inglês", style="Heading5")
    )
    doc = _doc(tmp_path, body, extra_styles=extra)
    assert doc.chapters[0].heading.text == "Cap"
    levels = [(b.text, b.level) for b in doc.chapters[0].blocks if isinstance(b, Heading)]
    assert levels == [("Herdado", 2), ("Por estilo", 3), ("Por parágrafo", 4), ("Inglês", 5)]
    assert isinstance(doc.chapters[0].blocks[3], Paragraph)


def test_title_style_becomes_the_document_title_and_not_a_chapter(tmp_path):
    body = paragraph("Meu Documento", style="Title") + paragraph("Corpo.")
    extra = '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/></w:style>'
    doc = _doc(tmp_path, body, extra_styles=extra)
    assert doc.metadata.title == "Meu Documento"
    assert doc.chapters[0].heading is None
    assert [b.text for b in doc.chapters[0].blocks] == ["Corpo."]


def test_metadata_falls_back_to_the_first_heading_then_untitled(tmp_path):
    assert _doc(tmp_path, paragraph("Abertura", style="Heading1")).metadata.title == "Abertura"
    assert _doc(tmp_path, paragraph("Só texto.")).metadata.title == "Sem título"
    assert _doc(tmp_path, paragraph("x")).metadata.language == "und"


def test_tracked_changes_keep_insertions_only_with_warning(tmp_path):
    body = (
        "<w:p>"
        + run("Antes ")
        + '<w:ins w:id="1" w:author="a">'
        + run("novo ")
        + "</w:ins>"
        + '<w:del w:id="2" w:author="a"><w:r><w:delText>velho</w:delText></w:r></w:del>'
        + run("depois")
        + "</w:p>"
    )
    path = write_docx(tmp_path / "a.docx", body)
    result = _read(path, tmp_path)
    assert result.document.chapters[0].blocks[0].text == "Antes novo depois"
    assert _codes(result)["DOCX_TRACKED_CHANGES"] == 2


def test_fields_sdt_text_boxes_hidden_text_and_tabs(tmp_path):
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    body = (
        "<w:p>"
        + run("A")
        + "<w:r><w:tab/></w:r>"
        + run("B")
        + "<w:r><w:br/></w:r>"
        + run("C ")
        + '<w:fldSimple w:instr="PAGE">'
        + run("7 ")
        + "</w:fldSimple>"
        + '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        + '<w:r><w:instrText xml:space="preserve"> SEGREDO-CAMPO </w:instrText></w:r>'
        + '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        + run("resultado ")
        + '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
        + "<w:r><w:rPr><w:vanish/></w:rPr><w:t>oculto</w:t></w:r>"
        + "</w:p>"
        + "<w:sdt><w:sdtPr/><w:sdtContent>"
        + paragraph("Dentro do controle.")
        + "</w:sdtContent></w:sdt>"
        + f'<w:p><w:r><mc:AlternateContent xmlns:mc="{mc}"><mc:Choice Requires="wps">'
        + "<w:drawing><wps:txbx xmlns:wps='x'><w:txbxContent>"
        + paragraph("Caixa de texto.")
        + "</w:txbxContent></wps:txbx></w:drawing></mc:Choice><mc:Fallback><w:pict>"
        + "<w:txbxContent>"
        + paragraph("Caixa de texto.")
        + "</w:txbxContent></w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>"
    )
    blocks = _doc(tmp_path, body).chapters[0].blocks
    texts = [b.text for b in blocks]
    assert texts[0] == "A B C 7 resultado"
    assert "Dentro do controle." in texts
    assert sum("Caixa de texto." in t for t in texts) == 1
    assert not any("SEGREDO" in t or "oculto" in t for t in texts)


def test_tables_with_vertical_merge_and_header_rows(tmp_path):
    rows = [
        ["H1", "H2"],
        [DocxCell("a", vmerge="restart"), "b"],
        [DocxCell("", vmerge="continue"), "c"],
    ]
    xml = table(rows).replace("<w:tr>", "<w:tr><w:trPr><w:tblHeader/></w:trPr>", 1)
    doc = _doc(tmp_path, xml)
    tbl = doc.chapters[0].blocks[0]
    assert tbl.header_rows == 1 and tbl.rows[0][0].header and not tbl.rows[1][0].header
    assert tbl.rows[1][0].rowspan == 2
    assert [c.runs[0].text for c in tbl.rows[2]] == ["c"]


def test_unsafe_links_are_dropped_with_a_warning_keeping_the_text(tmp_path):
    body = paragraph_xml(
        hyperlink("bom", "rId1") + hyperlink("mau", "rId2") + hyperlink("rel", "rId3")
    )
    path = write_docx(
        tmp_path / "a.docx",
        body,
        links={"rId1": "mailto:a@exemplo.org", "rId2": "javascript:alert(1)", "rId3": "x.docx"},
    )
    result = _read(path, tmp_path)
    runs = result.document.chapters[0].blocks[0].runs
    assert [r.link is not None for r in runs] == [True, False]
    assert runs[0].link.href == "mailto:a@exemplo.org"
    assert "".join(r.text for r in runs) == "bommaurel"
    assert _codes(result)["LINK_DROPPED"] == 2  # o esquema proibido e o destino relativo


def test_unsupported_or_mismatched_images_keep_the_alt_text_with_a_warning(tmp_path):
    body = paragraph_xml(drawing("rIdMedia1", "Falsa")) + paragraph_xml(
        drawing("rIdNada", "Ausente")
    )
    path = write_docx(tmp_path / "a.docx", body, media={"x.png": b"nao e png"})
    result = _read(path, tmp_path)
    texts = [b.text for b in result.document.chapters[0].blocks]
    assert texts == ["Falsa", "Ausente"]
    assert _codes(result)["IMAGE_UNSUPPORTED"] == 2


def test_too_many_images_are_refused(tmp_path):
    media = {f"i{n}.png": PNG + bytes([n % 256, n // 256]) for n in range(201)}
    body = "".join(paragraph_xml(drawing(f"rIdMedia{n}")) for n in range(1, 202))
    path = write_docx(tmp_path / "a.docx", body, media=media)
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "ZIP_LIMIT"


def test_character_limit_is_enforced(tmp_path):
    path = write_docx(tmp_path / "a.docx", paragraph("x" * 500))
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path, ConversionLimits(max_characters=100))
    assert caught.value.code == "XML_LIMIT"


def test_text_is_nfc_and_whitespace_collapsed(tmp_path):
    body = paragraph_xml(run("  café  ") + run("  duas   palavras ", bold=True))
    assert _doc(tmp_path, body).chapters[0].blocks[0].text == "café duas palavras"


def test_malformed_xml_part_is_docx_malformed_without_the_text(tmp_path):
    path = write_docx(tmp_path / "a.docx", paragraph("SEGREDO-123"))
    with zipfile.ZipFile(path) as source:
        entries = [(i, source.read(i)) for i in source.infolist()]
    with zipfile.ZipFile(path, "w") as target:
        for info, data in entries:
            target.writestr(info, data[:-12] if info.filename == "word/document.xml" else data)
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "DOCX_MALFORMED"
    assert "SEGREDO" not in str(caught.value)


def test_document_text_never_appears_in_error_messages(tmp_path):
    body = table([["SEGREDO-123"], ["a", "b"]])
    path = write_docx(tmp_path / "a.docx", body)
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "DOCX_MALFORMED"
    assert "SEGREDO" not in str(caught.value)


def test_worker_registers_docx_and_reads_from_a_descriptor(tmp_path):
    path = write_docx(
        tmp_path / "a.docx",
        paragraph("W", style="Heading1") + paragraph_xml(drawing("rIdMedia1", "F")),
        media={"f.png": PNG},
    )
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        request = {
            "format": "docx",
            "limits": {
                "max_input_bytes": 50 * 1024 * 1024,
                "max_pages": 500,
                "max_characters": 5_000_000,
                "max_output_bytes": 50 * 1024 * 1024,
                "timeout_seconds": 20.0,
                "memory_bytes": 1 << 30,
                "cpu_seconds": 20,
            },
            "attachments_dir": str(tmp_path / "anexos"),
        }
        result = worker.READERS["docx"](fd, request)
    finally:
        os.close(fd)
    assert result.document.chapters[0].heading.text == "W"
    assert json.dumps(worker.serialization.to_data(result.document))
    assert any((tmp_path / "anexos").iterdir())
