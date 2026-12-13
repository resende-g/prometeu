"""F9b: orçamento de estrutura, anexos por SHA-256 e recusas de DRM/layout do leitor EPUB."""

import hashlib
import time
import zipfile

import pytest
from tests.support.epub import EpubChapter, write_epub

from prometeu.conversion import epub_reader
from prometeu.conversion.epub_reader import EpubReader
from prometeu.document.contracts import (
    ConversionLimits,
    ExtractionError,
    UnsupportedDocumentError,
)
from prometeu.document.model import Image, Table

LIMITS = ConversionLimits(timeout_seconds=20)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
FAST = 2.0


def _read(path, tmp_path):
    return EpubReader(attachments_dir=tmp_path / "anexos").read(path, LIMITS)


def _doc(tmp_path, body):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)])
    return _read(path, tmp_path).document


def _rewrite(path, name, transform):
    with zipfile.ZipFile(path) as source:
        entries = [(info, source.read(info)) for info in source.infolist()]
    with zipfile.ZipFile(path, "w") as target:
        for info, data in entries:
            target.writestr(info, transform(data) if info.filename == name else data)


def _add(path, name, data):
    with zipfile.ZipFile(path, "a") as target:
        target.writestr(name, data)


def _refused_fast(path, tmp_path, code):
    started = time.perf_counter()
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert time.perf_counter() - started < FAST
    assert caught.value.code == code
    return caught.value


# ---------- orçamento de estrutura ----------
def test_repeated_idref_in_the_spine_is_malformed_and_fast(tmp_path):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1><p>x</p>")])
    _rewrite(
        path,
        "EPUB/content.opf",
        lambda d: d.replace(b"</spine>", b'<itemref idref="c1"/>' * 100 + b"</spine>"),
    )
    _refused_fast(path, tmp_path, "EPUB_MALFORMED")


def test_two_manifest_items_with_the_same_file_are_malformed(tmp_path):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1><p>x</p>")])
    _rewrite(
        path,
        "EPUB/content.opf",
        lambda d: d.replace(
            b"</manifest>",
            b'<item id="c9" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>',
        ).replace(b"</spine>", b'<itemref idref="c9"/></spine>'),
    )
    _refused_fast(path, tmp_path, "EPUB_MALFORMED")


def test_spine_above_the_ceiling_is_refused_fast(tmp_path, monkeypatch):
    monkeypatch.setattr(epub_reader, "_MAX_SPINE", 3)
    chapters = [EpubChapter(f"c{n}.xhtml", "<h1>A</h1>") for n in range(1, 5)]
    path = write_epub(tmp_path / "a.epub", chapters)
    error = _refused_fast(path, tmp_path, "XML_LIMIT")
    assert "spine" in str(error)


def test_spine_ceiling_default_is_explicit_and_accepts_a_big_valid_book(tmp_path):
    assert epub_reader._MAX_SPINE == 2000
    chapters = [EpubChapter(f"c{n}.xhtml", "<p>x</p>") for n in range(1, 301)]
    path = write_epub(tmp_path / "a.epub", chapters)
    assert len(_read(path, tmp_path).document.chapters) == 1


def test_node_budget_in_a_single_file_is_refused_fast(tmp_path, monkeypatch):
    monkeypatch.setattr(epub_reader, "_MAX_NODES", 200)
    path = write_epub(
        tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1>" + "<p>x</p>" * 500)]
    )
    error = _refused_fast(path, tmp_path, "XML_LIMIT")
    assert "elementos" in str(error)


def test_node_budget_accumulates_across_spine_files(tmp_path, monkeypatch):
    monkeypatch.setattr(epub_reader, "_MAX_NODES", 200)
    chapters = [EpubChapter(f"c{n}.xhtml", "<p>x</p>" * 40) for n in range(1, 6)]
    path = write_epub(tmp_path / "a.epub", chapters)
    _refused_fast(path, tmp_path, "XML_LIMIT")


def test_node_budget_does_not_count_the_second_parse_of_a_file(tmp_path, monkeypatch):
    monkeypatch.setattr(epub_reader, "_MAX_NODES", 150)
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<p>x</p>" * 100)])
    assert _read(path, tmp_path).document.chapters


def test_default_node_budget_is_explicit():
    assert epub_reader._MAX_NODES == 200_000


# ---------- anexos ----------
def test_same_image_at_two_paths_is_stored_once_under_its_sha256(tmp_path):
    body = '<h1>I</h1><img src="a/f.png" alt="1"/><img src="b/g.png" alt="2"/>'
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", body)],
        images={"a/f.png": PNG, "b/g.png": PNG},
    )
    doc = _read(path, tmp_path).document
    images = [b for b in doc.chapters[0].blocks if isinstance(b, Image)]
    digest = hashlib.sha256(PNG).hexdigest()
    assert [i.attachment for i in images] == [f"{digest}.png"] * 2
    assert [p.name for p in (tmp_path / "anexos").iterdir()] == [f"{digest}.png"]


def test_running_twice_into_the_same_directory_is_idempotent(tmp_path):
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", '<h1>I</h1><img src="f.png" alt="1"/>')],
        images={"f.png": PNG},
    )
    assert _read(path, tmp_path).document == _read(path, tmp_path).document
    assert len(list((tmp_path / "anexos").iterdir())) == 1


def test_a_stale_temporary_in_the_attachments_dir_does_not_block(tmp_path):
    (tmp_path / "anexos").mkdir()
    (tmp_path / "anexos" / ".resto.tmp").write_bytes(b"x")
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", '<h1>I</h1><img src="f.png" alt="1"/>')],
        images={"f.png": PNG},
    )
    assert any(isinstance(b, Image) for b in _read(path, tmp_path).document.chapters[0].blocks)


def test_a_symlinked_attachments_dir_is_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    try:
        (tmp_path / "anexos").symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink indisponível neste sistema")
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", '<h1>I</h1><img src="f.png" alt="1"/>')],
        images={"f.png": PNG},
    )
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_MALFORMED"
    assert list(real.iterdir()) == []


# ---------- DRM e layout ----------
@pytest.mark.parametrize("name", ["rights.xml", "sinf.xml", "license.lcpl", "Rights.XML"])
def test_drm_marker_files_are_refused(tmp_path, name):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1>")])
    _add(path, f"META-INF/{name}", b"<x/>")
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_DRM"


def test_encrypted_data_in_any_namespace_is_encryption(tmp_path):
    xml = (
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<EncryptedData xmlns="urn:outro"><EncryptionMethod Algorithm="urn:cifra"/>'
        "</EncryptedData></encryption>"
    )
    path = write_epub(
        tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>x</h1>")], encryption_xml=xml
    )
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_DRM"


def test_font_obfuscation_stays_accepted_in_any_namespace(tmp_path):
    xml = (
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<EncryptedData xmlns="urn:outro"><EncryptionMethod Algorithm='
        '"http://www.idpf.org/2008/embedding"/></EncryptedData></encryption>'
    )
    path = write_epub(
        tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>x</h1>")], encryption_xml=xml
    )
    assert _read(path, tmp_path).document.chapters


@pytest.mark.parametrize(
    ("fixed", "transform"),
    [
        (True, lambda d: d.replace(b">pre-paginated<", b">Pre-Paginated<")),
        (
            False,
            lambda d: d.replace(
                b"</metadata>", b'<meta name="Fixed-Layout" content="TRUE"/></metadata>'
            ),
        ),
        (
            False,
            lambda d: d.replace(
                b'idref="c1"', b'idref="c1" properties="Rendition:Layout-Pre-Paginated"'
            ),
        ),
    ],
)
def test_layout_checks_ignore_case(tmp_path, fixed, transform):
    path = write_epub(
        tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1>")], fixed_layout=fixed
    )
    _rewrite(path, "EPUB/content.opf", transform)
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_FIXED_LAYOUT"


def test_reflowable_override_is_case_insensitive(tmp_path):
    path = write_epub(
        tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1>")], fixed_layout=True
    )
    _rewrite(
        path,
        "EPUB/content.opf",
        lambda d: d.replace(b'idref="c1"', b'idref="c1" properties="RENDITION:LAYOUT-REFLOWABLE"'),
    )
    assert _read(path, tmp_path).document.chapters


# ---------- números ----------
def test_non_ascii_digits_fall_back_to_the_default(tmp_path):
    body = (
        '<h1>T</h1><table><tr><td colspan="٢">a</td><td rowspan="²">b</td></tr></table>'
        '<ol start="٣"><li>x</li></ol>'
    )
    doc = _doc(tmp_path, body)
    table = next(b for b in doc.chapters[0].blocks if isinstance(b, Table))
    assert [(c.colspan, c.rowspan) for c in table.rows[0]] == [(1, 1), (1, 1)]
    assert doc.chapters[0].blocks[1].start == 1


def test_huge_numbers_are_malformed_not_a_crash(tmp_path):
    body = f'<h1>T</h1><table><tr><td colspan="{"9" * 5000}">a</td></tr></table>'
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)])
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_MALFORMED"


def test_list_start_keeps_a_reasonable_value(tmp_path):
    doc = _doc(tmp_path, '<h1>T</h1><ol start="7"><li>x</li></ol>')
    assert doc.chapters[0].blocks[0].start == 7


# ---------- notas e links ----------
def test_duplicate_note_ids_in_one_file_do_not_refuse_the_book(tmp_path):
    body = (
        '<h1>N</h1><p>Texto<a epub:type="noteref" href="#n1">1</a>.</p>'
        '<aside epub:type="footnote" id="n1"><p>Primeira.</p></aside>'
        '<aside epub:type="footnote" id="n1"><p>Segunda.</p></aside>'
    )
    doc = _doc(tmp_path, body)
    assert [n.blocks[0].text for n in doc.footnotes] == ["Primeira.", "Segunda."]
    assert len({n.id for n in doc.footnotes}) == 2
    ref = next(r.note for r in doc.chapters[0].blocks[0].runs if r.note)
    assert ref.note_id == doc.footnotes[0].id


def test_link_title_is_discarded(tmp_path):
    body = '<h1>L</h1><p><a href="https://exemplo.org" title="a&#x85;b">site</a></p>'
    doc = _doc(tmp_path, body)
    link = doc.chapters[0].blocks[0].runs[0].link
    assert link.href == "https://exemplo.org" and link.title is None
