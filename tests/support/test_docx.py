import zipfile
from xml.etree import ElementTree

import pytest

from prometeu.conversion.safe_xml import parse_xml
from prometeu.conversion.safe_zip import SafeZip, ZipLimits
from prometeu.document.contracts import ExtractionError
from tests.support.docx import (
    W_NS,
    DocxCell,
    footnote_ref,
    hyperlink,
    paragraph,
    paragraph_xml,
    run,
    table,
    write_docx,
    write_hostile_docx,
)

W = {"w": W_NS}
XML_SUFFIXES = (".xml", ".rels")


def _well_formed(path):
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.endswith(XML_SUFFIXES):
                ElementTree.fromstring(z.read(name))
        return z.namelist()


def test_minimal_docx_has_the_required_parts_and_well_formed_xml(tmp_path):
    path = write_docx(tmp_path / "a.docx", paragraph("Olá"))
    names = _well_formed(path)
    assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= set(names)
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    assert root.findtext(".//w:t", namespaces=W) == "Olá"


def test_generation_is_deterministic(tmp_path):
    body = paragraph("x") + table([["a", "b"]])
    a = write_docx(tmp_path / "a.docx", body, numbering=True).read_bytes()
    b = write_docx(tmp_path / "b.docx", body, numbering=True).read_bytes()
    assert a == b


def test_paragraph_styles_runs_and_numbering(tmp_path):
    body = (
        paragraph("Título", style="Heading1")
        + paragraph("Item", num=(1, 0))
        + paragraph("Passo", num=(2, 0))
        + paragraph("Forte", bold=True, italic=True)
        + paragraph_xml(run("a & b <c>"))
    )
    path = write_docx(tmp_path / "a.docx", body, numbering=True)
    _well_formed(path)
    with zipfile.ZipFile(path) as z:
        doc = ElementTree.fromstring(z.read("word/document.xml"))
        styles = z.read("word/styles.xml").decode()
        numbering = z.read("word/numbering.xml").decode()
    paragraphs = doc.findall(".//w:p", W)
    assert paragraphs[0].find("w:pPr/w:pStyle", W).get(f"{{{W_NS}}}val") == "Heading1"
    assert paragraphs[1].find("w:pPr/w:numPr/w:numId", W).get(f"{{{W_NS}}}val") == "1"
    assert paragraphs[3].find("w:r/w:rPr/w:b", W) is not None
    assert paragraphs[3].find("w:r/w:rPr/w:i", W) is not None
    assert "".join(paragraphs[4].itertext()) == "a & b <c>"
    assert all(f'w:styleId="Heading{n}"' in styles for n in range(1, 7))
    assert 'w:numFmt w:val="bullet"' in numbering and 'w:numFmt w:val="decimal"' in numbering


def test_table_with_colspan_and_vertical_merge(tmp_path):
    rows = [
        [DocxCell("Cabeçalho", colspan=2)],
        [DocxCell("a", vmerge="restart"), "b"],
        [DocxCell("", vmerge="continue"), "c"],
    ]
    path = write_docx(tmp_path / "t.docx", table(rows))
    _well_formed(path)
    with zipfile.ZipFile(path) as z:
        doc = ElementTree.fromstring(z.read("word/document.xml"))
    assert len(doc.findall(".//w:tr", W)) == 3
    assert len(doc.findall(".//w:tblGrid/w:gridCol", W)) == 2
    assert doc.find(".//w:gridSpan", W).get(f"{{{W_NS}}}val") == "2"
    merges = [m.get(f"{{{W_NS}}}val") for m in doc.findall(".//w:vMerge", W)]
    assert merges == ["restart", None]


def test_footnotes_links_and_media(tmp_path):
    body = paragraph_xml(run("ver") + footnote_ref(1) + hyperlink("site", "rIdLink"))
    path = write_docx(
        tmp_path / "a.docx",
        body,
        footnotes={1: "Nota um"},
        links={"rIdLink": "https://exemplo.invalido/a?b=1&c=2"},
        media={"img.png": b"\x89PNG"},
    )
    names = _well_formed(path)
    assert "word/footnotes.xml" in names and "word/media/img.png" in names
    with zipfile.ZipFile(path) as z:
        notes = ElementTree.fromstring(z.read("word/footnotes.xml"))
        rels = ElementTree.fromstring(z.read("word/_rels/document.xml.rels"))
        types = z.read("[Content_Types].xml")
    texts = ["".join(n.itertext()) for n in notes.findall("w:footnote", W)]
    assert "Nota um" in texts
    by_id = {r.get("Id"): r for r in rels}
    assert by_id["rIdLink"].get("TargetMode") == "External"
    assert by_id["rIdLink"].get("Target") == "https://exemplo.invalido/a?b=1&c=2"
    assert by_id["rIdMedia1"].get("Target") == "media/img.png"
    assert b'Extension="png"' in types


def test_macros_and_ole_parts(tmp_path):
    macro = write_docx(tmp_path / "m.docx", paragraph("x"), macros=True)
    ole = write_docx(tmp_path / "o.docx", paragraph("x"), ole=True)
    with zipfile.ZipFile(macro) as z:
        assert "word/vbaProject.bin" in z.namelist()
        assert b"macroEnabled" in z.read("[Content_Types].xml")
    with zipfile.ZipFile(ole) as z:
        assert any(n.startswith("word/embeddings/") for n in z.namelist())
    _well_formed(macro)
    _well_formed(ole)


def test_without_styles_part(tmp_path):
    names = _well_formed(write_docx(tmp_path / "a.docx", paragraph("x"), styles=False))
    assert "word/styles.xml" not in names


def test_hostile_variants_carry_their_trait(tmp_path):
    macro = write_hostile_docx(tmp_path / "macro.docx", "macro")
    with zipfile.ZipFile(macro) as z:
        assert "word/vbaProject.bin" in z.namelist()
    ole = write_hostile_docx(tmp_path / "ole.docx", "ole_object")
    with zipfile.ZipFile(ole) as z:
        assert any(n.startswith("word/embeddings/") for n in z.namelist())
    not_zip = write_hostile_docx(tmp_path / "nz.docx", "not_a_zip")
    assert not zipfile.is_zipfile(not_zip) and not_zip.read_bytes().startswith(b"PK")
    wrong = write_hostile_docx(tmp_path / "wrong.docx", "wrong_extension")
    assert not zipfile.is_zipfile(wrong) and not wrong.read_bytes().startswith(b"PK")
    wrong.read_bytes().decode()  # texto puro
    nodoc = write_hostile_docx(tmp_path / "nodoc.docx", "no_document_xml")
    with zipfile.ZipFile(nodoc) as z:
        assert "word/document.xml" not in z.namelist()
    dtd = write_hostile_docx(tmp_path / "dtd.docx", "dtd")
    with zipfile.ZipFile(dtd) as z:
        assert b"<!DOCTYPE" in z.read("word/document.xml")
    bomb = write_hostile_docx(tmp_path / "bomb.docx", "zip_bomb")
    assert bomb.stat().st_size < 2 * 1024 * 1024
    with zipfile.ZipFile(bomb) as z:
        assert max(i.file_size for i in z.infolist()) > 50 * 1024 * 1024
    trav = write_hostile_docx(tmp_path / "trav.docx", "path_traversal")
    with zipfile.ZipFile(trav) as z:
        assert any(".." in n for n in z.namelist())


@pytest.mark.parametrize("kind", ["zip_bomb", "path_traversal"])
def test_hostile_archives_are_refused_by_the_safe_zip(tmp_path, kind):
    path = write_hostile_docx(tmp_path / f"{kind}.docx", kind)
    with pytest.raises(ExtractionError) as caught:
        SafeZip(path, ZipLimits()).__enter__()
    assert caught.value.code == "ZIP_LIMIT"


def test_hostile_dtd_is_refused_by_the_safe_xml(tmp_path):
    path = write_hostile_docx(tmp_path / "dtd.docx", "dtd")
    with SafeZip(path, ZipLimits()) as archive:
        data = archive.read("word/document.xml", max_bytes=100_000)
    with pytest.raises(ExtractionError) as caught:
        parse_xml(data, max_bytes=100_000)
    assert caught.value.code == "XML_DTD_FORBIDDEN"


def test_valid_document_parts_pass_the_safe_parsers(tmp_path):
    path = write_docx(tmp_path / "a.docx", paragraph("x"), numbering=True, footnotes={1: "n"})
    with SafeZip(path, ZipLimits()) as archive:
        for name in archive.names():
            parse_xml(archive.read(name, max_bytes=100_000), max_bytes=100_000)


def test_unknown_hostile_kind_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        write_hostile_docx(tmp_path / "x.docx", "inexistente")  # type: ignore[arg-type]
