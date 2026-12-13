"""JSON do `SemanticDocument`: ida e volta exata, com limite de bytes e erro estável.

Só estruturas de dados (sem pickle). `from_data` valida tipos campo a campo; as
invariantes semânticas ficam nos `__post_init__` do modelo.
"""

import json
from typing import Any

from prometeu.document.contracts import Diagnostic, ExtractionError, Severity
from prometeu.document.model import (
    Block,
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

_INVALID = "Documento serializado inválido."
_ERRORS = (
    KeyError,
    TypeError,
    ValueError,
    RecursionError,
    AttributeError,
    OverflowError,
    IndexError,
    MemoryError,
)

MAX_LIST_DEPTH = 32  # níveis de listas aninhadas aceitos na leitura (a lista raiz é o nível 1)

_ROOT_KEYS = frozenset({"id", "metadata", "chapters", "footnotes"})
_META_KEYS = frozenset({"title", "identifier", "language", "author"})
_CHAPTER_KEYS = frozenset({"id", "heading", "blocks"})
_FOOTNOTE_KEYS = frozenset({"id", "blocks"})
_INLINE_KEYS = frozenset({"text", "bold", "italic", "source", "link", "note"})
_LINK_KEYS = frozenset({"href", "title"})
_HEADING_KEYS = frozenset({"t", "id", "level", "runs", "source", "confidence", "reasons"})
_PARAGRAPH_KEYS = frozenset({"t", "id", "runs", "source"})
_LIST_KEYS = frozenset({"t", "id", "ordered", "start", "items"})
_ITEM_KEYS = frozenset({"id", "runs", "children"})
_TABLE_KEYS = frozenset({"t", "id", "header_rows", "rows"})
_CELL_KEYS = frozenset({"runs", "colspan", "rowspan", "header"})
_IMAGE_KEYS = frozenset({"t", "id", "attachment", "alt", "media_type", "sha256", "size"})
_DIAGNOSTIC_KEYS = frozenset({"code", "message", "severity", "source", "count"})


# --- para dados ---------------------------------------------------------------------------


def _source(value: SourceReference) -> list[list[Any]]:
    return [[o.page, o.line_id] for o in value.lines]


def _inline(run: Inline) -> dict[str, Any]:
    return {
        "text": run.text,
        "bold": run.bold,
        "italic": run.italic,
        "source": _source(run.source),
        "link": None if run.link is None else {"href": run.link.href, "title": run.link.title},
        "note": None if run.note is None else run.note.note_id,
    }


def _runs(runs: tuple[Inline, ...]) -> list[dict[str, Any]]:
    return [_inline(run) for run in runs]


def _heading(block: Heading) -> dict[str, Any]:
    return {
        "t": "heading",
        "id": block.id,
        "level": block.level,
        "runs": _runs(block.runs),
        "source": _source(block.source),
        "confidence": block.confidence,
        "reasons": list(block.reasons),
    }


def _paragraph(block: Paragraph) -> dict[str, Any]:
    return {
        "t": "paragraph",
        "id": block.id,
        "runs": _runs(block.runs),
        "source": _source(block.source),
    }


def _list(block: ListBlock) -> dict[str, Any]:
    return {
        "t": "list",
        "id": block.id,
        "ordered": block.ordered,
        "start": block.start,
        "items": [
            {"id": i.id, "runs": _runs(i.runs), "children": [_list(c) for c in i.children]}
            for i in block.items
        ],
    }


def _table(block: Table) -> dict[str, Any]:
    return {
        "t": "table",
        "id": block.id,
        "header_rows": block.header_rows,
        "rows": [
            [
                {
                    "runs": _runs(c.runs),
                    "colspan": c.colspan,
                    "rowspan": c.rowspan,
                    "header": c.header,
                }
                for c in row
            ]
            for row in block.rows
        ],
    }


def _image(block: Image) -> dict[str, Any]:
    return {
        "t": "image",
        "id": block.id,
        "attachment": block.attachment,
        "alt": block.alt,
        "media_type": block.media_type,
        "sha256": block.sha256,
        "size": block.size,
    }


def _block(block: Block) -> dict[str, Any]:
    if isinstance(block, Heading):
        return _heading(block)
    if isinstance(block, Paragraph):
        return _paragraph(block)
    if isinstance(block, ListBlock):
        return _list(block)
    if isinstance(block, Table):
        return _table(block)
    return _image(block)


def to_data(document: SemanticDocument) -> dict[str, Any]:
    meta = document.metadata
    return {
        "id": document.id,
        "metadata": {
            "title": meta.title,
            "identifier": meta.identifier,
            "language": meta.language,
            "author": meta.author,
        },
        "chapters": [
            {
                "id": c.id,
                "heading": None if c.heading is None else _heading(c.heading),
                "blocks": [_block(b) for b in c.blocks],
            }
            for c in document.chapters
        ],
        "footnotes": [
            {"id": n.id, "blocks": [_paragraph(p) for p in n.blocks]} for n in document.footnotes
        ],
    }


# --- de dados -----------------------------------------------------------------------------


def _str(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("texto esperado")
    return value


def _opt_str(value: Any) -> str | None:
    return None if value is None else _str(value)


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("inteiro esperado")
    return value


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise TypeError("booleano esperado")
    return value


def _float(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("número esperado")
    return float(value)


def _list_of(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise TypeError("lista esperada")
    return value


def _dict(value: Any, keys: frozenset[str] | None = None) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError("objeto esperado")
    if keys is not None and value.keys() != keys:
        raise ValueError("chaves do objeto diferentes do esperado")
    return value


def _read_source(value: Any) -> SourceReference:
    pairs = map(_list_of, _list_of(value))
    return SourceReference(tuple(_read_origin(pair) for pair in pairs))


def _read_origin(pair: list[Any]) -> LineOrigin:
    if len(pair) != 2:
        raise ValueError("origem exige exatamente [página, id da linha]")
    return LineOrigin(_int(pair[0]), _str(pair[1]))


def _read_inline(value: Any) -> Inline:
    data = _dict(value, _INLINE_KEYS)
    link = data["link"]
    note = data["note"]
    return Inline(
        _str(data["text"]),
        _bool(data["bold"]),
        _bool(data["italic"]),
        _read_source(data["source"]),
        None if link is None else _read_link(link),
        None if note is None else FootnoteRef(_str(note)),
    )


def _read_link(value: Any) -> Link:
    data = _dict(value, _LINK_KEYS)
    return Link(_str(data["href"]), _opt_str(data["title"]))


def _read_runs(value: Any) -> tuple[Inline, ...]:
    return tuple(_read_inline(item) for item in _list_of(value))


def _read_heading(data: dict[str, Any]) -> Heading:
    _dict(data, _HEADING_KEYS)
    return Heading(
        _str(data["id"]),
        _int(data["level"]),
        _read_runs(data["runs"]),
        _read_source(data["source"]),
        _float(data["confidence"]),
        tuple(_str(r) for r in _list_of(data["reasons"])),
    )


def _read_paragraph(data: dict[str, Any]) -> Paragraph:
    _dict(data, _PARAGRAPH_KEYS)
    return Paragraph(_str(data["id"]), _read_runs(data["runs"]), _read_source(data["source"]))


def _read_list(data: dict[str, Any], depth: int = 1) -> ListBlock:
    if depth > MAX_LIST_DEPTH:
        raise ValueError("listas aninhadas além do limite")
    _dict(data, _LIST_KEYS)
    items = tuple(
        ListItem(
            _str(item["id"]),
            _read_runs(item["runs"]),
            tuple(_read_list(_dict(child), depth + 1) for child in _list_of(item["children"])),
        )
        for item in (_dict(raw, _ITEM_KEYS) for raw in _list_of(data["items"]))
    )
    return ListBlock(_str(data["id"]), _bool(data["ordered"]), items, _int(data["start"]))


def _read_table(data: dict[str, Any]) -> Table:
    _dict(data, _TABLE_KEYS)
    rows = tuple(
        tuple(
            Cell(
                _read_runs(c["runs"]),
                _int(c["colspan"]),
                _int(c["rowspan"]),
                _bool(c["header"]),
            )
            for c in (_dict(raw, _CELL_KEYS) for raw in _list_of(row))
        )
        for row in _list_of(data["rows"])
    )
    return Table(_str(data["id"]), _int(data["header_rows"]), rows)


def _read_image(data: dict[str, Any]) -> Image:
    _dict(data, _IMAGE_KEYS)
    return Image(
        _str(data["id"]),
        _str(data["attachment"]),
        _str(data["alt"]),
        _str(data["media_type"]),
        _str(data["sha256"]),
        _int(data["size"]),
    )


def _read_block(value: Any) -> Block:
    data = _dict(value)
    kind = data["t"]
    if kind == "heading":
        return _read_heading(data)
    if kind == "paragraph":
        return _read_paragraph(data)
    if kind == "list":
        return _read_list(data)
    if kind == "table":
        return _read_table(data)
    if kind == "image":
        return _read_image(data)
    raise ValueError("tipo de bloco desconhecido")


def from_data(data: Any) -> SemanticDocument:
    try:
        root = _dict(data, _ROOT_KEYS)
        meta = _dict(root["metadata"], _META_KEYS)
        chapters = tuple(
            Chapter(
                _str(chapter["id"]),
                None if chapter["heading"] is None else _read_heading(_dict(chapter["heading"])),
                tuple(_read_block(b) for b in _list_of(chapter["blocks"])),
            )
            for chapter in (_dict(raw, _CHAPTER_KEYS) for raw in _list_of(root["chapters"]))
        )
        footnotes = tuple(
            Footnote(
                _str(note["id"]),
                tuple(_read_paragraph(_dict(p)) for p in _list_of(note["blocks"])),
            )
            for note in (_dict(raw, _FOOTNOTE_KEYS) for raw in _list_of(root["footnotes"]))
        )
        return SemanticDocument(
            _str(root["id"]),
            Metadata(
                _str(meta["title"]),
                _str(meta["identifier"]),
                _str(meta["language"]),
                _opt_str(meta["author"]),
            ),
            chapters,
            footnotes,
        )
    except _ERRORS:
        raise ExtractionError("DOCUMENT_JSON_INVALID", _INVALID) from None


# --- bytes --------------------------------------------------------------------------------


def _limit_error() -> ExtractionError:
    return ExtractionError("DOCUMENT_JSON_LIMIT", "Documento serializado excede o limite.")


def dumps(document: SemanticDocument, max_bytes: int | None = None) -> bytes:
    try:
        encoded = json.dumps(
            to_data(document), ensure_ascii=True, separators=(",", ":"), allow_nan=False
        ).encode("ascii")
    except (ValueError, RecursionError):
        raise ExtractionError("DOCUMENT_JSON_INVALID", _INVALID) from None
    if max_bytes is not None and len(encoded) > max_bytes:
        raise _limit_error()
    return encoded


def loads(data: bytes, max_bytes: int) -> SemanticDocument:
    if len(data) > max_bytes:
        raise _limit_error()
    try:
        parsed = json.loads(data)
    except (ValueError, RecursionError):  # UnicodeDecodeError e JSONDecodeError são ValueError
        raise ExtractionError("DOCUMENT_JSON_INVALID", _INVALID) from None
    return from_data(parsed)


# --- diagnósticos -------------------------------------------------------------------------


def diagnostics_to_data(items: tuple[Diagnostic, ...]) -> list[dict[str, Any]]:
    return [
        {
            "code": d.code,
            "message": d.message,
            "severity": d.severity.value,
            "source": _source(d.source),
            "count": d.count,
        }
        for d in items
    ]


def diagnostics_from_data(data: Any) -> tuple[Diagnostic, ...]:
    try:
        return tuple(
            Diagnostic(
                _str(item["code"]),
                _str(item["message"]),
                Severity(_str(item["severity"])),
                _read_source(item["source"]),
                _int(item["count"]),
            )
            for item in (_dict(raw, _DIAGNOSTIC_KEYS) for raw in _list_of(data))
        )
    except _ERRORS:
        raise ExtractionError("DOCUMENT_JSON_INVALID", _INVALID) from None
