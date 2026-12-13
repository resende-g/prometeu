import pytest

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


def cell(text: str, **kwargs) -> Cell:
    return Cell((Inline(text),), **kwargs)


def test_headings_2_to_6_are_valid_in_blocks_and_h1_is_still_forbidden_there():
    for level in range(2, 7):
        Heading(f"h{level}", level, (Inline("x"),))
    for level in (0, 7):
        with pytest.raises(ValueError):
            Heading("h", level, (Inline("x"),))
    with pytest.raises(ValueError):
        Chapter("c", None, (Heading("h", 1, (Inline("x"),)),))


def test_table_grid_must_be_rectangular_considering_spans():
    Table("t1", 1, ((cell("A", colspan=2),), (cell("x"), cell("y"))))
    Table("t2", 0, ((cell("a", rowspan=2), cell("b")), (cell("c"),)))
    with pytest.raises(ValueError):
        Table("t3", 0, ((cell("a"), cell("b")), (cell("c"),)))  # irregular
    with pytest.raises(ValueError):
        Table("t4", 0, ((cell("a", rowspan=3),), (cell("b"),)))  # rowspan estoura
    with pytest.raises(ValueError):
        Table("t5", 3, ((cell("a"),),))  # header > linhas
    with pytest.raises(ValueError):
        cell("x", colspan=0)


def test_table_rejects_overlap_and_overflow():
    with pytest.raises(ValueError):  # a segunda linha passa da largura
        Table("t6", 0, ((cell("a"),), (cell("b"), cell("c"))))
    with pytest.raises(ValueError):  # colspan invade célula com rowspan
        Table("t7", 0, ((cell("a", rowspan=2), cell("b")), (cell("c", colspan=2),)))
    with pytest.raises(ValueError):
        Table("t8", 0, ())


def test_link_accepts_only_safe_schemes_and_note_ref_must_resolve():
    Link("https://exemplo.org/a")
    Link("mailto:a@b.org")
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "a b"):
        with pytest.raises(ValueError):
            Link(bad)
    note = Footnote("n1", (Paragraph("pn1", (Inline("Nota."),)),))
    ok = Paragraph("p1", (Inline("Texto"), Inline("", note=FootnoteRef("n1"))))
    SemanticDocument("d", Metadata("T", "urn:x"), (Chapter("c", None, (ok,)),), (note,))
    with pytest.raises(ValueError):
        SemanticDocument("d", Metadata("T", "urn:x"), (Chapter("c", None, (ok,)),), ())
    with pytest.raises(ValueError):
        Inline("texto", note=FootnoteRef("n1"))


def test_ids_must_be_unique_across_all_block_kinds():
    item = ListItem("i1", (Inline("a"),))
    with pytest.raises(ValueError):
        SemanticDocument(
            "d",
            Metadata("T", "urn:x"),
            (Chapter("c", None, (ListBlock("i1", False, (item,)),)),),
        )


def test_image_attachment_name_is_a_bare_safe_filename():
    Image("im1", "figura-1.png", "Texto alternativo", "image/png", "a" * 64, 10)
    for bad in ("../x.png", "a/b.png", "a\\b.png", "", "x\x00.png"):
        with pytest.raises(ValueError):
            Image("im2", bad, "", "image/png", "a" * 64, 10)
    with pytest.raises(ValueError):
        Image("im3", "a.svg", "", "image/svg+xml", "a" * 64, 10)
    with pytest.raises(ValueError):
        Image("im4", "a.png", "", "image/png", "A" * 64, 10)
    with pytest.raises(ValueError):
        Image("im5", "a.png", "", "image/png", "a" * 64, 0)


def test_list_requires_items_and_nested_list_ids_are_checked():
    with pytest.raises(ValueError):
        ListBlock("l", False, ())
    inner = ListBlock("dup", False, (ListItem("a", (Inline("x"),)),))
    outer = ListBlock("o", False, (ListItem("dup", (Inline("y"),), (inner,)),))
    with pytest.raises(ValueError):
        SemanticDocument("d", Metadata("T", "urn:x"), (Chapter("c", None, (outer,)),))
