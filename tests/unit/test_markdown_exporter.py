import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256

import pytest
from tests.support.semantic import rich_document

from prometeu.document.contracts import ExportError, Severity
from prometeu.document.ingest import DocumentFormat, MarkdownOptions, SourceFile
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
from prometeu.markdown.exporter import (
    SENTINEL,
    MarkdownNoteExporter,
    escape_text,
    normalize_text,
    slugify,
)
from prometeu.markdown.frontmatter import parse

FIXED = datetime(2026, 12, 13, 14, 2, 11, tzinfo=UTC)
SOURCE = SourceFile("lgpd-comentada.pdf", DocumentFormat.PDF, "9b1d" + "0" * 60, 1_843_201)
OPTIONS = MarkdownOptions(FIXED, "0.2.0", pages=212)


def _export(document=None, source=SOURCE, options=OPTIONS):
    return MarkdownNoteExporter().export(document or rich_document(), source, options)


def _doc(*blocks, title="T", author=None, language="pt-BR", footnotes=(), chapter_heading=None):
    return SemanticDocument(
        "d",
        Metadata(title, "urn:x", language, author),
        (Chapter("c", chapter_heading, tuple(blocks)),),
        tuple(footnotes),
    )


def _para(text, ident="p"):
    return Paragraph(ident, (Inline(text),))


def _body(note):
    """Corpo gerado: entre o frontmatter e a sentinela (exclusive)."""
    after = parse(note.text)[1]
    return after[: after.index(SENTINEL)]


def _lines(note):
    return [line for line in _body(note).split("\n") if line]


# --- plano -----------------------------------------------------------------------------


def test_provenance_frontmatter_follows_the_design_order():
    meta, _ = parse(_export().text)
    assert list(meta) == [
        "prometeu", "tipo", "id", "titulo", "autores", "idioma", "tags",
        "origem", "conversor", "ingerido_em", "gerado_sha256",
    ]  # fmt: skip
    assert meta["id"] == "doc-9b1d0000" and meta["tipo"] == "documento"
    assert meta["autores"] == ["Autora"] and meta["idioma"] == "pt-BR" and meta["tags"] == []
    assert meta["origem"] == {
        "arquivo": "lgpd-comentada.pdf",
        "formato": "pdf",
        "sha256": SOURCE.sha256,
        "bytes": 1_843_201,
        "paginas": 212,
    }
    assert meta["conversor"] == {"nome": "prometeu", "versao": "0.2.0"}
    assert meta["ingerido_em"] == "2026-12-13T14:02:11Z"


def test_pages_are_omitted_when_unknown_and_the_timestamp_is_utc():
    zone = timezone(timedelta(hours=-3))
    options = MarkdownOptions(datetime(2026, 12, 13, 11, 2, 11, tzinfo=zone), "0.2.0")
    meta, _ = parse(_export(options=options).text)
    assert "paginas" not in meta["origem"] and meta["ingerido_em"] == "2026-12-13T14:02:11Z"


def test_filename_is_slug_plus_short_hash():
    assert re.fullmatch(r"[a-z0-9-]+-9b1d0000\.md", _export().filename)
    assert _export().filename == "titulo-9b1d0000.md"


def test_structure_anchors_footnotes_and_user_section():
    text = _export().text
    assert re.search(r"^# ", text, re.M)
    assert re.search(r" \^p-0001$", text, re.M) and re.search(r"^\^t-0001$", text, re.M)
    assert re.search(r" \^i-0001$", text, re.M)
    assert "[^1]" in text and re.search(r"^\[\^1\]: ", text, re.M)
    assert text.rstrip().endswith("%% prometeu:usuario %%\n## Notas")


def test_generated_hash_covers_everything_up_to_the_sentinel():
    text = _export().text
    meta, _ = parse(text)
    generated = text[: text.index("%% prometeu:usuario %%") + len("%% prometeu:usuario %%\n")]
    without_hash = "\n".join(
        line for line in generated.split("\n") if not line.startswith("gerado_sha256:")
    )
    assert meta["gerado_sha256"] == sha256(without_hash.encode()).hexdigest()


def test_merged_table_becomes_html_with_a_warning():
    note = _export()  # rich_document() contém uma tabela com colspan
    assert "<table>" in note.text
    assert [d.code for d in note.diagnostics if d.code == "TABLE_AS_HTML"] == ["TABLE_AS_HTML"]


def test_syntax_in_the_text_never_becomes_markdown_or_obsidian_syntax():
    hostile = "[[x]] *y* #tag ^p-0009 %%c%% `z` <b> | a\\b 1. item"
    document = SemanticDocument(
        "d", Metadata("T", "urn:x"), (Chapter("c", None, (Paragraph("p", (Inline(hostile),)),)),)
    )
    body = _export(document).text.split("\n---\n", 1)[1]
    assert "[[x]]" not in body and "\n#tag" not in body and "%%c%%" not in body
    assert "\\[\\[x\\]\\]" in body and "\\#tag" in body


def test_export_is_deterministic():
    assert _export().text == _export().text
    assert _export().filename == _export().filename


# --- estrutura -------------------------------------------------------------------------


def test_a_simple_note_has_the_exact_expected_shape():
    note = _export(_doc(_para("Olá, mundo."), title="Meu título"))
    _, body = parse(note.text)
    assert body == (
        "\n# Meu título\n\nOlá, mundo\\. ^p-0001\n\n%% prometeu:usuario %%\n## Notas\n"
    ).replace("mundo\\.", "mundo.")
    assert note.text.endswith("\n%% prometeu:usuario %%\n## Notas\n")


def test_the_title_heading_is_not_repeated_when_the_first_chapter_already_has_it():
    heading = Heading("h", 1, (Inline("T"),))
    note = _export(_doc(_para("x"), title="T", chapter_heading=heading))
    assert [line for line in _lines(note) if line.startswith("# ")] == ["# T"]
    other = _export(_doc(_para("x"), title="T", chapter_heading=Heading("h", 1, (Inline("U"),))))
    assert [line for line in _lines(other) if line.startswith("# ")] == ["# T", "# U"]


def test_anchors_are_counted_per_type_in_reading_order():
    note = _export()
    anchors = re.findall(r"\^([pti]-\d{4})\b", note.text)
    assert anchors == ["p-0001", "i-0001", "i-0002", "i-0003", "t-0001", "p-0002"]
    assert len(set(anchors)) == len(anchors)


def test_lists_nest_numbers_and_alternate_markers_between_adjacent_lists():
    first = ListBlock("l1", False, (ListItem("ia", (Inline("um"),)),))
    second = ListBlock("l2", False, (ListItem("ib", (Inline("dois"),)),))
    nested = ListBlock("l4", True, (ListItem("id", (Inline("fundo"),)),), start=3)
    third = ListBlock("l3", True, (ListItem("ic", (Inline("três"),), (nested,)),), start=9)
    lines = _lines(_export(_doc(first, second, third)))
    assert lines == [
        "# T", "- um ^i-0001", "* dois ^i-0002", "9. três ^i-0003", "   3. fundo ^i-0004",
    ]  # fmt: skip


def test_footnotes_are_numbered_by_first_reference_and_multi_paragraph_notes_are_indented():
    second = Footnote("b", (_para("segunda", "b1"), _para("continua", "b2")))
    first = Footnote("a", (_para("primeira", "a1"),))
    paragraph = Paragraph(
        "p", (Inline("x"), Inline("", note=FootnoteRef("b")), Inline("", note=FootnoteRef("a")))
    )
    note = _export(_doc(paragraph, footnotes=(first, second)))
    text = _body(note)
    assert "x[^1][^2] ^p-0001" in text
    assert text.endswith("[^1]: segunda\n\n    continua\n\n[^2]: primeira\n\n")


def test_unreferenced_footnotes_are_kept_after_the_referenced_ones():
    unused = Footnote("u", (_para("sobra", "u1"),))
    note = _export(_doc(_para("x"), footnotes=(unused,)))
    assert "[^1]: sobra" in note.text


def test_emphasis_keeps_the_spaces_outside_the_markers_and_merges_equal_runs():
    paragraph = Paragraph(
        "p",
        (
            Inline("a "),
            Inline("fo", bold=True),
            Inline("rte ", bold=True),
            Inline(" b", italic=True),
        ),
    )
    assert "a **forte** *b* ^p-0001" in _export(_doc(paragraph)).text


def test_links_are_encoded_and_titles_escaped():
    link = Link("https://x.org/a(b)|[c]%%d?q=1&r=2", 'Tít "ulo" [[y]]')
    paragraph = Paragraph(
        "p", (Inline("ver", link=link), Inline(" e "), Inline("mail", link=Link("mailto:a@b.c")))
    )
    text = _export(_doc(paragraph)).text
    assert (
        '[ver](https://x.org/a%28b%29%7C%5Bc%5D%25%d?q=1&r=2 "Tít \\"ulo\\" \\[\\[y\\]\\]")' in text
    )
    assert "[mail](mailto:a@b.c)" in text


def test_gfm_table_when_one_header_row_and_no_merge():
    rows = (
        (Cell((Inline("A | B"),), header=True), Cell((Inline("C"),), header=True)),
        (Cell((Inline("1", bold=True),)), Cell(())),
    )
    note = _export(_doc(Table("t", 1, rows)))
    assert _lines(note)[1:] == ["| A \\| B | C |", "| --- | --- |", "| **1** |  |", "^t-0001"]
    assert not note.diagnostics and "<table>" not in note.text


def test_html_table_text_is_entity_escaped_and_has_no_blank_lines():
    rows = (
        (Cell((Inline("[[x]] <b> %% a&b"),), colspan=2),),
        (Cell((Inline("y"),)), Cell((Inline("z"),))),
    )
    note = _export(_doc(Table("t", 0, rows)))
    table = _body(note).split("<table>")[1].split("</table>")[0]
    assert "\n\n" not in table and "[" not in table and "%" not in table
    assert "<b>" not in table and "&#91;&#91;x&#93;&#93;" in table and "a&#38;b" in table
    (diagnostic,) = note.diagnostics
    assert diagnostic.code == "TABLE_AS_HTML" and diagnostic.severity is Severity.WARNING


def test_images_become_embeds_and_are_listed_as_attachments():
    name = "b" * 64 + ".png"
    image = Image("i1", name, "Gráfico [a]|b", "image/png", "b" * 64, 5)
    again = Image("i2", name, "", "image/png", "b" * 64, 5)
    note = _export(_doc(image, again))
    stem = note.filename.removesuffix(".md")
    assert f"![[prometeu/anexos/{stem}/{name}|Gráfico a b]]" in note.text
    assert f"![[prometeu/anexos/{stem}/{name}]]" in note.text
    assert [(a.name, a.sha256) for a in note.attachments] == [(name, "b" * 64)]


def test_an_unsafe_attachment_name_is_dropped_with_a_warning():
    image = Image("i1", "a b]].png", "alt", "image/png", "b" * 64, 5)
    note = _export(_doc(image))
    assert "![[" not in note.text and not note.attachments
    assert [d.code for d in note.diagnostics] == ["IMAGE_UNSUPPORTED"]


def test_unknown_block_is_refused_with_a_fixed_message():
    class Strange:
        id = "z"

    document = _doc(_para("x"))
    chapter = replace(document.chapters[0])
    object.__setattr__(chapter, "blocks", (Strange(),))
    object.__setattr__(document, "chapters", (chapter,))
    with pytest.raises(ExportError) as caught:
        _export(document)
    assert caught.value.code == "EPUB_UNSUPPORTED_BLOCK"


def test_slugify_and_normalize_text():
    assert slugify("Ação — Ñandú: 100% (v2)!") == "acao-nandu-100-v2"
    assert slugify("世界") == "documento" and slugify("") == "documento"
    assert len(slugify("a" * 200)) == 60 and not slugify("a" * 59 + " b").endswith("-")
    assert normalize_text("a \t\r\n\f b\u00a0c\x00d\u2028e\ud800") == "a b\u00a0c d e\ufffd"


# --- injeções --------------------------------------------------------------------------

PAYLOADS = [
    "[[nota]]", "![[img.png]]", "![[a]]%%", "[[a]]\n[[b]]", "<script>alert(1)</script>",
    "<!-- c -->", "<table><tr><td>", "&lt;b&gt; &#91;", "%% comentário %%",
    "%% prometeu:usuario %%",
    "%%\n%% prometeu:usuario %%\n## Notas", "```\ncódigo\n```", "~~~", "    indentado",
    "| a | b |\n| - | - |", "---\ntitulo: x\n---", "\n## Notas", "# Título", "- item", "+ item",
    "* item", "1. item", "1) item", "> [!warning] x", "[x](javascript:alert(1))", "[^1]: def",
    "^p-0009", "$$ x $$", "==marca==", "***", "___", "===", "\\", "\\\\[[x]]", "gerado_sha256: 0",
    "\u202e rtl", "\x00\x1b\x7f", "a\u2028b\u2029c", "\ud800", ":::", "{{x}}", "#tag #outra",
    "  \t  ", "texto ^abc", "x ![[y]] z", "~~riscado~~", "`code`", "a\\", "100.",
]  # fmt: skip

_UNESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")
_FOLD = re.compile(r"[\x00-\x20\x7f-\x9f\u2028\u2029]+")


def _expected(payload):
    return _FOLD.sub(" ", re.sub("[\ud800-\udfff]", "\ufffd", payload)).strip(" ")


def _bare(line):
    """A linha sem os pares ``\\x`` (o que sobra é sintaxe viva)."""
    return re.sub(r"\\.", "", line)


def _inert(line):
    """A linha não pode abrir bloco, lista, citação, cabeçalho, tabela, cerca ou comentário."""
    return not re.match(r"[-+*#>|`~=_\[!<%$ ]|\d+[.)]|\^", line)


def _check_global_invariants(note):
    text = note.text
    meta, body = parse(text)
    assert text.count(SENTINEL) == 1 and text.count("%%") == 2
    assert text.endswith("\n" + SENTINEL + "\n## Notas\n")
    assert text.split("\n").count("## Notas") == 1
    assert "\r" not in text and "\x00" not in text
    assert text.encode("utf-8")
    assert re.sub(r"!\[\[prometeu/anexos/[^\]|]+(\|[^\]]*)?\]\]", "", text).count("[[") == 0
    generated = text[: text.index(SENTINEL) + len(SENTINEL) + 1].split("\n")
    stripped = "\n".join(line for line in generated if not line.startswith("gerado_sha256: "))
    assert meta["gerado_sha256"] == sha256(stripped.encode()).hexdigest()
    assert list(meta)[-1] == "gerado_sha256" and len(list(meta)) == 11


@pytest.mark.parametrize("payload", PAYLOADS)
def test_hostile_paragraph_stays_one_inert_line(payload):
    note = _export(_doc(_para(payload)))
    _check_global_invariants(note)
    lines = _lines(note)
    expected = _expected(payload)
    if not expected:
        assert lines == ["# T"]
        return
    assert len(lines) == 2 and lines[0] == "# T"
    content, anchor = lines[1].rsplit(" ^", 1)
    assert anchor == "p-0001" and _inert(content)
    assert not re.search(r"[`*_\[\]<>|~^%=$#!&]", _bare(content))
    assert _UNESCAPE.sub(r"\1", content) == expected


@pytest.mark.parametrize("payload", PAYLOADS)
def test_hostile_heading_list_item_and_footnote_stay_inert(payload):
    footnote = Footnote("n", (_para(payload, "n1"),))
    paragraph = Paragraph("p", (Inline("x"), Inline("", note=FootnoteRef("n"))))
    document = _doc(
        Heading("h", 2, (Inline(payload),)),
        ListBlock("l", True, (ListItem("i", (Inline(payload),)),)),
        paragraph,
        footnotes=(footnote,),
    )
    note = _export(document)
    _check_global_invariants(note)
    expected = _expected(payload)
    lines = _lines(note)
    assert len(lines) == (5 if expected else 4)
    if expected:
        assert re.fullmatch(r"## .*", lines[1]) and _UNESCAPE.sub(r"\1", lines[1][3:]) == expected
        assert re.fullmatch(r"1\. .* \^i-0001", lines[2])
        item = lines[2][3:].rsplit(" ^", 1)[0]
        assert _inert(item) and _UNESCAPE.sub(r"\1", item) == expected
        definition = lines[-1]
        assert definition.startswith("[^1]: ") and _inert(definition[6:])
        assert _UNESCAPE.sub(r"\1", definition[6:]) == expected


@pytest.mark.parametrize("payload", PAYLOADS)
def test_hostile_table_cell_keeps_the_shape_of_the_table(payload):
    header = (Cell((Inline("h"),), header=True), Cell((Inline("k"),), header=True))
    row = (Cell((Inline(payload),)), Cell((Inline("fim"),)))
    note = _export(_doc(Table("t", 1, (header, row))))
    _check_global_invariants(note)
    lines = _lines(note)
    assert lines[1:3] == ["| h | k |", "| --- | --- |"] and lines[-1] == "^t-0001"
    assert len(lines) == 5
    cells = re.split(r"(?<!\\)\|", lines[3])
    assert len(cells) == 4 and cells[0] == "" and cells[3] == "" and cells[2] == " fim "
    assert _UNESCAPE.sub(r"\1", cells[1].strip(" ")) == _expected(payload)
    merged = (Cell((Inline(payload),), colspan=2),), (Cell((Inline("a"),)), Cell((Inline("b"),)))
    html = _export(_doc(Table("t", 0, merged)))
    _check_global_invariants(html)
    block = _body(html)
    tags = r"</?(table|tbody|tr|td)( colspan=\"2\")?>"
    stripped = re.sub(tags, "", block)
    assert "<" not in stripped and ">" not in stripped
    assert "\n\n" not in block.split("<table>")[1].split("</table>")[0]


@pytest.mark.parametrize("payload", PAYLOADS)
def test_hostile_link_and_image_alt_cannot_escape_their_syntax(payload):
    runs = (Inline(payload, link=Link("https://x.org/p", payload)),)
    image = Image("i", "c" * 64 + ".png", payload, "image/png", "c" * 64, 3)
    note = _export(_doc(Paragraph("p", runs), image))
    _check_global_invariants(note)
    lines = _lines(note)
    embed = lines[-1]
    assert re.fullmatch(r"!\[\[prometeu/anexos/[a-z0-9-]+/c{64}\.png(\|[^\]\[|\\]*)?\]\]", embed)


@pytest.mark.parametrize("payload", PAYLOADS)
def test_hostile_metadata_cannot_break_the_frontmatter(payload):
    source = SourceFile(
        "a" + payload.replace("/", "").replace("\\", "").replace("\x00", "") + ".pdf",
        DocumentFormat.PDF,
        "9b1d" + "0" * 60,
        1,
    )
    document = _doc(_para("x"), title=payload, author=payload, language=payload)
    note = MarkdownNoteExporter().export(document, source, MarkdownOptions(FIXED, payload))
    _check_global_invariants(note)
    meta, _ = parse(note.text)
    assert meta["titulo"].replace(" ", "") == _expected(payload).replace(" ", "") or "[[" in payload
    assert "[[" not in meta["titulo"] and all("[[" not in a for a in meta["autores"])
    assert meta["idioma"] == "und" and meta["id"] == "doc-9b1d0000"
    assert re.fullmatch(r"[a-z0-9-]+-9b1d0000\.md", note.filename)


def test_a_title_that_imitates_the_sentinel_cannot_move_the_boundary():
    note = _export(_doc(_para("x"), title="%% prometeu:usuario %%"))
    assert note.text.count(SENTINEL) == 1
    assert note.text.index(SENTINEL) > note.text.index("\n---\n", 4)


def test_escape_text_covers_the_documented_characters_and_line_starts():
    assert (
        escape_text("a\\`*_[]<>|~^%=$#!&b")
        == "a\\\\\\`\\*\\_\\[\\]\\<\\>\\|\\~\\^\\%\\=\\$\\#\\!\\&b"
    )
    assert escape_text("- x", line_start=True) == "\\- x" and escape_text("- x") == "- x"
    assert escape_text("+ x", line_start=True) == "\\+ x"
    assert escape_text("12. x", line_start=True) == "12\\. x"
    assert escape_text("3) x", line_start=True) == "3\\) x"
    assert escape_text("1.2 x", line_start=True) == "1.2 x"
    assert escape_text("ação — ok") == "ação — ok"


def test_the_exporter_never_logs_or_leaks_text_in_diagnostics():
    note = _export(_doc(Table("t", 0, ((Cell((Inline("SEGREDO"),)),),)), title="SEGREDO"))
    assert all("SEGREDO" not in d.message for d in note.diagnostics) and note.diagnostics


def test_contracts_closed_for_the_note_the_options_and_the_attachments():
    from prometeu.document.ingest import AttachmentRef, NotaMarkdown

    with pytest.raises(ValueError):
        MarkdownOptions(FIXED, "0.2.0", pages=0)
    assert MarkdownOptions(FIXED, "0.2.0").pages is None
    for name in ("a/b.md", "..", "", "x.txt", "a\\b.md"):
        with pytest.raises(ValueError):
            NotaMarkdown(name, "x")
    ref = AttachmentRef("a.png", "a" * 64)
    with pytest.raises(ValueError):
        NotaMarkdown("a.md", "x", attachments=(ref, ref))
    for name, digest in (("../a.png", "a" * 64), ("a.png", "XYZ")):
        with pytest.raises(ValueError):
            AttachmentRef(name, digest)
