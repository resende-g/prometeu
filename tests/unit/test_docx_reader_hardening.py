"""F9b: orçamento de estrutura, anexos por SHA-256 e números do leitor DOCX."""

import hashlib
import time

import pytest
from tests.support.docx import (
    DocxCell,
    drawing,
    paragraph,
    paragraph_xml,
    table,
    write_docx,
)

from prometeu.conversion import docx_reader
from prometeu.conversion.docx_reader import DocxReader
from prometeu.document.contracts import ConversionLimits, ExtractionError
from prometeu.document.model import Image, Table

LIMITS = ConversionLimits(timeout_seconds=20)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
FAST = 2.0


def _read(path, tmp_path):
    return DocxReader(attachments_dir=tmp_path / "anexos").read(path, LIMITS)


def _refused_fast(path, tmp_path, code):
    started = time.perf_counter()
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert time.perf_counter() - started < FAST
    assert caught.value.code == code
    return caught.value


def test_default_node_budget_is_explicit():
    assert docx_reader._MAX_NODES == 200_000


def test_node_budget_in_the_body_is_refused_fast(tmp_path, monkeypatch):
    monkeypatch.setattr(docx_reader, "_MAX_NODES", 300)
    path = write_docx(tmp_path / "a.docx", "".join(paragraph(f"texto {n}") for n in range(1000)))
    error = _refused_fast(path, tmp_path, "XML_LIMIT")
    assert "elementos" in str(error)


def test_node_budget_does_not_count_a_part_parsed_twice(tmp_path, monkeypatch):
    path = write_docx(tmp_path / "a.docx", paragraph("x") * 10)
    baseline = _read(path, tmp_path).document
    monkeypatch.setattr(docx_reader, "_MAX_NODES", 400)
    assert _read(path, tmp_path).document == baseline


def test_wide_cells_spend_the_budget_per_covered_column(tmp_path, monkeypatch):
    monkeypatch.setattr(docx_reader, "_MAX_NODES", 5000)
    row = [DocxCell("a", colspan=1000)]
    path = write_docx(tmp_path / "a.docx", table([row] * 40))
    _refused_fast(path, tmp_path, "XML_LIMIT")


def test_same_image_at_two_paths_is_stored_once_under_its_sha256(tmp_path):
    body = paragraph_xml(drawing("rIdMedia1", "um")) + paragraph_xml(drawing("rIdMedia2", "dois"))
    path = write_docx(tmp_path / "a.docx", body, media={"a.png": PNG, "b.png": PNG})
    doc = _read(path, tmp_path).document
    images = [b for b in doc.chapters[0].blocks if isinstance(b, Image)]
    digest = hashlib.sha256(PNG).hexdigest()
    assert [i.attachment for i in images] == [f"{digest}.png"] * 2
    assert [p.name for p in (tmp_path / "anexos").iterdir()] == [f"{digest}.png"]


def test_a_stale_temporary_in_the_attachments_dir_does_not_block(tmp_path):
    (tmp_path / "anexos").mkdir()
    (tmp_path / "anexos" / ".resto.tmp").write_bytes(b"x")
    path = write_docx(
        tmp_path / "a.docx", paragraph_xml(drawing("rIdMedia1", "um")), media={"a.png": PNG}
    )
    assert any(isinstance(b, Image) for b in _read(path, tmp_path).document.chapters[0].blocks)


def test_a_symlinked_attachments_dir_is_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    try:
        (tmp_path / "anexos").symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink indisponível neste sistema")
    path = write_docx(
        tmp_path / "a.docx", paragraph_xml(drawing("rIdMedia1", "um")), media={"a.png": PNG}
    )
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "DOCX_MALFORMED"
    assert list(real.iterdir()) == []


def _span_table(value):
    return (
        '<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="'
        + value
        + '"/></w:tcPr>'
        + paragraph("a")
        + "</w:tc></w:tr></w:tbl>"
    )


def test_non_ascii_digits_fall_back_to_the_default(tmp_path):
    path = write_docx(tmp_path / "a.docx", _span_table("٢") + _span_table("²"))
    doc = _read(path, tmp_path).document
    tables = [b for b in doc.chapters[0].blocks if isinstance(b, Table)]
    assert [t.rows[0][0].colspan for t in tables] == [1, 1]


def test_huge_numbers_are_malformed_not_a_crash(tmp_path):
    path = write_docx(tmp_path / "a.docx", _span_table("9" * 5000))
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "DOCX_MALFORMED"


def test_digit_helper_caps_the_length():
    assert docx_reader._digits("9" * 5000, 0, maximum=1000) == 1000
    assert docx_reader._digits("٣", 7) == 7
    assert docx_reader._digits("12", 0) == 12
