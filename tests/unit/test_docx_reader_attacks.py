"""F10b: relações das notas, altChunk recusado e testes permanentes de ataque ao leitor DOCX."""

import pytest
from tests.support.docx import (
    alt_chunk,
    drawing,
    field,
    footnote_ref,
    hyperlink,
    nested_tables,
    paragraph,
    paragraph_xml,
    run,
    write_docx,
)

from prometeu.conversion import safe_zip
from prometeu.conversion.docx_reader import DocxReader
from prometeu.document.contracts import (
    ConversionLimits,
    ExtractionError,
    UnsupportedDocumentError,
)
from prometeu.document.model import Image, Paragraph

LIMITS = ConversionLimits(timeout_seconds=20)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _read(path, tmp_path):
    return DocxReader(attachments_dir=tmp_path / "anexos").read(path, LIMITS)


def _codes(result):
    return {d.code: d.count for d in result.diagnostics}


def _no_attachments(tmp_path):
    directory = tmp_path / "anexos"
    return not directory.exists() or list(directory.iterdir()) == []


def _links(blocks):
    return [r.link.href for b in blocks if isinstance(b, Paragraph) for r in b.runs if r.link]


# ---------- relações das notas ----------


def test_note_links_resolve_against_the_footnotes_relationships(tmp_path):
    body = paragraph_xml(hyperlink("doc", "rId5") + footnote_ref(1))
    note = paragraph_xml(run("ver ") + hyperlink("nota", "rId5"))
    path = write_docx(
        tmp_path / "a.docx",
        body,
        footnotes={1: note},
        links={"rId5": "https://documento.example/"},
        note_links={"rId5": "https://nota.example/"},
    )
    document = _read(path, tmp_path).document
    assert _links(document.chapters[0].blocks) == ["https://documento.example/"]
    assert _links(document.footnotes[0].blocks) == ["https://nota.example/"]


def test_a_note_link_does_not_fall_back_to_the_document_relationships(tmp_path):
    body = paragraph_xml(hyperlink("doc", "rId5") + footnote_ref(1))
    note = paragraph_xml(hyperlink("nota", "rId5"))
    path = write_docx(
        tmp_path / "a.docx",
        body,
        footnotes={1: note},
        links={"rId5": "https://documento.example/"},
    )
    document = _read(path, tmp_path).document
    assert _links(document.chapters[0].blocks) == ["https://documento.example/"]
    assert _links(document.footnotes[0].blocks) == []


def test_a_document_link_does_not_use_the_footnotes_relationships(tmp_path):
    body = paragraph_xml(hyperlink("doc", "rId7") + footnote_ref(1))
    path = write_docx(
        tmp_path / "a.docx",
        body,
        footnotes={1: "Nota."},
        note_links={"rId7": "https://nota.example/"},
    )
    assert _links(_read(path, tmp_path).document.chapters[0].blocks) == []


def test_note_relationships_obey_the_same_allow_list(tmp_path):
    body = paragraph_xml(footnote_ref(1))
    note = paragraph_xml(hyperlink("nota", "rId5"))
    path = write_docx(
        tmp_path / "a.docx",
        body,
        footnotes={1: note},
        note_links={"rId5": "javascript:alert(1)"},
    )
    result = _read(path, tmp_path)
    assert _links(result.document.footnotes[0].blocks) == []
    assert _codes(result)["LINK_DROPPED"] == 1


# ---------- altChunk ----------


def test_alt_chunk_element_in_the_body_is_refused(tmp_path):
    path = write_docx(tmp_path / "a.docx", paragraph("antes") + alt_chunk())
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "DOCX_UNSUPPORTED_CONTENT"


def test_alt_chunk_element_inside_a_table_cell_is_refused(tmp_path):
    body = f"<w:tbl><w:tr><w:tc>{paragraph('a')}{alt_chunk()}</w:tc></w:tr></w:tbl>"
    path = write_docx(tmp_path / "a.docx", body)
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "DOCX_UNSUPPORTED_CONTENT"


def test_alt_chunk_part_in_the_package_is_refused(tmp_path):
    path = write_docx(tmp_path / "a.docx", paragraph("texto"), alt_chunk_part=True)
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "DOCX_UNSUPPORTED_CONTENT"


# ---------- link descartado sem aviso ----------


@pytest.mark.parametrize(
    "target",
    [
        "relativo/pagina.html",
        "../outro.docx",
        "\\\\servidor\\compartilhamento\\arquivo.docx",
        "C:/Users/x/segredo.txt",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html;base64,AAAA",
    ],
)
def test_links_with_unsafe_or_relative_targets_are_dropped_with_a_warning(tmp_path, target):
    body = paragraph_xml(run("antes ") + hyperlink("clique", "rId9") + run(" depois"))
    path = write_docx(tmp_path / "a.docx", body, links={"rId9": target})
    result = _read(path, tmp_path)
    paragraph_ = result.document.chapters[0].blocks[0]
    assert [r.link for r in paragraph_.runs] == [None]
    assert "".join(r.text for r in paragraph_.runs) == "antes clique depois"
    assert _codes(result)["LINK_DROPPED"] == 1
    assert _no_attachments(tmp_path)


# ---------- ataques: alvos de imagem ----------

_BAD_IMAGE_TARGETS = [
    ("../fora.png", False),
    ("/etc/passwd.png", False),
    ("file:///etc/passwd.png", False),
    ("\\\\host\\share\\x.png", False),
    ("..%2f..%2ffora.png", False),
    ("C:/Windows/x.png", False),
    ("http://exemplo.org/x.png", True),
    ("file:///C:/segredo.png", True),
]


@pytest.mark.parametrize(("target", "external"), _BAD_IMAGE_TARGETS)
def test_hostile_image_targets_are_unsupported_and_write_nothing(tmp_path, target, external):
    path = write_docx(
        tmp_path / "a.docx",
        paragraph_xml(drawing("rIdX", "alt")),
        media={"real.png": PNG},
        extra_relations=[("rIdX", "image", target, external)],
    )
    result = _read(path, tmp_path)
    assert not any(isinstance(b, Image) for b in result.document.chapters[0].blocks)
    assert _codes(result)["IMAGE_UNSUPPORTED"] == 1
    assert _no_attachments(tmp_path)


# ---------- ataques: campos ----------


@pytest.mark.parametrize(
    "instruction",
    [
        'INCLUDETEXT "file:///etc/passwd"',
        'INCLUDEPICTURE "C:\\\\segredo.png"',
        'INCLUDETEXT "\\\\\\\\host\\\\share\\\\a.docx"',
    ],
)
def test_include_fields_keep_only_the_cached_text(tmp_path, instruction):
    body = paragraph_xml(run("antes ") + field(instruction, "resultado em cache") + run(" depois"))
    path = write_docx(tmp_path / "a.docx", body)
    result = _read(path, tmp_path)
    text = "".join(r.text for r in result.document.chapters[0].blocks[0].runs)
    assert text == "antes resultado em cache depois"
    assert "INCLUDE" not in text
    assert not result.diagnostics
    assert _no_attachments(tmp_path)


# ---------- ataques: ciclos ----------


def test_based_on_cycles_terminate(tmp_path):
    cycle = (
        '<w:style w:type="paragraph" w:styleId="A"><w:name w:val="a"/><w:basedOn w:val="A"/>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="B"><w:name w:val="b"/><w:basedOn w:val="C"/>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="C"><w:name w:val="c"/><w:basedOn w:val="D"/>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="D"><w:name w:val="d"/><w:basedOn w:val="B"/>'
        "</w:style>"
    )
    body = "".join(paragraph(f"texto {s}", style=s) for s in "ABCD")
    path = write_docx(tmp_path / "a.docx", body, extra_styles=cycle)
    blocks = _read(path, tmp_path).document.chapters[0].blocks
    assert len(blocks) == 4


def test_num_style_link_cycles_terminate(tmp_path):
    numbering = (
        '<w:abstractNum w:abstractNumId="7"><w:numStyleLink w:val="L1"/></w:abstractNum>'
        '<w:abstractNum w:abstractNumId="8"><w:numStyleLink w:val="L2"/></w:abstractNum>'
        '<w:num w:numId="7"><w:abstractNumId w:val="7"/></w:num>'
        '<w:num w:numId="8"><w:abstractNumId w:val="8"/></w:num>'
    )
    styles = (
        '<w:style w:type="numbering" w:styleId="L1"><w:name w:val="l1"/>'
        '<w:pPr><w:numPr><w:numId w:val="8"/></w:numPr></w:pPr></w:style>'
        '<w:style w:type="numbering" w:styleId="L2"><w:name w:val="l2"/>'
        '<w:pPr><w:numPr><w:numId w:val="7"/></w:numPr></w:pPr></w:style>'
    )
    body = paragraph("um", num=(7, 0)) + paragraph("dois", num=(8, 0)) + paragraph("fim")
    path = write_docx(
        tmp_path / "a.docx", body, numbering=True, extra_numbering=numbering, extra_styles=styles
    )
    assert _read(path, tmp_path).document.chapters[0].blocks


def test_self_referencing_abstract_num_terminates(tmp_path):
    numbering = (
        '<w:abstractNum w:abstractNumId="9"><w:numStyleLink w:val="L9"/></w:abstractNum>'
        '<w:num w:numId="9"><w:abstractNumId w:val="9"/></w:num>'
    )
    styles = (
        '<w:style w:type="numbering" w:styleId="L9"><w:name w:val="l9"/>'
        '<w:pPr><w:numPr><w:numId w:val="9"/></w:numPr></w:pPr></w:style>'
    )
    body = paragraph("item", num=(9, 0), style="L9")
    path = write_docx(
        tmp_path / "a.docx", body, numbering=True, extra_numbering=numbering, extra_styles=styles
    )
    _read(path, tmp_path)


# ---------- ataques: profundidade e macros ----------


def test_tables_nested_beyond_the_allowed_depth_are_refused(tmp_path):
    path = write_docx(tmp_path / "a.docx", nested_tables(200))
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "XML_LIMIT"


def test_the_macro_part_is_never_read(tmp_path, monkeypatch):
    path = write_docx(tmp_path / "a.docx", paragraph("texto"), macros=True)
    names: list[str] = []
    original = safe_zip.SafeZip.read

    def spy(self, name, *, max_bytes):
        names.append(name)
        return original(self, name, max_bytes=max_bytes)

    monkeypatch.setattr(safe_zip.SafeZip, "read", spy)
    result = _read(path, tmp_path)
    assert "DOCX_MACROS_IGNORED" in _codes(result)
    assert names  # o espião está ativo
    assert not any(name.lower().endswith("vbaproject.bin") for name in names)


def test_styles_xml_is_read_once(tmp_path, monkeypatch):
    path = write_docx(tmp_path / "a.docx", paragraph("texto"))
    names: list[str] = []
    original = safe_zip.SafeZip.read

    def spy(self, name, *, max_bytes):
        names.append(name)
        return original(self, name, max_bytes=max_bytes)

    monkeypatch.setattr(safe_zip.SafeZip, "read", spy)
    _read(path, tmp_path)
    assert names.count("word/styles.xml") == 1
