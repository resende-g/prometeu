import random
from dataclasses import replace

import pytest
from tests.support.semantic import rich_document
from tests.unit.test_markdown_exporter import FIXED, SOURCE

from prometeu.document.contracts import ValidationStatus
from prometeu.document.ingest import MarkdownOptions, NotaMarkdown
from prometeu.document.model import (
    Cell,
    Chapter,
    Footnote,
    FootnoteRef,
    Heading,
    Image,
    Inline,
    Link,
    ListBlock,
    ListItem,
    Metadata,
    Paragraph,
    SemanticDocument,
    Table,
)
from prometeu.markdown.exporter import MarkdownNoteExporter
from prometeu.markdown.validator import SubsetMarkdownValidator

OPTIONS = MarkdownOptions(FIXED, "0.2.0")


def _note(document):
    return MarkdownNoteExporter().export(document, SOURCE, OPTIONS)


def _codes(result):
    return [d.code for d in result.diagnostics]


def _validate(note, document):
    return SubsetMarkdownValidator().validate(note, document)


def _doc(*blocks, footnotes=(), title="T"):
    return SemanticDocument(
        "d", Metadata(title, "urn:x"), (Chapter("c", None, blocks),), tuple(footnotes)
    )


def _para(text, *, pid="p", **kwargs):
    return Paragraph(pid, (Inline(text, **kwargs),))


def test_a_faithful_note_passes():
    document = rich_document()
    assert _validate(_note(document), document).status is ValidationStatus.PASSED


def test_changed_text_is_a_text_mismatch():
    document = rich_document()
    note = _note(document)
    tampered = replace(note, text=note.text.replace("Texto", "Texto X", 1))
    result = _validate(tampered, document)
    assert result.status is ValidationStatus.FAILED and "MARKDOWN_TEXT_MISMATCH" in _codes(result)


def test_text_changed_with_a_recomputed_hash_is_still_caught_by_the_reader():
    # o hash só prova que a nota não mudou; a equivalência de texto vem do leitor
    document = rich_document()
    other = _doc(_para("Outro texto"), title="Título")
    note = _note(other)
    result = _validate(replace(note, filename=_note(document).filename), document)
    assert "MARKDOWN_TEXT_MISMATCH" in _codes(result)


def test_duplicate_anchor_is_refused():
    document = rich_document()
    note = _note(document)
    tampered = replace(note, text=note.text.replace("^p-0002", "^p-0001", 1))
    assert "MARKDOWN_ANCHOR_INVALID" in _codes(_validate(tampered, document))


def test_broken_frontmatter_is_reported_with_its_own_code():
    document = rich_document()
    note = _note(document)
    tampered = replace(note, text=note.text.replace("prometeu: 1", "prometeu: &x 1", 1))
    assert "MARKDOWN_FRONTMATTER_INVALID" in _codes(_validate(tampered, document))


def test_frontmatter_that_disagrees_with_the_note_is_refused():
    document = rich_document()
    note = _note(document)
    result = _validate(replace(note, filename="outro-00000000.md"), document)
    assert "MARKDOWN_FRONTMATTER_INVALID" in _codes(result)


def test_missing_sentinel_is_refused():
    document = rich_document()
    note = _note(document)
    tampered = replace(note, text=note.text.replace("%% prometeu:usuario %%\n", "", 1))
    assert _validate(tampered, document).status is ValidationStatus.FAILED


@pytest.mark.parametrize(
    "needle, replacement",
    [
        ("Seção", "Seção [[x]]"),
        ("Seção", "Seção %%c%%"),
        ("Seção", "Seção #tag"),
        ("Seção", "Seção <script>x</script>"),
        ("Seção", "Seção http://x.org"),
        ("Seção", "Seção a@b.org"),
        ("<td>", '<td onclick="x">'),
        ("<td", "<script></script><td"),
        ("</table>", "<!-- c --></table>"),
    ],
)
def test_live_syntax_in_the_body_is_refused(needle, replacement):
    document = rich_document()
    note = _note(document)
    assert needle in note.text
    tampered = replace(note, text=note.text.replace(needle, replacement, 1))
    result = _validate(tampered, document)
    assert result.status is ValidationStatus.FAILED
    assert not any("Seção" in d.message or "x.org" in d.message for d in result.diagnostics)


def test_missing_attachment_in_the_note_is_refused():
    document = rich_document()
    note = _note(document)
    assert note.attachments
    result = _validate(replace(note, attachments=()), document)
    assert result.status is ValidationStatus.FAILED


def test_embed_pointing_to_another_note_is_refused():
    document = rich_document()
    note = _note(document)
    stem = note.filename.removesuffix(".md")
    tampered = replace(note, text=note.text.replace(f"anexos/{stem}/", "anexos/outra-nota/", 1))
    assert _validate(tampered, document).status is ValidationStatus.FAILED


def test_dropped_image_alt_is_a_paragraph_covered_by_the_warning():
    images = (
        Image("im1", "figura.png", "Primeira", "image/png", "a" * 64, 10),
        Image("im2", "FIGURA.png", "Segunda\ncom quebra", "image/png", "b" * 64, 10),
        Image("im3", "CON.png", "Vetor", "image/png", "c" * 64, 10),
        Image("im4", "figura.png", "Terceira", "image/png", "a" * 64, 10),
    )
    document = _doc(*images)
    note = _note(document)
    assert "IMAGE_UNSUPPORTED" in [d.code for d in note.diagnostics]
    assert _validate(note, document).status is ValidationStatus.PASSED
    without_warning = replace(note, diagnostics=())
    assert _validate(without_warning, document).status is ValidationStatus.FAILED


def test_emphasis_html_escapes_and_autolink_guards_round_trip():
    runs = (
        Inline("http://exemplo.org e www.x.org e a@b.org ", bold=True),
        Inline(", ", italic=True),
        Inline("(texto)", italic=True, bold=True),
        Inline('   aspas " e (par)', link=Link("https://x.org/a%c|d", 't"(i)')),
        Inline("", note=FootnoteRef("n")),
    )
    note = Footnote("n", (Paragraph("n-1", (Inline("1. definição"),)), _para("segunda", pid="n-2")))
    document = _doc(Paragraph("p", runs), footnotes=(note,))
    assert _validate(_note(document), document).status is ValidationStatus.PASSED


def test_html_table_with_notes_links_and_emphasis_round_trips():
    cells = (
        (Cell((Inline("A | b", bold=True),), colspan=2, header=True),),
        (
            Cell(
                (Inline("x", link=Link("https://x.org")), Inline("", note=FootnoteRef("n"))),
            ),
            Cell((Inline("[[y]]"),)),
        ),
    )
    note = Footnote("n", (_para("nota", pid="n-1"),))
    document = _doc(Table("t", 1, cells), footnotes=(note,))
    result = _validate(_note(document), document)
    assert result.status is ValidationStatus.PASSED, result.diagnostics


def test_lists_tables_and_empty_items_round_trip():
    nested = ListBlock("l2", True, (ListItem("l2i", (Inline("2. filho"),)),), start=7)
    first = ListBlock(
        "l1", False, (ListItem("i1", (Inline("-um"),), (nested,)), ListItem("i2", ()))
    )
    second = ListBlock("l3", True, (ListItem("i3", (Inline("+dois"),)),))
    table = Table("t", 1, ((Cell((Inline("h"),)), Cell(())), (Cell(()), Cell((Inline("c"),)))))
    document = _doc(first, second, table, Heading("h", 3, (Inline("Título *x*"),)))
    result = _validate(_note(document), document)
    assert result.status is ValidationStatus.PASSED, result.diagnostics


def test_a_changed_cell_is_reported_without_quoting_the_text():
    table = Table("t", 1, ((Cell((Inline("cabeça"),)),), (Cell((Inline("segredo-123"),)),)))
    document = _doc(table)
    note = _note(document)
    tampered = replace(note, text=note.text.replace("segredo-123", "outro-456"))
    result = _validate(tampered, document)
    assert "MARKDOWN_TEXT_MISMATCH" in _codes(result)
    assert not any("segredo" in d.message or "outro" in d.message for d in result.diagnostics)


ALPHABET = list("abc XYZ[]*_#^%$|\\<>`~=!-+.1\n\tçã世") + [
    "[[",
    "%%",
    "^p-0001",
    "1. ",
    "&amp;",
]


def test_export_then_validate_holds_for_hostile_random_texts():
    rng = random.Random(7)
    for index in range(300):
        text = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 40)))
        document = SemanticDocument(
            "d",
            Metadata("T", "urn:x"),
            (Chapter("c", None, (Paragraph("p", (Inline(text),)),)),),
        )
        result = _validate(_note(document), document)
        assert result.status is ValidationStatus.PASSED, (index, text, result.diagnostics)


def test_hostile_random_texts_in_every_block_kind():
    rng = random.Random(11)

    def text():
        return "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 25)))

    for index in range(150):
        runs = (Inline(text(), bold=rng.random() < 0.5, italic=rng.random() < 0.5),)
        table = Table("t", 1, ((Cell(runs),), (Cell((Inline(text()),), rowspan=1),)))
        merged = Table("m", 1, ((Cell(runs, colspan=2),), (Cell(runs), Cell(runs))))
        document = _doc(
            Heading("h", 2, runs),
            ListBlock("l", bool(index % 2), (ListItem("i", runs),)),
            table,
            merged,
            title=text(),
        )
        result = _validate(_note(document), document)
        assert result.status is ValidationStatus.PASSED, (index, result.diagnostics)


def test_validator_is_a_markdown_validator_returning_the_markdown_name():
    document = rich_document()
    assert _validate(_note(document), document).name == "markdown"


def test_note_text_type_is_untouched():
    assert isinstance(_note(rich_document()), NotaMarkdown)
