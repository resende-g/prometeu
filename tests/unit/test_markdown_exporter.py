import html
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote

import pytest
from tests.support.semantic import rich_document

from prometeu.document.contracts import ExportError, Severity
from prometeu.document.ingest import (
    AttachmentRef,
    DocumentFormat,
    MarkdownOptions,
    NotaMarkdown,
    SourceFile,
)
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
from prometeu.markdown import exporter
from prometeu.markdown.exporter import (
    ESCAPABLE,
    SENTINEL,
    MarkdownNoteExporter,
    escape_text,
    normalize_text,
    slugify,
    verify_generated_hash,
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


def test_generated_hash_covers_everything_up_to_the_sentinel_except_tags():
    text = _export().text
    meta, _ = parse(text)
    generated = text[: text.index("%% prometeu:usuario %%") + len("%% prometeu:usuario %%\n")]
    without_hash = "\n".join(
        line for line in generated.split("\n") if not line.startswith(("gerado_sha256:", "tags:"))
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
        '[ver](https://x.org/a%28b%29%7C%5Bc%5D%25%25d?q=1&r=2 "Tít \\"ulo\\" \\[\\[y\\]\\]")'
        in text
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
    assert caught.value.code == "MARKDOWN_UNSUPPORTED_BLOCK"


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
    "http://x.org/a", "HTTPS://X.ORG", "ftp://x", "www.x.org", "WWW.X.ORG", "a@b.com",
    "mailto:a@b.com", "(http://x)", "a\u200bb\ufeffc", "\u00ad\u2060 x", "file:///etc/passwd",
]  # fmt: skip

_UNESCAPE = re.compile(r"\\([" + re.escape("".join(sorted(ESCAPABLE))) + r"])")
_FOLD = re.compile(r"[\x00-\x20\x7f-\x9f\u2028\u2029]+")
_TAG = re.compile(r"<[^>]*>")
_CF = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff]")


def _expected(payload):
    fixed = _CF.sub("", re.sub("[\ud800-\udfff]", "\ufffd", payload))
    return _FOLD.sub(" ", fixed).strip(" ")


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
    stripped = "\n".join(
        line for line in generated if not line.startswith(("gerado_sha256: ", "tags: "))
    )
    assert meta["gerado_sha256"] == sha256(stripped.encode()).hexdigest()
    assert verify_generated_hash(text)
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
    as_html = _export(_doc(Table("t", 0, merged)))
    _check_global_invariants(as_html)
    block = _body(as_html)
    tags = r"</?(table|tbody|tr|td)( colspan=\"2\")?>"
    stripped = re.sub(tags, "", block)
    assert "<" not in stripped and ">" not in stripped
    assert "\n\n" not in block.split("<table>")[1].split("</table>")[0]
    (cell,) = re.findall(r'<td colspan="2">(.*?)</td>', block)
    assert html.unescape(cell) == _expected(payload)
    assert not re.search(r"://|(?i:www\.)|@", cell)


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
    assert meta["titulo"].replace(" ", "") == _expected(payload).replace(" ", "")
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


# --- href hostil (item 1) ---------------------------------------------------------------

HOSTILE_HREFS = ["%<", '%"', "%[x", "%%", "%", "%2", "%%%", ")", " ", "<", ">", "|", "]]", "\\"]


def _link(href):
    link = Link("http://a/x")
    object.__setattr__(
        link, "href", "http://a/" + href
    )  # o modelo recusa espaço; o exportador não confia
    return link


def _unquoted_percent(body):
    return re.findall(r"(?<!\\)%(?![0-9A-Fa-f]{2})", body)


@pytest.mark.parametrize("href", HOSTILE_HREFS)
def test_a_hostile_href_never_injects_percent_comments_in_gfm_or_html(href):
    link = _link(href)
    gfm = _export(_doc(Paragraph("p", (Inline("ver", link=link),))))
    merged = ((Cell((Inline("ver", link=link),), colspan=2),), (Cell((Inline("a"),)), Cell(())))
    table = _export(_doc(Table("t", 0, merged)))
    for note in (gfm, table):
        _check_global_invariants(note)  # exatamente 2 "%%": os da sentinela
        body = _body(note)
        assert not _unquoted_percent(body) and "%%" not in body
    target = re.search(r"\]\(([^)]*)\)", _body(gfm)).group(1)
    assert not re.search(r'[ <>|\[\]\\")]', target) and unquote(target) == link.href
    anchor = re.search(r'<a href="([^"]*)">', _body(table)).group(1)
    assert not re.search(r"[ <>|\[\]\\\")]", anchor) and unquote(anchor) == link.href


def test_href_keeps_valid_percent_escapes_and_encodes_control_characters():
    link = Link("http://a/%41%2f")
    object.__setattr__(link, "href", "http://a/%41%2f\u2028\u202e\x00\n")
    text = _export(_doc(Paragraph("p", (Inline("x", link=link),)))).text
    assert "(http://a/%41%2f%E2%80%A8%E2%80%AE%00%0A)" in text


# --- código de erro e profundidade (item 2) ---------------------------------------------


def _nested(depth):
    block = ListBlock("l0", False, (ListItem("i0", (Inline("x"),)),))
    for level in range(1, depth):
        block = ListBlock(f"l{level}", False, (ListItem(f"i{level}", (Inline("x"),), (block,)),))
    return block


def _with_blocks(*blocks):
    document = _doc(_para("x"))
    chapter = replace(document.chapters[0])
    object.__setattr__(chapter, "blocks", tuple(blocks))
    object.__setattr__(document, "chapters", (chapter,))
    return document


def test_lists_up_to_the_serialization_depth_are_exported_and_deeper_ones_refused():
    assert len(_lines(_export(_with_blocks(_nested(32))))) == 33
    with pytest.raises(ExportError) as caught:
        _export(_with_blocks(_nested(33)))
    assert caught.value.code == "MARKDOWN_UNSUPPORTED_BLOCK"


def test_absurdly_deep_lists_are_refused_without_recursion():
    with pytest.raises(ExportError) as caught:
        _export(_with_blocks(_nested(5000)))
    assert caught.value.code == "MARKDOWN_UNSUPPORTED_BLOCK" and "Lista" in str(caught.value)


# --- Unicode no corpo (item 3) ----------------------------------------------------------


def test_format_characters_are_removed_from_the_body_and_the_metadata():
    assert normalize_text("a\u202eb\u200bc\ufeffd\u00ade\U000e0041f") == "abcdef"
    assert normalize_text("a \u200b b") == "a b" and normalize_text("a\u200bb") == "ab"
    assert normalize_text("\u200d") == ""
    note = _export(_doc(_para("x\u202ey\u200bz\ufeff"), title="t\u202eitulo\ufeff"))
    assert not re.search("[\u202e\u200b\ufeff]", note.text)
    assert "xyz ^p-0001" in note.text and parse(note.text)[0]["titulo"] == "titulo"


def test_the_source_never_contains_literal_line_separators():
    source = Path(exporter.__file__).read_text(encoding="utf-8")
    assert "\u2028" not in source and "\u2029" not in source
    assert normalize_text("a\u2028b\u2029c") == "a b c"


# --- nomes de anexo (item 4) ------------------------------------------------------------

BAD_NAMES = [
    "con.png", "CON.png", "nul.PNG", "Aux.jpg", "prn.gif", "com1.webp", "COM9.png", "lpt1.png",
    "lpt9.jpeg", "con.x.png", "a.png.", "a.png ", "a.txt", "a.svg", "a", ".png", "a..png",
    "a b.png", "-a.png", "a.png\n", "é.png", "a" * 250 + ".png",
]  # fmt: skip


@pytest.mark.parametrize("name", BAD_NAMES)
def test_unsafe_attachment_names_are_refused_by_the_exporter_and_by_the_contract(name):
    with pytest.raises(ValueError):
        AttachmentRef(name, "b" * 64)
    image = Image("i", "x.png", "alt", "image/png", "b" * 64, 5)
    object.__setattr__(image, "attachment", name)
    note = _export(_doc(image))
    assert "![[" not in note.text and not note.attachments
    assert [d.code for d in note.diagnostics] == ["IMAGE_UNSUPPORTED"]


@pytest.mark.parametrize(
    "name", ["a.png", "A.PNG", "x.jpg", "x.JPEG", "g.gif", "w.webp", "console.png", "com10.png"]
)
def test_image_attachment_names_are_accepted(name):
    assert AttachmentRef(name, "b" * 64).name == name
    image = Image("i", name, "", "image/png", "b" * 64, 5)
    assert [a.name for a in _export(_doc(image)).attachments] == [name]


def test_attachments_are_deduplicated_ignoring_case_and_never_collide():
    one = Image("i1", "A" * 64 + ".png", "", "image/png", "b" * 64, 5)
    same = Image("i2", "a" * 64 + ".PNG", "", "image/png", "b" * 64, 5)
    other = Image("i3", "a" * 64 + ".png", "", "image/png", "c" * 64, 5)
    note = _export(_doc(one, same))
    assert [a.name for a in note.attachments] == ["A" * 64 + ".png"]
    assert note.text.count("![[") == 2 and note.text.count("A" * 64 + ".png") == 2
    clash = _export(_doc(one, other))
    assert [a.name for a in clash.attachments] == ["A" * 64 + ".png"]
    assert [d.code for d in clash.diagnostics] == ["IMAGE_UNSUPPORTED"]
    ref_a, ref_b = AttachmentRef("a.png", "a" * 64), AttachmentRef("A.PNG", "a" * 64)
    with pytest.raises(ValueError):
        NotaMarkdown("a.md", "x", attachments=(ref_a, ref_b))


# --- alt (itens 5 e 6) ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("alt", "shown"),
    [("100", "imagem 100"), (" 100 ", "imagem 100"), ("100x200", "imagem 100x200"),
     ("7X9", "imagem 7X9"), ("10 0", "10 0"), ("100px", "100px"), ("Fig 1", "Fig 1")],
)  # fmt: skip
def test_a_numeric_alt_is_prefixed_so_obsidian_does_not_resize_the_image(alt, shown):
    image = Image("i", "b" * 64 + ".png", alt, "image/png", "b" * 64, 5)
    note = _export(_doc(image))
    assert f".png|{shown}]]" in note.text


def test_the_alt_of_a_dropped_image_is_kept_as_an_escaped_paragraph():
    bad = Image("i1", "x.png", "Legenda [x] *y* http://z", "image/png", "b" * 64, 5)
    object.__setattr__(bad, "attachment", "a b]].png")
    mute = Image("i2", "x.png", "  ", "image/png", "b" * 64, 5)
    object.__setattr__(mute, "attachment", "con.png")
    note = _export(_doc(bad, _para("depois"), mute))
    assert _lines(note) == [
        "# T", "Legenda \\[x\\] \\*y\\* http\\://z ^p-0001", "depois ^p-0002",
    ]  # fmt: skip
    assert [(d.code, d.count) for d in note.diagnostics] == [("IMAGE_UNSUPPORTED", 2)]


@pytest.mark.parametrize("payload", PAYLOADS)
def test_the_alt_of_a_dropped_image_stays_one_inert_line(payload):
    image = Image("i", "x.png", payload, "image/png", "b" * 64, 5)
    object.__setattr__(image, "attachment", "con.png")
    note = _export(_doc(image))
    _check_global_invariants(note)
    lines = _lines(note)
    expected = _expected(payload)
    if not expected:
        assert lines == ["# T"]
        return
    assert len(lines) == 2
    content, anchor = lines[1].rsplit(" ^", 1)
    assert anchor == "p-0001" and _inert(content)
    assert _UNESCAPE.sub(r"\1", content) == expected


# --- autolink (item 7) ------------------------------------------------------------------

AUTOLINKS = [
    "http://x", "https://a.b/c?d=e#f", "HTTP://X", "ftp://x", "www.x.com", "WWW.X.COM", "a@b.com",
    "mailto:a@b.com", "(http://x)", "x http://a y www.b.c z@w.v", "a://b", "file:///etc",
]  # fmt: skip


@pytest.mark.parametrize("text", AUTOLINKS)
def test_text_that_looks_like_an_autolink_is_neutralised_and_loses_nothing(text):
    escaped = escape_text(text)
    assert _UNESCAPE.sub(r"\1", escaped) == text
    assert not re.search(r"(?<!\\):(?=//)|(?i:www)(?<!\\)\.|(?<!\\)@", escaped.replace("\\\\", ""))
    note = _export(_doc(_para(text)))
    (line,) = [line for line in _lines(note) if not line.startswith("#")]
    assert _UNESCAPE.sub(r"\1", line.rsplit(" ^", 1)[0]) == text
    rows = ((Cell((Inline(text),), colspan=2),), (Cell((Inline("a"),)), Cell((Inline("b"),))))
    cell = re.search(r'<td colspan="2">(.*?)</td>', _body(_export(_doc(Table("t", 0, rows)))))
    assert html.unescape(cell.group(1)) == text
    assert not re.search(r"://|(?i:www\.)|@", cell.group(1))


# --- ênfase e pontuação (item 8) --------------------------------------------------------


def _para_line(*runs):
    return _lines(_export(_doc(Paragraph("p", tuple(runs)))))[1].rsplit(" ^", 1)[0]


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        ((Inline("(x)", bold=True), Inline("y")), "<strong>(x)</strong>y"),
        ((Inline("a"), Inline("(x)", italic=True), Inline("y")), "a<em>(x)</em>y"),
        ((Inline("(x)", bold=True, italic=True),), "<strong><em>(x)</em></strong>"),
        ((Inline("x.", bold=True), Inline("y")), "<strong>x.</strong>y"),
        ((Inline("\u2003x", italic=True),), "<em>\u2003x</em>"),
        ((Inline("a*", bold=True), Inline("b")), "<strong>a\\*</strong>b"),
        ((Inline("ver", bold=True, link=Link("https://x.org")),), "<strong>[ver](https://x.org)</strong>"),
        ((Inline("a", bold=True), Inline("b", italic=True)), "**a**<em>b</em>"),
        ((Inline("forte", bold=True), Inline("y")), "**forte**y"),
        ((Inline("x", italic=True), Inline(" y ", bold=True)), "*x* **y**"),
        ((Inline("(x)"),), "(x)"),
    ],
)  # fmt: skip
def test_emphasis_uses_html_when_the_commonmark_flanking_rule_would_fail(runs, expected):
    assert _para_line(*runs) == expected


def test_emphasis_never_leaves_a_dangling_marker_next_to_punctuation():
    for text in ("(x)", "x)", "(x", '"x"', "x!", "¿x?", "x—", "«x»", "$x", "x€", "+x", "x|y|"):
        line = _para_line(Inline("a"), Inline(text, bold=True), Inline("b"))
        assert "**" not in line or re.fullmatch(r"a\*\*[A-Za-z0-9\\ ]+\*\*b", line), line


# --- propriedades de runs misturados (item 11) ------------------------------------------


def test_mixed_runs_keep_text_link_text_target_and_title_in_gfm_and_in_html():
    link = Link("https://x.org/a(b)?q=1&r=[2]", 'Tít "ulo" (1) [[y]]')
    runs = (
        Inline("Texto *a* "),
        Inline("forte [[x]]", bold=True),
        Inline(" e "),
        Inline("it#tag", italic=True),
        Inline(" "),
        Inline("rótulo|do_link", link=link),
        Inline(" ", bold=True),
        Inline("(fim)", bold=True, link=link),
        Inline("", note=FootnoteRef("n")),
        Inline(" <b> http://x.org"),
    )
    note = _export(_doc(Paragraph("p", runs), footnotes=(Footnote("n", (_para("nota", "n1"),)),)))
    line = _lines(note)[1].rsplit(" ^", 1)[0]
    pattern = r'\[((?:[^\]\\]|\\.)*)\]\(([^ )]*)(?: "((?:[^"\\]|\\.)*)")?\)'
    scan = r"\\.|" + pattern
    found = [m for m in re.finditer(scan, line) if m.group(1) is not None]
    labels = [(m.group(1), m.group(2), m.group(3)) for m in found]
    encoded = "https://x.org/a%28b%29?q=1&r=%5B2%5D"
    assert [(_UNESCAPE.sub(r"\1", a), b, _UNESCAPE.sub(r"\1", c)) for a, b, c in labels] == [
        ("rótulo|do_link", encoded, 'Tít "ulo" (1) [[y]]'),
        ("(fim)", encoded, 'Tít "ulo" (1) [[y]]'),
    ]
    plain = re.sub(scan, lambda m: m.group() if m.group(1) is None else m.group(1), line)
    plain = re.sub(r"\\(.)|\*+|</?(?:strong|em)>|\[\^1\]", lambda m: m.group(1) or "", plain)
    assert plain == "Texto *a* forte [[x]] e it#tag rótulo|do_link (fim) <b> http://x.org"
    rows = ((Cell(runs[:-2] + (runs[-1],), colspan=2),), (Cell((Inline("a"),)), Cell(())))
    cell = re.search(r'<td colspan="2">(.*?)</td>', _body(_export(_doc(Table("t", 0, rows)))))
    assert cell
    anchors = re.findall(r'<a href="([^"]*)" title="([^"]*)">((?:(?!</a>).)*)</a>', cell.group(1))

    def decoded(href, title, label):
        return (
            unquote(html.unescape(href)),
            html.unescape(title),
            html.unescape(_TAG.sub("", label)),
        )

    assert [decoded(*anchor) for anchor in anchors] == [
        (link.href, 'Tít "ulo" (1) [[y]]', "rótulo|do_link"),
        (link.href, 'Tít "ulo" (1) [[y]]', "(fim)"),
    ]
    text = html.unescape(re.sub(r"<[^>]*>", "", cell.group(1)))
    assert text == "Texto *a* forte [[x]] e it#tag rótulo|do_link (fim) <b> http://x.org"


def test_every_backslash_escape_emitted_is_in_the_documented_set():
    for payload in PAYLOADS + AUTOLINKS + ["- 1. + x", "1) y", "a\\b\\\\c"]:
        for line_start in (True, False):
            escaped = escape_text(normalize_text(payload), line_start=line_start)
            assert all(match in ESCAPABLE for match in re.findall(r"\\(.)", escaped))
            assert _UNESCAPE.sub(r"\1", escaped) == normalize_text(payload)


def test_unescape_regex_is_built_from_the_documented_escape_set_only():
    assert "q" not in ESCAPABLE and "\\" in ESCAPABLE and ":" in ESCAPABLE
    assert _UNESCAPE.sub(r"\1", "\\q\\*") == "\\q*"  # \q não é escape do escritor


# --- hash sem tags (item 10) ------------------------------------------------------------


def test_verify_generated_hash_accepts_the_untouched_note_and_edits_of_notes_and_tags():
    text = _export().text
    assert verify_generated_hash(text)
    assert verify_generated_hash(text + "\nanotação minha %% [[x]] #y\n")
    assert verify_generated_hash(text.replace("tags: []", "tags: [lgpd, privacidade]"))
    assert verify_generated_hash(text.replace("tags: []", "tags:\n  - lgpd\n  - jurídico/x"))
    assert verify_generated_hash(text.replace("tags: []", "tags:"))
    assert verify_generated_hash(text.replace("tags: []", 'tags:\n  - "a b"\n  - c'))


def test_verify_generated_hash_rejects_edits_of_the_generated_part():
    text = _export().text
    assert not verify_generated_hash(text.replace("Texto", "Texta", 1))
    assert not verify_generated_hash(text.replace('titulo: "Título"', 'titulo: "Outro"'))
    assert not verify_generated_hash(text.replace("tipo: documento", "tipo: norma"))
    stored = parse(text)[0]["gerado_sha256"]
    assert not verify_generated_hash(text.replace(stored, "f" * 64))
    assert not verify_generated_hash(text.replace(SENTINEL, "%% outro %%"))
    meta, _ = parse(text)
    without_hash = "\n".join(
        line for line in text.split("\n") if not line.startswith("gerado_sha256:")
    )
    assert meta["gerado_sha256"] and not verify_generated_hash(without_hash)


def test_verify_generated_hash_refuses_crlf_and_bom_with_the_frontmatter_code():
    text = _export().text
    for bad in (text.replace("\n", "\r\n"), "\ufeff" + text, "x" + text):
        with pytest.raises(ExportError) as caught:
            verify_generated_hash(bad)
        assert caught.value.code == "MARKDOWN_FRONTMATTER_INVALID"


def test_the_hash_is_independent_of_the_tags_the_exporter_wrote():
    plain = _export().text
    tagged = plain.replace("tags: []", "tags: [a]")
    assert parse(plain)[0]["gerado_sha256"] == parse(tagged)[0]["gerado_sha256"]


def test_scalars_that_start_with_a_digit_or_are_not_ascii_are_quoted_in_the_note():
    text = _export().text
    assert 'ingerido_em: "2026-12-13T14:02:11Z"\n' in text
    assert re.search(r'^  sha256: "9b1d0{60}"$', text, re.M)
    assert "  bytes: 1843201\n" in text and "  paginas: 212\n" in text
    ação = _export(_doc(_para("x"), title="Ação", author="José"), source=SOURCE).text
    assert 'titulo: "Ação"\n' in ação and 'autores: ["José"]\n' in ação
