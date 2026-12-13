"""Documento semântico sintético com todos os tipos de bloco e inline."""

from prometeu.document.model import (
    Cell,
    Chapter,
    Footnote,
    FootnoteRef,
    Heading,
    Image,
    Inline,
    LineOrigin,
    Link,
    ListBlock,
    ListItem,
    Metadata,
    Paragraph,
    SemanticDocument,
    SourceReference,
    Table,
)


def rich_document() -> SemanticDocument:
    note = Footnote("n1", (Paragraph("n1-p1", (Inline("Nota de rodapé."),)),))
    intro = Paragraph(
        "p1",
        (
            Inline("Texto "),
            Inline("forte", bold=True),
            Inline(" e "),
            Inline("itálico", italic=True, source=SourceReference((LineOrigin(1, "p1-l1"),))),
            Inline(" com "),
            Inline("link", link=Link("https://exemplo.org/a", "Título")),
            Inline("", note=FootnoteRef("n1")),
        ),
        SourceReference((LineOrigin(1, "p1-l1"),)),
    )
    nested = ListBlock("l2", True, (ListItem("l2-i1", (Inline("filho"),)),), start=3)
    items = ListBlock(
        "l1",
        False,
        (
            ListItem("l1-i1", (Inline("um"),), (nested,)),
            ListItem("l1-i2", (Inline("dois"),)),
        ),
    )
    table = Table(
        "t1",
        1,
        (
            (Cell((Inline("A"),), colspan=2, header=True),),
            (Cell((Inline("x"),), rowspan=2), Cell((Inline("y"),))),
            (Cell((Inline("z", bold=True),)),),
        ),
    )
    image = Image("im1", "figura-1.png", "Texto alternativo", "image/png", "a" * 64, 10)
    chapter = Chapter(
        "c1",
        Heading("c1-h", 1, (Inline("Capítulo"),), confidence=0.9, reasons=("tamanho",)),
        (
            intro,
            Heading("h2", 2, (Inline("Seção"),)),
            Heading("h6", 6, (Inline("Fundo"),)),
            items,
            table,
            image,
        ),
    )
    return SemanticDocument(
        "doc-1",
        Metadata("Título", "urn:x", "pt-BR", "Autora"),
        (chapter, Chapter("c2", None, (Paragraph("p2", (Inline("Fim."),)),))),
        (note,),
    )
