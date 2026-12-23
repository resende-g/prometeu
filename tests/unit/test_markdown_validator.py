import hashlib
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
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import SENTINEL, MarkdownNoteExporter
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
    assert not any(replacement in d.message for d in result.diagnostics)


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


# --- F13b: sintaxe viva em tabela HTML, âncoras longas, `*`, `[^N]:` e links ---------------


def _rehash(text):
    """Recalcula o ``gerado_sha256``: isola o erro do leitor do erro do hash."""
    meta, body = frontmatter.parse(text)
    marker = "\n" + SENTINEL + "\n"
    covered = {k: v for k, v in meta.items() if k not in ("gerado_sha256", "tags")}
    generated = body[: body.index(marker) + len(marker)]
    digest = hashlib.sha256((frontmatter.render(covered) + generated).encode("utf-8")).hexdigest()
    return frontmatter.render({**meta, "gerado_sha256": digest}) + body


def _tamper(note, old, new):
    assert old in note.text
    return replace(note, text=_rehash(note.text.replace(old, new, 1)))


def _merged_table(text):
    cells = (
        (Cell((Inline("A"),), colspan=2, header=True),),
        (Cell((Inline(text),)), Cell((Inline("b"),))),
    )
    return _doc(Table("t", 1, cells))


@pytest.mark.parametrize(
    "text, entity, raw",
    [
        ("[[x]]", "&#91;&#91;x&#93;&#93;", "[[x]]"),
        ("%% oculto %%", "&#37;&#37; oculto &#37;&#37;", "%% oculto %%"),
        ("#tag", "&#35;tag", "#tag"),
        ("a^b", "a&#94;b", "a^b"),
        ("a@b.org", "a&#64;b.org", "a@b.org"),
        ("http://x.org", "http&#58;//x.org", "http://x.org"),
        ("www.x.org", "www&#46;x.org", "www.x.org"),
        ("a & b", "a &#38; b", "a & b"),
    ],
)
def test_raw_live_syntax_in_an_html_table_cell_is_refused(text, entity, raw):
    document = _merged_table(text)
    note = _note(document)
    assert _validate(note, document).status is ValidationStatus.PASSED
    result = _validate(_tamper(note, entity, raw), document)
    assert result.status is ValidationStatus.FAILED
    forbidden_messages = {"oculto", "x.org"}
    assert not any(d.message in forbidden_messages for d in result.diagnostics)


def test_named_entities_in_an_html_table_are_refused():
    document = _merged_table("a&b")
    note = _note(document)
    assert _validate(_tamper(note, "a&#38;b", "a&amp;b"), document).status is (
        ValidationStatus.FAILED
    )


def test_ten_thousand_paragraphs_keep_their_anchors_in_sequence():
    document = _doc(*(_para(f"p{n}", pid=f"p{n}") for n in range(10_001)))
    note = _note(document)
    assert "^p-10001" in note.text
    assert _validate(note, document).status is ValidationStatus.PASSED
    tampered = replace(note, text=_rehash(note.text.replace("^p-10001", "^p-10000", 1)))
    assert "MARKDOWN_ANCHOR_INVALID" in _codes(_validate(tampered, document))


def test_a_raw_star_bullet_at_the_start_of_a_paragraph_is_refused():
    document = _doc(_para("texto"))
    note = _note(document)
    result = _validate(_tamper(note, "texto ^p-0001", "* texto ^p-0001"), document)
    assert result.status is ValidationStatus.FAILED


def test_footnote_definition_syntax_at_the_start_of_a_paragraph_is_escaped_and_refused():
    runs = (Inline("", note=FootnoteRef("n")), Inline(": texto"))
    note_fn = Footnote("n", (_para("nota", pid="n-1"),))
    document = _doc(Paragraph("p", runs), footnotes=(note_fn,))
    note = _note(document)
    assert "[^1]\\: texto ^p-0001" in note.text
    assert _validate(note, document).status is ValidationStatus.PASSED
    result = _validate(_tamper(note, "[^1]\\: texto", "[^1]: texto"), document)
    assert result.status is ValidationStatus.FAILED


@pytest.mark.parametrize(
    "make, old, new",
    [
        (lambda: Link("https://a.org/x"), "(https://a.org/x)", "(https://b.org/x)"),
        (lambda: Link("https://a.org", "Título"), '"Título"', '"Outro"'),
    ],
)
def test_a_changed_markdown_link_target_or_title_is_refused(make, old, new):
    document = _doc(Paragraph("p", (Inline("lugar", link=make()),)))
    note = _note(document)
    assert _validate(note, document).status is ValidationStatus.PASSED
    assert _validate(_tamper(note, old, new), document).status is ValidationStatus.FAILED


@pytest.mark.parametrize(
    "old, new",
    [
        ('href="https://a.org/x"', 'href="https://b.org/x"'),
        ('title="Título"', 'title="Outro"'),
    ],
)
def test_a_changed_html_link_target_or_title_is_refused(old, new):
    link = Link("https://a.org/x", "Título")
    cells = (
        (Cell((Inline("A"),), colspan=2, header=True),),
        (Cell((Inline("lugar", link=link),)), Cell((Inline("b"),))),
    )
    document = _doc(Table("t", 1, cells))
    note = _note(document)
    assert _validate(note, document).status is ValidationStatus.PASSED
    assert _validate(_tamper(note, old, new), document).status is ValidationStatus.FAILED


def test_links_with_whitespace_runs_and_neighbours_still_round_trip():
    link = Link("https://a.org")
    runs = (
        Inline("a", link=link),
        Inline(" ", link=link),
        Inline("b", link=link, bold=True),
        Inline(" ", link=Link("https://c.org")),
        Inline("fim"),
    )
    cells = (
        (Cell((Inline("A"),), colspan=2, header=True),),
        (Cell(runs), Cell((Inline("b"),))),
    )
    for document in (_doc(Paragraph("p", runs)), _doc(Table("t", 1, cells))):
        result = _validate(_note(document), document)
        assert result.status is ValidationStatus.PASSED, result.diagnostics


# --- quebra de linha -----------------------------------------------------------------------


def _verse():
    return (
        Inline(" "),
        Inline("\n"),
        Inline("A barca saiu "),
        Inline("\n"),
        Inline(" de manhã", italic=True),
        Inline("\n"),
        Inline("\n"),
        Inline("- e voltou"),
        Inline("\n"),
    )


def test_line_break_becomes_br_in_every_block_and_is_validated():
    document = _doc(
        Paragraph("p", _verse()),
        ListBlock("l", False, (ListItem("i", _verse()),)),
        Table("t", 1, ((Cell(_verse()),), (Cell((Inline("x"),)),))),
        Table("m", 1, ((Cell(_verse(), colspan=2),), (Cell(_verse()), Cell(_verse())))),
    )
    note = _note(document)
    assert _validate(note, document).status is ValidationStatus.PASSED
    assert "A barca saiu<br>*de manhã*<br><br>- e voltou ^p-0001" in note.text
    assert "- A barca saiu<br>*de manhã*<br><br>- e voltou ^i-0001" in note.text
    assert "| A barca saiu<br>*de manhã*<br><br>- e voltou |" in note.text
    assert "A barca saiu<br><em>de manhã</em><br><br>- e voltou</td>" in note.text


@pytest.mark.parametrize("old, new", [("<br>", " "), ("saiu", "sa<br>iu")])
@pytest.mark.parametrize("merged", [False, True])
def test_lost_or_invented_line_break_is_a_text_mismatch(old, new, merged):
    cells = ((Cell(_verse(), colspan=2),), (Cell((Inline("x"),)), Cell((Inline("y"),))))
    document = _doc(Table("m", 1, cells) if merged else Paragraph("p", _verse()))
    assert "MARKDOWN_TEXT_MISMATCH" in _codes(
        _validate(_tamper(_note(document), old, new), document)
    )


def test_newline_inside_a_text_run_is_still_a_space():
    document = _doc(_para("um\ndois"))
    note = _note(document)
    assert "um dois ^p-0001" in note.text and "<br>" not in note.text
    assert _validate(note, document).status is ValidationStatus.PASSED


def test_hostile_texts_around_line_breaks_stay_valid():
    rng = random.Random(13)
    for index in range(300):
        runs = tuple(
            Inline("\n")
            if rng.random() < 0.4
            else Inline(
                "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 8))),
                bold=rng.random() < 0.3,
                italic=rng.random() < 0.3,
            )
            for _ in range(rng.randint(1, 8))
        )
        merged = Table("m", 1, ((Cell(runs, colspan=2),), (Cell(runs), Cell(runs))))
        document = _doc(Heading("h", 2, runs), Paragraph("p", runs), merged)
        result = _validate(_note(document), document)
        assert result.status is ValidationStatus.PASSED, (index, runs, result.diagnostics)
