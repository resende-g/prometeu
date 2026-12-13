from datetime import UTC, datetime

import pytest

from prometeu.document.contracts import ExportError, ExportOptions
from prometeu.document.model import (
    Cell,
    Chapter,
    Footnote,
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
from prometeu.epub.builder import EPUBBuilder

BLOCKS = [
    ListBlock("l", False, (ListItem("li", (Inline("a"),)),)),
    Table("t", 0, ((Cell((Inline("a"),)),),)),
    Image("im", "f.png", "alt", "image/png", "a" * 64, 1),
    Heading("h4", 4, (Inline("Nível 4"),)),
]


def _export(tmp_path, document):
    EPUBBuilder().export(document, tmp_path / "o.epub", ExportOptions(datetime.now(UTC)))


@pytest.mark.parametrize(
    "block", BLOCKS, ids=lambda b: type(b).__name__ + str(getattr(b, "level", ""))
)
def test_new_blocks_are_refused_not_silently_dropped(tmp_path, block):
    document = SemanticDocument("d", Metadata("T", "urn:x"), (Chapter("c", None, (block,)),))
    with pytest.raises(ExportError) as caught:
        _export(tmp_path, document)
    assert caught.value.code == "EPUB_UNSUPPORTED_BLOCK"
    assert not (tmp_path / "o.epub").exists()


def test_footnotes_are_refused(tmp_path):
    note = Footnote("n", (Paragraph("np", (Inline("Nota."),)),))
    document = SemanticDocument("d", Metadata("T", "urn:x"), (), (note,))
    with pytest.raises(ExportError) as caught:
        _export(tmp_path, document)
    assert caught.value.code == "EPUB_UNSUPPORTED_BLOCK"


def test_inline_link_is_refused(tmp_path):
    paragraph = Paragraph("p", (Inline("texto", link=Link("https://x.org")),))
    document = SemanticDocument("d", Metadata("T", "urn:x"), (Chapter("c", None, (paragraph,)),))
    with pytest.raises(ExportError) as caught:
        _export(tmp_path, document)
    assert caught.value.code == "EPUB_UNSUPPORTED_INLINE"


def test_inline_footnote_reference_is_refused(tmp_path):
    # O modelo exige a nota para a referência existir, e `document.footnotes` é recusado antes
    # da checagem de inline: o ramo EPUB_UNSUPPORTED_INLINE para `note` é inalcançável.
    from prometeu.document.model import FootnoteRef

    paragraph = Paragraph("p", (Inline("", note=FootnoteRef("n")),))
    note = Footnote("n", (Paragraph("np", (Inline("Nota."),)),))
    document = SemanticDocument(
        "d", Metadata("T", "urn:x"), (Chapter("c", None, (paragraph,)),), (note,)
    )
    with pytest.raises(ExportError) as caught:
        _export(tmp_path, document)
    assert caught.value.code == "EPUB_UNSUPPORTED_BLOCK"
    assert not (tmp_path / "o.epub").exists()
