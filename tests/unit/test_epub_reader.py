import hashlib
import json
import time
import zipfile

import pytest
from tests.support.epub import EpubChapter, write_epub, write_hostile_epub

from prometeu import worker
from prometeu.conversion.epub_reader import EpubReader
from prometeu.document.contracts import (
    ConversionLimits,
    ExtractionError,
    UnsupportedDocumentError,
)
from prometeu.document.model import Heading, Image, ListBlock, Paragraph, Table

LIMITS = ConversionLimits(timeout_seconds=20)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _read(path, tmp_path, limits=LIMITS):
    return EpubReader(attachments_dir=tmp_path / "anexos").read(path, limits)


def _doc(tmp_path, body, **options):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)], **options)
    return _read(path, tmp_path).document


def test_reads_chapters_headings_inline_lists_and_metadata(tmp_path):
    body = (
        "<h1>Cap 1</h1><p>Texto <strong>forte</strong> e <em>itálico</em>.</p>"
        "<h2>Seção</h2><ul><li>um</li><li>dois<ol><li>aninhado</li></ol></li></ul>"
        "<h1>Cap 2</h1><p>Fim.</p>"
    )
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)], title="Obra")
    result = _read(path, tmp_path)
    doc = result.document
    assert doc.metadata.title == "Obra" and doc.metadata.language == "pt-BR"
    assert doc.metadata.author == "Autora fictícia"
    assert [c.heading.text for c in doc.chapters] == ["Cap 1", "Cap 2"]
    first = doc.chapters[0].blocks
    assert [type(b) for b in first] == [Paragraph, Heading, ListBlock]
    assert first[0].runs[1].bold and first[0].runs[3].italic
    assert first[2].items[1].children[0].items[0].runs[0].text == "aninhado"
    assert first[1].level == 2
    assert doc.id == "epub-" + hashlib.sha256(path.read_bytes()).hexdigest()


def test_ids_are_stable_unique_and_follow_the_spine(tmp_path):
    chapters = [
        EpubChapter("c1.xhtml", "<h1>A</h1><p>x</p>"),
        EpubChapter("c2.xhtml", "<h1>B</h1><p>y</p>"),
    ]
    path = write_epub(tmp_path / "a.epub", chapters)
    first = _read(path, tmp_path).document
    second = _read(path, tmp_path).document
    assert first == second
    assert first.chapters[0].id.startswith("epub-1-")
    assert first.chapters[1].id.startswith("epub-2-")


def test_content_before_the_first_h1_goes_to_an_untitled_chapter(tmp_path):
    doc = _doc(tmp_path, "<p>Prefácio.</p><h1>Um</h1><p>Texto.</p>")
    assert doc.chapters[0].heading is None
    assert doc.chapters[0].blocks[0].text == "Prefácio."
    assert doc.chapters[1].heading.text == "Um"


def test_whitespace_is_collapsed_and_trimmed(tmp_path):
    doc = _doc(tmp_path, "<h1>T</h1><p>\n  muitos   espaços\n aqui <b> negrito </b> fim \n</p>")
    paragraph = doc.chapters[0].blocks[0]
    assert paragraph.text == "muitos espaços aqui negrito fim"


def test_text_is_nfc_normalized(tmp_path):
    doc = _doc(tmp_path, "<h1>T</h1><p>café</p>")
    assert doc.chapters[0].blocks[0].text == "café"


def test_reads_table_with_spans_and_external_links(tmp_path):
    body = (
        '<h1>T</h1><table><thead><tr><th colspan="2">A</th></tr></thead>'
        "<tbody><tr><td>x</td><td>y</td></tr></tbody></table>"
        '<p><a href="https://exemplo.org">site</a> <a href="javascript:x">mau</a></p>'
    )
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)])
    result = _read(path, tmp_path)
    doc = result.document
    table = next(b for b in doc.chapters[0].blocks if isinstance(b, Table))
    assert table.header_rows == 1 and table.rows[0][0].colspan == 2
    paragraph = doc.chapters[0].blocks[-1]
    assert paragraph.runs[0].link.href == "https://exemplo.org"
    assert paragraph.runs[-1].link is None and paragraph.runs[-1].text == "mau"
    assert [(d.code, d.count) for d in result.diagnostics] == [("LINK_DROPPED", 1)]


def test_reads_epub3_footnotes(tmp_path):
    body = (
        '<h1>N</h1><p>Texto<a epub:type="noteref" href="#n1">1</a>.</p>'
        '<aside epub:type="footnote" id="n1"><p>Nota um.</p></aside>'
    )
    doc = _doc(tmp_path, body)
    assert doc.footnotes[0].blocks[0].text == "Nota um."
    assert any(r.note for r in doc.chapters[0].blocks[0].runs)
    assert len(doc.chapters[0].blocks) == 1
    assert doc.chapters[0].blocks[0].runs[-1].text == "."
    note = next(r.note for r in doc.chapters[0].blocks[0].runs if r.note)
    assert note.note_id == doc.footnotes[0].id


def test_footnote_defined_in_a_later_file_is_resolved(tmp_path):
    chapters = [
        EpubChapter(
            "c1.xhtml", '<h1>A</h1><p>x<a epub:type="noteref" href="c2.xhtml#n1">1</a></p>'
        ),
        EpubChapter(
            "c2.xhtml", '<h1>B</h1><aside epub:type="footnote" id="n1"><p>Nota.</p></aside>'
        ),
    ]
    doc = _read(write_epub(tmp_path / "a.epub", chapters), tmp_path).document
    assert doc.footnotes[0].blocks[0].text == "Nota."
    assert doc.chapters[0].blocks[0].runs[-1].note.note_id == doc.footnotes[0].id


def test_extracts_images_with_hash_and_limits(tmp_path):
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", '<h1>I</h1><img src="img/f.png" alt="Fig"/>')],
        images={"img/f.png": PNG},
    )
    doc = _read(path, tmp_path).document
    image = next(b for b in doc.chapters[0].blocks if isinstance(b, Image))
    assert image.alt == "Fig" and (tmp_path / "anexos" / image.attachment).read_bytes() == PNG
    assert image.sha256 == hashlib.sha256(PNG).hexdigest() and image.size == len(PNG)
    assert image.media_type == "image/png"


def test_unsupported_images_keep_the_alt_text_with_a_warning(tmp_path):
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", '<h1>I</h1><img src="d.svg" alt="Desenho"/>')],
        images={"d.svg": b"<svg/>"},
    )
    result = _read(path, tmp_path)
    assert result.document.chapters[0].blocks[0].text == "Desenho"
    assert [d.code for d in result.diagnostics] == ["IMAGE_UNSUPPORTED"]


def test_image_whose_bytes_do_not_match_the_declared_type_is_unsupported(tmp_path):
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", '<h1>I</h1><img src="f.png" alt="x"/>')],
        images={"f.png": b"nao e png"},
    )
    result = _read(path, tmp_path)
    assert [d.code for d in result.diagnostics] == ["IMAGE_UNSUPPORTED"]
    assert not (tmp_path / "anexos").exists()


def test_too_many_images_are_refused(tmp_path):
    images = {f"i{n}.png": PNG + bytes([n % 256, n // 256]) for n in range(201)}
    body = "<h1>I</h1>" + "".join(f'<img src="i{n}.png" alt="a"/>' for n in range(201))
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)], images=images)
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "ZIP_LIMIT"


@pytest.mark.parametrize(
    ("kind", "code", "error"),
    [
        ("encryption", "EPUB_DRM", UnsupportedDocumentError),
        ("fixed_layout", "EPUB_FIXED_LAYOUT", UnsupportedDocumentError),
        ("no_container", "EPUB_MALFORMED", ExtractionError),
        ("zip_bomb", "ZIP_LIMIT", ExtractionError),
        ("oversized_entry", "ZIP_LIMIT", ExtractionError),
        ("path_traversal", "ZIP_LIMIT", ExtractionError),
        ("absolute_path", "ZIP_LIMIT", ExtractionError),
        ("encrypted_entry", "ZIP_LIMIT", ExtractionError),
        ("symlink", "ZIP_LIMIT", ExtractionError),
        ("duplicate_name", "ZIP_LIMIT", ExtractionError),
        ("dtd", "XML_DTD_FORBIDDEN", ExtractionError),
        ("external_entity", "XML_DTD_FORBIDDEN", ExtractionError),
        ("stylesheet_pi", "XML_DTD_FORBIDDEN", ExtractionError),
        ("deep_xml", "XML_LIMIT", ExtractionError),
    ],
)
def test_hostile_and_unsupported_epubs_are_refused_with_stable_codes(tmp_path, kind, code, error):
    path = write_hostile_epub(tmp_path / "h.epub", kind)
    with pytest.raises(error) as caught:
        _read(path, tmp_path)
    assert caught.value.code == code
    assert "EPUB/" not in str(caught.value)


def test_font_obfuscation_is_not_drm(tmp_path):
    xml = (
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<EncryptedData xmlns="http://www.w3.org/2001/04/xmlenc#">'
        '<EncryptionMethod Algorithm="http://www.idpf.org/2008/embedding"/>'
        '<CipherData><CipherReference URI="f.otf"/></CipherData></EncryptedData></encryption>'
    )
    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", "<h1>x</h1><p>y</p>")],
        encryption_xml=xml,
    )
    assert _read(path, tmp_path).document.chapters


def test_encrypted_data_without_a_method_is_drm(tmp_path):
    xml = (
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<EncryptedData xmlns="http://www.w3.org/2001/04/xmlenc#"/></encryption>'
    )
    path = write_epub(
        tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>x</h1>")], encryption_xml=xml
    )
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_DRM"


def test_epub2_with_a_plain_doctype_is_accepted(tmp_path):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>x</h1><p>y</p>")])
    _rewrite(
        path,
        "EPUB/c1.xhtml",
        lambda data: data.replace(
            b"<html ", b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "x.dtd"><html ', 1
        ),
    )
    assert _read(path, tmp_path).document.chapters[0].blocks[0].text == "y"


@pytest.mark.parametrize(
    "body",
    [
        "<h1>a</h1><p>&nbsp;</p>",  # entidade HTML nomeada não definida
        '<h1>a</h1><p title="&nbsp;">x</p>',
        "<h1>a</h1><p>aberto",
    ],
)
def test_malformed_xhtml_is_epub_malformed(tmp_path, body):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)])
    if "&nbsp;" in body:
        _rewrite(
            path,
            "EPUB/c1.xhtml",
            lambda data: data.replace(
                b"<html ", b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "x.dtd"><html ', 1
            ),
        )
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_MALFORMED"


def test_spine_idref_without_manifest_item_is_malformed(tmp_path):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>a</h1>")])
    _rewrite(path, "EPUB/content.opf", lambda d: d.replace(b'idref="c1"', b'idref="zz"'))
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_MALFORMED"


def test_irregular_table_grid_is_malformed(tmp_path):
    body = "<h1>T</h1><table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table>"
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)])
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_MALFORMED"


def test_nav_and_non_linear_items_stay_out_of_the_body(tmp_path):
    chapters = [
        EpubChapter("c1.xhtml", "<h1>A</h1><p>x</p>"),
        EpubChapter("c2.xhtml", "<h1>Notas ocultas</h1>"),
    ]
    path = write_epub(tmp_path / "a.epub", chapters)
    _rewrite(
        path, "EPUB/content.opf", lambda d: d.replace(b'idref="c2"', b'idref="c2" linear="no"')
    )
    doc = _read(path, tmp_path).document
    assert [c.heading.text for c in doc.chapters] == ["A"]


def test_item_level_fixed_layout_is_refused(tmp_path):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1>")])
    _rewrite(
        path,
        "EPUB/content.opf",
        lambda d: d.replace(
            b'idref="c1"', b'idref="c1" properties="rendition:layout-pre-paginated"'
        ),
    )
    with pytest.raises(UnsupportedDocumentError) as caught:
        _read(path, tmp_path)
    assert caught.value.code == "EPUB_FIXED_LAYOUT"


def test_identifier_falls_back_to_the_file_hash(tmp_path):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1>")])
    _rewrite(path, "EPUB/content.opf", lambda d: d.replace(b"urn:uuid:", b"urn uuid "))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert _read(path, tmp_path).document.metadata.identifier == f"urn:prometeu:sha256:{digest}"


def test_character_limit_is_enforced(tmp_path):
    path = write_epub(
        tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>A</h1><p>" + "x" * 500 + "</p>")]
    )
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path, ConversionLimits(max_characters=100))
    assert caught.value.code == "XML_LIMIT"


def test_document_text_never_appears_in_error_messages(tmp_path):
    body = "<h1>SEGREDO-123</h1><table><tr><td>a</td></tr><tr><td>b</td><td>c</td></tr></table>"
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", body)])
    with pytest.raises(ExtractionError) as caught:
        _read(path, tmp_path)
    assert "SEGREDO" not in str(caught.value)


def test_worker_registers_epub_and_reads_from_a_descriptor(tmp_path):
    import os

    path = write_epub(
        tmp_path / "a.epub",
        [EpubChapter("c1.xhtml", '<h1>W</h1><img src="f.png" alt="F"/>')],
        images={"f.png": PNG},
    )
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        request = {
            "format": "epub",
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
        result = worker.READERS["epub"](fd, request)
    finally:
        os.close(fd)
    assert result.document.chapters[0].heading.text == "W"
    assert json.dumps(worker.serialization.to_data(result.document))
    assert any((tmp_path / "anexos").iterdir())


def _rewrite(path, name, transform):
    """Regrava o EPUB trocando o conteúdo de uma entrada (mesmos nomes e ordem)."""
    with zipfile.ZipFile(path) as source:
        entries = [(info, source.read(info)) for info in source.infolist()]
    with zipfile.ZipFile(path, "w") as target:
        for info, data in entries:
            target.writestr(info, transform(data) if info.filename == name else data)


def _text(tmp_path, body):
    return _doc(tmp_path, f"<h1>T</h1><p>{body}</p>").chapters[0].blocks[0].text


@pytest.mark.parametrize(
    "body",
    [
        "Levou 3<sup>1</sup>/<sub>2</sub> horas",
        "Levou 3<sup>1</sup>\u2044<sub>2</sub> horas",
        "Levou 3<span><sup>1</sup>/<sub>2</sub></span> horas",
        "Levou <b>3</b><sup><small>1</small>/</sup>2 horas",
    ],
)
def test_mixed_number_keeps_the_whole_part_apart(tmp_path, body):
    text = _text(tmp_path, body).replace("\u2044", "/")
    assert text == "Levou 3\u00a01/2 horas"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Metade é <sup>1</sup>/<sub>2</sub>", "Metade é 1/2"),
        ("São 3 <sup>1</sup>/<sub>2</sub>", "São 3 1/2"),
        ("São 3\u00a0<sup>1</sup>/<sub>2</sub>", "São 3\u00a01/2"),
        ("Em 12/10 choveu", "Em 12/10 choveu"),
        ("O 4<sup>o</sup> dia", "O 4o dia"),
    ],
)
def test_other_numbers_are_left_alone(tmp_path, body, expected):
    assert _text(tmp_path, body) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("São 10<sup>6</sup> grãos", "São 10⁶ grãos"),
        ("São 10<sup>-6</sup> e 10<sup>\u22123</sup>", "São 10⁻⁶ e 10⁻³"),
        ("São 10<sup><i>1</i>2 </sup>grãos", "São 10¹² grãos"),
        ("Área de 20 m<sup>2</sup>, (a+b)<sup>3</sup>", "Área de 20 m², (a+b)³"),
        ("O íon Ca<sup>2+</sup>", "O íon Ca²⁺"),
        ('Em 1867<sup><a href="#n3">3</a></sup> choveu', "Em 1867³ choveu"),
        ("Choveu.<sup>3</sup> Depois", "Choveu.³ Depois"),
        ("São 10<sup>6</sup>; 3<sup>1</sup>/<sub>2</sub>", "São 10⁶; 3\u00a01/2"),
    ],
)
def test_raised_number_does_not_join_the_text_before_it(tmp_path, body, expected):
    assert _text(tmp_path, body) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("<sup>3</sup> Observação", "3 Observação"),
        ("Nota <sup>3</sup> e (<sup>4</sup>)", "Nota 3 e (4)"),
        ("Razão (<sup>1</sup>/<sup>2</sup>)", "Razão (1/2)"),
        ("O 1<sup>o</sup> e a 2<sup>a</sup>", "O 1o e a 2a"),
        ("Água é H<sub>2</sub>O", "Água é H2O"),
    ],
)
def test_other_raised_text_stays_as_it_is(tmp_path, body, expected):
    assert _text(tmp_path, body) == expected


def test_mixed_number_is_kept_in_headings_lists_cells_and_notes(tmp_path):
    mixed = "3<sup>1</sup>/<sub>2</sub>"
    doc = _doc(
        tmp_path,
        f"<h1>{mixed}</h1><ul><li>{mixed}</li></ul><table><tr><td>{mixed}</td></tr></table>"
        f'<p><a epub:type="noteref" href="#n">1</a></p>'
        f'<aside epub:type="footnote" id="n"><p>{mixed}</p></aside>',
    )
    listed, table, _ = doc.chapters[0].blocks
    runs = [
        doc.chapters[0].heading.runs,
        listed.items[0].runs,
        table.rows[0][0].runs,
        doc.footnotes[0].blocks[0].runs,
    ]
    assert ["".join(run.text for run in item) for item in runs] == ["3\u00a01/2"] * 4


def test_line_breaks_are_kept_as_their_own_run(tmp_path):
    doc = _doc(
        tmp_path,
        "<h1>O farol<br/>da ilha</h1>"
        "<p>\n <br/>A barca saiu <br/>\n <em>de manhã,</em><br/><br/>e voltou.<br/> </p>"
        "<ul><li>um<br/>dois</li></ul><table><tr><td>a<br/>b</td></tr></table><p><br/></p>",
    )
    chapter = doc.chapters[0]
    assert chapter.heading.text == "O farol da ilha"
    poem, listed, table = chapter.blocks
    assert poem.text == "A barca saiu\nde manhã,\n\ne voltou."
    assert [run.text for run in poem.runs].count("\n") == 3
    assert [run.text for run in listed.items[0].runs] == ["um", "\n", "dois"]
    assert [run.text for run in table.rows[0][0].runs] == ["a", "\n", "b"]


def _note(tmp_path, note, call='<a epub:type="noteref" id="r1" href="#n1">1</a>'):
    doc = _doc(
        tmp_path,
        f'<h1 id="cap">N</h1><p id="p1">Texto{call}.</p><p id="p2">Outro.</p>'
        f'<aside epub:type="footnote" id="n1">{note}</aside>',
    )
    return " | ".join(block.text for block in doc.footnotes[0].blocks)


@pytest.mark.parametrize(
    "note",
    [
        '<p><a href="#r1">1</a> Nota um.</p>',
        '<p><a href="#r1">1.</a> Nota um.</p>',
        '<p>[<a href="c1.xhtml#r1">1</a>] Nota um.</p>',
        '<p><sup><a href="#p1">1</a></sup>. Nota um.</p>',
        '<p><a epub:type="backlink" href="#r1">1</a>. Nota um.</p>',
        '<p>Nota um. <a href="#r1">\u21a9</a></p>',
        '<p>Nota um.</p><p><a href="#r1">\u21a9</a></p>',
    ],
)
def test_backlink_without_a_mark_does_not_repeat_the_number(tmp_path, note):
    assert _note(tmp_path, note) == "Nota um."


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ('<p>Ver <a href="#r1">o trecho</a>.</p>', "Ver o trecho."),
        ('<p>Ver capítulo <a href="#cap">1</a>.</p>', "Ver capítulo 1."),
        ('<p>Ver parágrafo <a href="#p2">1</a>.</p>', "Ver parágrafo 1."),
        ('<p>Ver nota <a href="#r1">2</a>.</p>', "Ver nota 2."),
        ('<p><a href="#r1">1</a>... e fim.</p>', "... e fim."),
        ("<p>1. Item.</p>", "1. Item."),
    ],
)
def test_other_links_and_numbers_in_a_note_are_content(tmp_path, note, expected):
    assert _note(tmp_path, note) == expected


def test_backlink_to_a_call_in_another_file(tmp_path):
    chapters = [
        EpubChapter(
            "c1.xhtml", '<h1>A</h1><p>x<a id="r" epub:type="noteref" href="n.xhtml#n1">*</a></p>'
        ),
        EpubChapter(
            "n.xhtml",
            '<h1>B</h1><aside epub:type="endnote" id="n1">'
            '<p><a href="c1.xhtml#r">*</a> Nota.</p></aside>',
        ),
    ]
    doc = _read(write_epub(tmp_path / "a.epub", chapters), tmp_path).document
    assert doc.footnotes[0].blocks[0].text == "Nota."


def test_number_link_outside_notes_is_kept(tmp_path):
    doc = _doc(
        tmp_path,
        '<h1>N</h1><p id="p1">Ver <a href="#p1">1</a><a epub:type="noteref" href="#n1">1</a></p>'
        '<aside epub:type="footnote" id="n1"><p>Nota.</p></aside>',
    )
    assert doc.chapters[0].blocks[0].text == "Ver 1"


def test_many_fractions_breaks_and_backlinks_are_read_in_linear_time(tmp_path):
    many = 15_000
    call = '<a epub:type="noteref" href="#n1">1</a>'
    back = '<a href="#p1">2</a>'
    # sem texto variado, o limite de compressão do ZIP recusa o arquivo antes da leitura
    filler = "".join(hashlib.sha256(str(n).encode()).hexdigest() for n in range(1000))
    body = (
        f'<h1>N</h1><p id="p1">{call * many}</p><p>{"1<sup>1</sup>" * many}</p>'
        f"<p>{filler}</p><p>{'<br/> ' * many}fim</p>"
        f'<aside epub:type="footnote" id="n1"><p>{back * many}</p></aside>'
    )
    start = time.process_time()
    doc = _doc(tmp_path, body)
    assert time.process_time() - start < 15
    assert doc.chapters[0].blocks[-1].text == "fim"
