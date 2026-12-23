from pathlib import Path

from tests.support.docx import paragraph, write_docx, write_hostile_docx
from tests.support.epub import EpubChapter, write_epub, write_hostile_epub
from tests.support.pdf import TextLine, write_image_only_pdf, write_pdf

from prometeu.application.ingest import IngestPipeline
from prometeu.document.ingest import IngestRequest, IngestStatus
from prometeu.markdown.frontmatter import parse

SENTENCES = ["Primeira frase sintética.", "Segunda frase com acentuação ção."]


def _ingest(tmp_path: Path, *paths: Path):
    vault = tmp_path / "brain"
    vault.mkdir(exist_ok=True)
    return vault, IngestPipeline().run(IngestRequest(tuple(paths), vault))


def test_text_in_is_text_out_for_the_three_formats(tmp_path: Path):
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [
            [
                TextLine("Titulo", 72, 770, 20, bold=True),
                TextLine(SENTENCES[0], 72, 730),
                TextLine(SENTENCES[1], 72, 700),
            ]
        ],
    )
    epub = write_epub(
        tmp_path / "b.epub",
        [EpubChapter("c1.xhtml", f"<h1>Titulo</h1><p>{SENTENCES[0]}</p><p>{SENTENCES[1]}</p>")],
    )
    docx = write_docx(
        tmp_path / "c.docx",
        paragraph("Titulo", style="Heading1") + paragraph(SENTENCES[0]) + paragraph(SENTENCES[1]),
    )
    vault, result = _ingest(tmp_path, pdf, epub, docx)
    assert result.exit_code == 0
    assert len(result.files) == 3
    for outcome in result.files:
        _, body = parse((vault / outcome.note).read_text("utf-8"))
        positions = [body.index(s) for s in SENTENCES]
        assert positions == sorted(positions) and "^p-" in body


def test_epub_fraction_verse_and_note_reach_the_published_note(tmp_path: Path):
    epub = write_epub(
        tmp_path / "poema.epub",
        [
            EpubChapter(
                "c1.xhtml",
                "<h1>O farol</h1><p>Levou 3<sup>1</sup>/<sub>2</sub> horas "
                "e 10<sup>6</sup> ondas.</p>"
                '<p>A barca saiu<br/>de manhã<a epub:type="noteref" id="r1" href="#n1">1</a></p>'
                '<aside epub:type="footnote" id="n1"><p><a href="#r1">1</a> Era cedo.</p></aside>',
            )
        ],
    )

    vault, result = _ingest(tmp_path, epub)

    assert result.exit_code == 0
    note = result.files[0].note
    assert note is not None
    _, body = parse((vault / note).read_text("utf-8"))
    assert "Levou 3\u00a01/2 horas e 10⁶ ondas. ^p-0001" in body
    assert "A barca saiu<br>de manhã[^1] ^p-0002" in body
    assert "[^1]: Era cedo.\n" in body


def test_image_only_pdf_drm_epub_and_corrupt_docx_are_refused_with_codes(tmp_path: Path):
    scan = write_image_only_pdf(tmp_path / "scan.pdf")
    drm = write_hostile_epub(tmp_path / "drm.epub", "encryption")
    bad = write_hostile_docx(tmp_path / "bad.docx", "wrong_content_type")
    for path, code, exit_code in [
        (scan, "PDF_VISUAL_ONLY_CONTENT", 3),
        (drm, "EPUB_DRM", 3),
        (bad, "DOCX_MALFORMED", 4),
    ]:
        _, result = _ingest(tmp_path, path)
        assert (result.files[0].code, result.exit_code) == (code, exit_code)
        assert result.files[0].status is IngestStatus.FAILED
