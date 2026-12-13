"""Leitor de DOCX (WordprocessingML): ZIP -> partes OOXML -> ``SemanticDocument``.

Roda no worker supervisionado. Só ``SafeZip`` e ``parse_xml`` tocam o arquivo e o markup.
Nenhuma mensagem de erro inclui nomes de entrada nem texto do documento. Macros
(``vbaProject.bin``) nunca são lidas, executadas nem copiadas; objetos embutidos (OLE,
ActiveX) são recusados em vez de perdidos em silêncio.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import IO
from urllib.parse import unquote
from xml.etree.ElementTree import Element

from prometeu.conversion.attachments import store_attachment
from prometeu.conversion.safe_xml import UndefinedEntityError, parse_xml
from prometeu.conversion.safe_zip import SafeZip, ZipLimits
from prometeu.document.contracts import (
    ConversionLimits,
    Diagnostic,
    ExtractionError,
    InputError,
    Severity,
    UnsupportedDocumentError,
)
from prometeu.document.ingest import ReadResult
from prometeu.document.model import (
    Block,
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

_XML_MAX_BYTES = 16 * 1024 * 1024
_CHUNK = 1024 * 1024
_MAX_IMAGES = 200
_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_MAX_IMAGES_TOTAL = 100 * 1024 * 1024
_MAX_SPAN = 1000
_MAX_NODES = 200_000  # elementos XML analisados + colunas cobertas por células (orçamento global)
_MAX_DIGITS = 4  # gridSpan, ilvl, outlineLvl
_NODES_MESSAGE = "DOCX excede o número máximo de elementos."

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_DC = "http://purl.org/dc/elements/1.1/"
_VAL = f"{{{_W}}}val"

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_MAIN_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml",
        "application/vnd.ms-word.document.macroenabled.main+xml",
        "application/vnd.ms-word.template.macroenabledtemplate.main+xml",
    }
)
_EMBEDDED_PREFIXES = ("word/embeddings/", "word/activex/")
_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
_MAGIC = {
    "image/png": lambda d: d.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda d: d.startswith(b"\xff\xd8\xff"),
    "image/gif": lambda d: d.startswith((b"GIF87a", b"GIF89a")),
    "image/webp": lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP",
}
_SAFE_SCHEMES = frozenset({"http", "https", "mailto"})
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_SPACE = re.compile(r"[ \t\n\r\f]+")
_NOTE_ID = re.compile(r"^[0-9]{1,9}$")
_HEADING_NAME = re.compile(
    r"^(?:heading|t[ií]tulo|ttulo|titulo|überschrift|titre|encabezado)\s*([1-6])$"
)
_TITLE_NAMES = frozenset({"title", "título", "titulo", "ttulo", "titel", "titre"})
_FALSE = frozenset({"0", "false", "off"})
_TRANSPARENT = frozenset({"fldSimple", "smartTag", "customXml", "bdo", "dir", "sdt", "sdtContent"})
_CONTAINERS = frozenset({"tbl", "tr", "tc", "sdt", "sdtContent", "customXml", "smartTag"})

_MACRO_WARNING = (
    "DOCX_MACROS_IGNORED",
    "Macros foram ignoradas; nunca são executadas nem copiadas.",
)
_TRACKED_WARNING = (
    "DOCX_TRACKED_CHANGES",
    "Alterações rastreadas: inserções mantidas, exclusões descartadas.",
)
_IMAGE_WARNING = ("IMAGE_UNSUPPORTED", "Imagem não suportada; o texto alternativo foi mantido.")
_LINK_WARNING = (
    "LINK_DROPPED",
    "Link com destino não permitido foi removido; o texto foi mantido.",
)


def _malformed(message: str = "DOCX malformado.") -> ExtractionError:
    return ExtractionError("DOCX_MALFORMED", message)


def _limit(message: str) -> ExtractionError:
    return ExtractionError("XML_LIMIT", message)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _w(name: str) -> str:
    return f"{{{_W}}}{name}"


def _clean(value: str | None) -> str:
    return unicodedata.normalize("NFC", _SPACE.sub(" ", value or "")).strip()


def _on(element: Element | None) -> bool:
    """Propriedade booleana do Word: presente e sem ``val`` falso."""
    return element is not None and (element.get(_VAL) or "true").lower() not in _FALSE


def _digits(
    value: str | None,
    default: int = 0,
    *,
    maximum: int = 10**9,
    max_digits: int = _MAX_DIGITS,
) -> int:
    """Inteiro decimal ASCII; vazio ou não ASCII vale ``default``; longo demais vale ``maximum``."""
    text = (value or "").strip()
    if not (text.isascii() and text.isdigit()):
        return default
    return maximum if len(text) > max_digits else min(int(text), maximum)


def _resolve(base: str, href: str) -> str | None:
    """Caminho dentro do ZIP (POSIX, normalizado); ``None`` se escapa, é externo ou vazio."""
    target = unquote(href.split("#", 1)[0].split("?", 1)[0])
    if not target or "\\" in target or "\x00" in target or _SCHEME.match(target):
        return None
    if target.startswith("/"):  # em OPC, relativo à raiz do pacote
        target, base = target.lstrip("/"), ""
    parts: list[str] = []
    for segment in f"{base}/{target}".split("/") if base else target.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(segment)
    return "/".join(parts) or None


def _heading_level(name: str) -> int | None:
    match = _HEADING_NAME.match(unicodedata.normalize("NFC", name).casefold().strip())
    return int(match.group(1)) if match else None


def _is_title(name: str) -> bool:
    return unicodedata.normalize("NFC", name).casefold().strip() in _TITLE_NAMES


def _outline_level(value: str | None) -> int | None:
    """``w:outlineLvl`` 0..8 -> nível 1..6 (7 a 9 viram 6); 9 é "texto do corpo"."""
    level = _digits(value, 9)
    return None if level >= 9 else min(level + 1, 6)


@dataclass(frozen=True, slots=True)
class _Fmt:
    bold: bool = False
    italic: bool = False
    link: Link | None = None


@dataclass(slots=True)
class _Piece:
    text: str
    fmt: _Fmt = field(default_factory=_Fmt)
    note: FootnoteRef | None = None


@dataclass(frozen=True, slots=True)
class _Style:
    name: str
    based_on: str | None
    outline: str | None
    num_id: str | None
    ilvl: int | None


@dataclass(frozen=True, slots=True)
class _Resolved:
    level: int | None = None
    title: bool = False
    num_id: str | None = None
    ilvl: int = 0


@dataclass(slots=True)
class _Rel:
    kind: str
    target: str
    external: bool


@dataclass(slots=True)
class _Chapter:
    id: str
    heading: Heading | None
    blocks: list[Block] = field(default_factory=list)


@dataclass(slots=True)
class _ListItem:
    id: str
    runs: tuple[Inline, ...]
    children: list[_List] = field(default_factory=list)


@dataclass(slots=True)
class _List:
    id: str
    ordered: bool
    start: int
    level: int
    num_id: str
    items: list[_ListItem] = field(default_factory=list)

    def freeze(self) -> ListBlock:
        items = tuple(
            ListItem(i.id, i.runs, tuple(child.freeze() for child in i.children))
            for i in self.items
        )
        return ListBlock(self.id, self.ordered, items, self.start)


@dataclass(slots=True)
class _CellBuild:
    runs: tuple[Inline, ...]
    colspan: int
    rowspan: int
    header: bool


class DocxReader:
    """``attachments_dir``: diretório privado onde as imagens aceitas são gravadas.

    As imagens são gravadas por SHA-256 durante a leitura; se a conversão falhar, os
    anexos já gravados ficam órfãos e quem chama descarta ``attachments_dir`` inteiro.
    """

    def __init__(self, attachments_dir: Path | None = None) -> None:
        self._attachments_dir = attachments_dir

    def read(self, source: Path | IO[bytes], limits: ConversionLimits) -> ReadResult:
        try:
            if isinstance(source, Path):
                with source.open("rb") as stream:
                    return _Run(self._attachments_dir, limits).run(stream)
            return _Run(self._attachments_dir, limits).run(source)
        except RecursionError:
            raise _limit("DOCX excede a profundidade máxima.") from None
        except ValueError:
            # invariantes do modelo (grade de tabela, spans, links) violadas pelo conteúdo
            raise _malformed("Estrutura do DOCX inválida.") from None


class _Run:
    """Estado de uma leitura: um DOCX, uma passada."""

    def __init__(self, attachments_dir: Path | None, limits: ConversionLimits) -> None:
        self._attachments_dir = attachments_dir
        self._limits = limits
        self._zip: SafeZip
        self._names: frozenset[str] = frozenset()
        self._rels: dict[str, _Rel] = {}
        self._note_rels: dict[str, _Rel] = {}
        self._styles_root: Element | None = None
        self._styles: dict[str, _Style] = {}
        self._style_cache: dict[str | None, _Resolved] = {}
        self._numbering: dict[str, dict[int, tuple[bool, int]]] = {}
        self._notes: dict[str, Element] = {}
        self._chapters: list[_Chapter] = []
        self._footnotes: list[Footnote] = []
        self._warnings: dict[str, tuple[str, int]] = {}
        self._images: dict[str, Image | None] = {}
        self._image_count = 0
        self._image_bytes = 0
        self._characters = 0
        self._nodes = 0
        self._counted: set[str] = set()
        self._order = 0
        self._title: str | None = None
        self._list: list[_List] = []
        self._note_mode = False
        self._note_paragraphs: list[Paragraph] = []

    # ---------- orquestração ----------
    def run(self, stream: IO[bytes]) -> ReadResult:
        digest = self._sha256(stream)
        if stream.read(len(_OLE_MAGIC)) == _OLE_MAGIC:
            raise _malformed("DOCX criptografado ou em formato binário legado.")
        stream.seek(0)
        if not zipfile.is_zipfile(stream):
            raise _malformed("Arquivo não é um pacote DOCX.")
        stream.seek(0)
        with SafeZip(stream, ZipLimits()) as archive:
            self._zip = archive
            self._names = frozenset(archive.names())
            self._check_package()
            self._rels = self._load_relationships("word/_rels/document.xml.rels")
            self._note_rels = self._load_relationships("word/_rels/footnotes.xml.rels")
            self._load_styles()
            self._load_numbering()
            self._load_notes()
            root = self._parse("word/document.xml")
            body = root.find(_w("body"))
            if _local(root.tag) != "document" or body is None:
                raise _malformed()
            self._body(body)
            self._end_list()
            for note_id, element in self._notes.items():
                self._convert_note(note_id, element)
            metadata = self._metadata(digest)
        chapters = tuple(
            Chapter(chapter.id, chapter.heading, tuple(chapter.blocks))
            for chapter in self._chapters
        )
        document = SemanticDocument(f"docx-{digest}", metadata, chapters, tuple(self._footnotes))
        diagnostics = tuple(
            Diagnostic(code, message, Severity.WARNING, count=count)
            for code, (message, count) in self._warnings.items()
        )
        return ReadResult(document, diagnostics)

    @staticmethod
    def _sha256(stream: IO[bytes]) -> str:
        digest = hashlib.sha256()
        stream.seek(0)
        while chunk := stream.read(_CHUNK):
            digest.update(chunk)
        stream.seek(0)
        return digest.hexdigest()

    def _warn(self, warning: tuple[str, str]) -> None:
        code, message = warning
        _, count = self._warnings.get(code, (message, 0))
        self._warnings[code] = (message, count + 1)

    def _next_id(self, prefix: str = "") -> str:
        self._order += 1
        return f"docx-{prefix}{self._order}"

    # ---------- pacote ----------
    def _parse(self, name: str) -> Element:
        if name not in self._names:
            raise _malformed()
        data = self._zip.read(name, max_bytes=_XML_MAX_BYTES)
        first = name not in self._counted
        # uma parte já contada (lida de novo) não gasta o orçamento outra vez
        ceiling = _MAX_NODES - self._nodes if first else _MAX_NODES
        try:
            root = parse_xml(
                data, max_bytes=_XML_MAX_BYTES, max_nodes=ceiling, allow_plain_doctype=False
            )
        except UndefinedEntityError:
            raise _malformed("XML do DOCX com entidade não declarada.") from None
        except ExtractionError as error:
            if error.code == "XML_MALFORMED":
                raise _malformed("XML do DOCX malformado.") from None
            if error.code == "XML_LIMIT" and "elementos" in str(error):
                raise _limit(_NODES_MESSAGE) from None
            raise
        if first:
            self._counted.add(name)
            total = 0
            for element in root.iter():
                total += 1
                if _local(element.tag) == "altChunk":
                    raise _unsupported_object()
            self._spend(total)
        return root

    def _spend(self, amount: int) -> None:
        self._nodes += amount
        if self._nodes > _MAX_NODES:
            raise _limit(_NODES_MESSAGE)

    def _optional(self, name: str) -> Element | None:
        return self._parse(name) if name in self._names else None

    def _check_package(self) -> None:
        if "[Content_Types].xml" not in self._names or "word/document.xml" not in self._names:
            raise _malformed("Pacote DOCX sem as partes obrigatórias.")
        types = self._parse("[Content_Types].xml")
        if _local(types.tag) != "Types":
            raise _malformed()
        main: str | None = None
        macros = False
        for element in types:
            content_type = (element.get("ContentType") or "").lower()
            if "macroenabled" in content_type or "vbaproject" in content_type:
                macros = True
            if (
                _local(element.tag) == "Override"
                and (element.get("PartName") or "").lower() == "/word/document.xml"
            ):
                main = content_type
        if main not in _MAIN_TYPES:
            raise _malformed("Tipo de conteúdo do documento principal inválido.")
        lowered = [name.lower() for name in self._names]
        if any(name.startswith(_EMBEDDED_PREFIXES) for name in lowered):
            raise _unsupported_object()
        if any(name.rsplit("/", 1)[-1].startswith("afchunk") for name in lowered):
            raise _unsupported_object()
        if macros or any(name.endswith("vbaproject.bin") for name in lowered):
            self._warn(_MACRO_WARNING)  # a parte nunca é aberta

    def _load_relationships(self, name: str) -> dict[str, _Rel]:
        """Relações de uma parte (``document.xml.rels`` ou ``footnotes.xml.rels``)."""
        rels: dict[str, _Rel] = {}
        root = self._optional(name)
        if root is None:
            return rels
        for element in root:
            identifier, target = element.get("Id"), element.get("Target")
            if _local(element.tag) != "Relationship" or not identifier or target is None:
                continue
            kind = (element.get("Type") or "").rsplit("/", 1)[-1]
            if kind.lower() == "afchunk":
                raise _unsupported_object()
            external = (element.get("TargetMode") or "").lower() == "external"
            rels.setdefault(identifier, _Rel(kind, target, external))
        return rels

    def _active_rels(self) -> dict[str, _Rel]:
        """Nas notas só valem as relações de ``footnotes.xml.rels``; no corpo, as do documento."""
        return self._note_rels if self._note_mode else self._rels

    def _load_styles(self) -> None:
        root = self._styles_root = self._optional("word/styles.xml")
        if root is None:
            return
        for element in root.iter(_w("style")):
            identifier = element.get(_w("styleId"))
            if not identifier:
                continue
            name = element.find(_w("name"))
            based = element.find(_w("basedOn"))
            ppr = element.find(_w("pPr"))
            outline = ppr.find(_w("outlineLvl")) if ppr is not None else None
            num_id, ilvl = self._num_pr(ppr)
            self._styles.setdefault(
                identifier,
                _Style(
                    (name.get(_VAL) if name is not None else None) or "",
                    based.get(_VAL) if based is not None else None,
                    outline.get(_VAL) if outline is not None else None,
                    num_id,
                    ilvl,
                ),
            )

    @staticmethod
    def _num_pr(ppr: Element | None) -> tuple[str | None, int | None]:
        num_pr = ppr.find(_w("numPr")) if ppr is not None else None
        if num_pr is None:
            return None, None
        num_id, level = num_pr.find(_w("numId")), num_pr.find(_w("ilvl"))
        return (
            num_id.get(_VAL) if num_id is not None else None,
            _digits(level.get(_VAL), 0, maximum=8) if level is not None else None,
        )

    def _load_numbering(self) -> None:
        root = self._optional("word/numbering.xml")
        if root is None:
            return
        abstract: dict[str, dict[int, tuple[bool, int]]] = {}
        for element in root.findall(_w("abstractNum")):
            levels: dict[int, tuple[bool, int]] = {}
            for level in element.findall(_w("lvl")):
                fmt, start = level.find(_w("numFmt")), level.find(_w("start"))
                ordered = fmt is not None and (fmt.get(_VAL) or "") != "bullet"
                index = _digits(level.get(_w("ilvl")), 0, maximum=8)
                levels.setdefault(
                    index,
                    (
                        ordered,
                        max(_digits(start.get(_VAL), 1, max_digits=9), 1)
                        if start is not None
                        else 1,
                    ),
                )
            abstract[element.get(_w("abstractNumId")) or ""] = levels
        for element in root.findall(_w("num")):
            reference = element.find(_w("abstractNumId"))
            num_id = element.get(_w("numId"))
            if num_id and reference is not None and (reference.get(_VAL) or "") in abstract:
                self._numbering[num_id] = abstract[reference.get(_VAL) or ""]

    def _load_notes(self) -> None:
        root = self._optional("word/footnotes.xml")
        if root is None:
            return
        for element in root.findall(_w("footnote")):
            identifier = element.get(_w("id")) or ""
            kind = element.get(_w("type")) or "normal"
            if kind != "normal" or not _NOTE_ID.match(identifier) or identifier in self._notes:
                continue  # separadores e continuações
            if any((t.text or "").strip() for t in element.iter(_w("t"))):
                self._notes[identifier] = element

    # ---------- estilos e numeração ----------
    def _style(self, style_id: str | None) -> _Resolved:
        cached = self._style_cache.get(style_id)
        if cached is not None:
            return cached
        level: int | None = None
        level_set = title = False
        num_id: str | None = None
        ilvl = 0
        seen: set[str] = set()
        current = style_id
        while current is not None and current not in seen and len(seen) < 32:
            seen.add(current)
            style = self._styles.get(current)
            name = style.name if style is not None else ""
            if not level_set:
                found = _heading_level(name) or _heading_level(current)
                if found is not None:
                    level, level_set = found, True
                elif style is not None and style.outline is not None:
                    level, level_set = _outline_level(style.outline), True
            title = title or _is_title(name) or _is_title(current)
            if style is not None and num_id is None and style.num_id is not None:
                num_id, ilvl = style.num_id, style.ilvl or 0
            current = style.based_on if style is not None else None
        resolved = _Resolved(level, title and level is None, num_id, ilvl)
        self._style_cache[style_id] = resolved
        return resolved

    def _list_format(self, num_id: str, ilvl: int) -> tuple[bool, int] | None:
        levels = self._numbering.get(num_id)
        if not levels:
            return None
        if ilvl in levels:
            return levels[ilvl]
        lower = [index for index in levels if index <= ilvl]
        return levels[max(lower) if lower else min(levels)]

    # ---------- texto ----------
    def _count(self, runs: tuple[Inline, ...]) -> None:
        self._characters += sum(len(run.text) for run in runs)
        if self._characters > self._limits.max_characters:
            raise _limit("Documento excede o limite de caracteres.")

    @staticmethod
    def _runs(pieces: list[_Piece]) -> tuple[Inline, ...]:
        runs: list[Inline] = []
        last_space = True
        for piece in pieces:
            if piece.note is not None:
                runs.append(Inline("", note=piece.note))
                last_space = False
                continue
            text = _SPACE.sub(" ", piece.text)
            if last_space and text.startswith(" "):
                text = text[1:]
            if not text:
                continue
            last_space = text.endswith(" ")
            fmt, previous = piece.fmt, runs[-1] if runs else None
            if (
                previous is not None
                and previous.note is None
                and (previous.bold, previous.italic, previous.link)
                == (fmt.bold, fmt.italic, fmt.link)
            ):
                runs[-1] = replace(previous, text=previous.text + text)
            else:
                runs.append(Inline(text, fmt.bold, fmt.italic, link=fmt.link))
        while runs and runs[-1].note is None and not runs[-1].text.strip(" "):
            runs.pop()
        if runs and runs[-1].note is None:
            runs[-1] = replace(runs[-1], text=runs[-1].text.rstrip(" "))
        return tuple(
            run
            if run.note is not None
            else replace(run, text=unicodedata.normalize("NFC", run.text))
            for run in runs
        )

    @staticmethod
    def _has_content(runs: tuple[Inline, ...]) -> bool:
        return any(run.note is not None or run.text.strip() for run in runs)

    def _flush(self, pieces: list[_Piece]) -> None:
        runs = self._runs(pieces)
        pieces.clear()
        if not self._has_content(runs):
            return
        self._count(runs)
        paragraph = Paragraph(self._next_id("p" if self._note_mode else ""), runs)
        if self._note_mode:
            self._note_paragraphs.append(paragraph)
        else:
            self._add_block(paragraph)

    def _add_block(self, block: Block) -> None:
        if not self._chapters:
            self._chapters.append(_Chapter(self._next_id(), None))
        self._chapters[-1].blocks.append(block)

    def _walk(self, parent: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool) -> None:
        """Conteúdo em linha de um parágrafo (``sink``: imagens podem virar blocos)."""
        for child in parent:
            tag = _local(child.tag)
            if tag == "r":
                self._run(child, pieces, fmt, sink=sink)
            elif tag == "hyperlink":
                link = self._link(child.get(f"{{{_R}}}id")) or fmt.link
                self._walk(child, pieces, replace(fmt, link=link), sink=sink)
            elif tag in ("ins", "moveTo"):
                self._warn(_TRACKED_WARNING)
                self._walk(child, pieces, fmt, sink=sink)
            elif tag in ("del", "moveFrom"):
                self._warn(_TRACKED_WARNING)
            elif tag == "AlternateContent":
                self._walk(self._choice(child), pieces, fmt, sink=sink)
            elif tag in _TRANSPARENT:
                self._walk(child, pieces, fmt, sink=sink)

    @staticmethod
    def _choice(element: Element) -> Element:
        """``mc:AlternateContent``: só uma alternativa é lida (a Choice), nunca as duas."""
        for wanted in ("Choice", "Fallback"):
            for child in element:
                if _local(child.tag) == wanted:
                    return child
        return element

    def _flatten(self, parent: Element, pieces: list[_Piece], fmt: _Fmt) -> None:
        """Parágrafos, tabelas e controles aninhados vistos como texto corrido."""
        for child in parent:
            tag = _local(child.tag)
            if tag == "p":
                pieces.append(_Piece(" ", fmt))
                self._walk(child, pieces, fmt, sink=False)
                pieces.append(_Piece(" ", fmt))
            elif tag in _CONTAINERS:
                self._flatten(child, pieces, fmt)
            elif tag in ("ins", "moveTo"):
                self._warn(_TRACKED_WARNING)
                self._flatten(child, pieces, fmt)
            elif tag in ("del", "moveFrom"):
                self._warn(_TRACKED_WARNING)

    def _run(self, element: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool) -> None:
        props = element.find(_w("rPr"))
        if props is not None and _on(props.find(_w("vanish"))):
            return
        bold = props is not None and _on(props.find(_w("b")))
        italic = props is not None and _on(props.find(_w("i")))
        self._run_children(element, pieces, replace(fmt, bold=bold, italic=italic), sink=sink)

    def _run_children(
        self, element: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool
    ) -> None:
        for child in element:
            tag = _local(child.tag)
            if tag == "t":
                pieces.append(_Piece(child.text or "", fmt))
            elif tag == "tab":
                pieces.append(_Piece("\t", fmt))
            elif tag in ("br", "cr"):
                pieces.append(_Piece(" ", fmt))
            elif tag == "noBreakHyphen":
                pieces.append(_Piece("-", fmt))
            elif tag == "footnoteReference":
                identifier = child.get(_w("id")) or ""
                if not self._note_mode and identifier in self._notes:
                    pieces.append(_Piece("", fmt, FootnoteRef(f"docx-n{identifier}")))
            elif tag == "drawing":
                self._drawing(child, pieces, fmt, sink=sink)
            elif tag == "pict":
                self._pict(child, pieces, fmt)
            elif tag == "object":
                raise _unsupported_object()
            elif tag == "AlternateContent":
                self._run_children(self._choice(child), pieces, fmt, sink=sink)

    # ---------- links ----------
    def _link(self, rid: str | None) -> Link | None:
        rel = self._active_rels().get(rid or "")
        if rel is None or not rel.external:
            return None
        href = rel.target.strip()
        scheme = _SCHEME.match(href)
        if scheme is None:
            self._warn(_LINK_WARNING)  # destino relativo ou UNC: só o texto
            return None
        try:
            if scheme.group(0)[:-1].lower() not in _SAFE_SCHEMES:
                raise ValueError
            return Link(href)
        except ValueError:
            self._warn(_LINK_WARNING)
            return None

    # ---------- imagens e objetos ----------
    def _shallow(self, element: Element) -> Iterator[Element]:
        """Descendentes sem entrar em caixas de texto (elas são lidas à parte)."""
        for child in element:
            yield child
            if _local(child.tag) != "txbxContent":
                yield from self._shallow(child)

    def _textboxes(self, element: Element, pieces: list[_Piece], fmt: _Fmt) -> int:
        count = 0
        for child in self._shallow(element):
            if _local(child.tag) == "txbxContent":
                count += 1
                pieces.append(_Piece(" ", fmt))
                self._flatten(child, pieces, fmt)
                pieces.append(_Piece(" ", fmt))
        return count

    def _drawing(self, element: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool) -> None:
        alt = ""
        blips: list[Element] = []
        for child in self._shallow(element):
            tag = _local(child.tag)
            if tag == "docPr" and not alt:
                alt = _clean(child.get("descr") or child.get("title"))
            elif tag == "blip":
                blips.append(child)
        for blip in blips:
            self._inline_image(blip.get(f"{{{_R}}}embed"), alt, pieces, fmt, sink=sink)
        boxes = self._textboxes(element, pieces, fmt)
        if not blips and not boxes:
            self._warn(_IMAGE_WARNING)
            if alt:
                pieces.append(_Piece(f" {alt} ", fmt))

    def _pict(self, element: Element, pieces: list[_Piece], fmt: _Fmt) -> None:
        for child in element.iter():
            if _local(child.tag) == "OLEObject":
                raise _unsupported_object()
        self._textboxes(element, pieces, fmt)
        for child in self._shallow(element):
            if _local(child.tag) == "imagedata":
                self._warn(_IMAGE_WARNING)

    def _inline_image(
        self, rid: str | None, alt: str, pieces: list[_Piece], fmt: _Fmt, *, sink: bool
    ) -> None:
        can_emit = sink and not self._note_mode
        image = self._image(rid, alt) if can_emit else None
        if image is not None:
            self._flush(pieces)
            self._add_block(image)
            return
        if not can_emit:
            self._warn(_IMAGE_WARNING)
        if alt:
            pieces.append(_Piece(f" {alt} ", fmt))

    def _image(self, rid: str | None, alt: str) -> Image | None:
        rel = self._active_rels().get(rid or "")
        path = None
        if rel is not None and rel.kind == "image" and not rel.external:
            path = _resolve("word", rel.target)
        if path is not None and path in self._images:
            cached = self._images[path]
            if cached is None:
                self._warn(_IMAGE_WARNING)
                return None
            return replace(cached, id=self._next_id(), alt=alt)
        image = self._store_image(path, alt) if path is not None else None
        if path is not None:
            self._images[path] = image
        if image is None:
            self._warn(_IMAGE_WARNING)
        return image

    def _store_image(self, path: str, alt: str) -> Image | None:
        suffix = Path(path).suffix.lower()
        media_type = _IMAGE_TYPES.get(suffix)
        if media_type is None or path not in self._names:
            return None
        if self._image_count >= _MAX_IMAGES:
            raise ExtractionError("ZIP_LIMIT", "DOCX com imagens demais.")
        data = self._zip.read(path, max_bytes=_MAX_IMAGE_BYTES)
        self._image_bytes += len(data)
        if self._image_bytes > _MAX_IMAGES_TOTAL:
            raise ExtractionError("ZIP_LIMIT", "Imagens do DOCX excedem o tamanho total máximo.")
        if not data or not _MAGIC[media_type](data):
            return None
        if self._attachments_dir is None:
            raise InputError("INPUT_UNREADABLE", "Diretório de anexos não informado ao leitor.")
        self._image_count += 1
        name, digest = store_attachment(
            self._attachments_dir, data, _EXTENSIONS[media_type], error_code="DOCX_MALFORMED"
        )
        return Image(self._next_id(), name, alt, media_type, digest, len(data))

    # ---------- corpo ----------
    def _body(self, parent: Element) -> None:
        for child in parent:
            tag = _local(child.tag)
            if tag == "p":
                self._paragraph(child)
            elif tag == "tbl":
                self._end_list()
                self._table(child)
            elif tag in ("sdt", "sdtContent", "customXml", "smartTag"):
                self._body(child)
            elif tag in ("ins", "moveTo"):
                self._warn(_TRACKED_WARNING)
                self._body(child)
            elif tag in ("del", "moveFrom"):
                self._warn(_TRACKED_WARNING)

    def _paragraph_info(self, element: Element) -> tuple[int | None, bool, tuple[str, int] | None]:
        ppr = element.find(_w("pPr"))
        style_id = None
        outline: Element | None = None
        if ppr is not None:
            style = ppr.find(_w("pStyle"))
            style_id = style.get(_VAL) if style is not None else None
            outline = ppr.find(_w("outlineLvl"))
        style_info = self._style(style_id)
        level = style_info.level if outline is None else _outline_level(outline.get(_VAL))
        num_id, ilvl = self._num_pr(ppr)
        if num_id is None:
            num_id, ilvl = style_info.num_id, style_info.ilvl
        num = (num_id, ilvl or 0) if num_id is not None and num_id != "0" else None
        return level, style_info.title and level is None, num

    def _paragraph(self, element: Element) -> None:
        level, title, num = self._paragraph_info(element)
        if num is not None and level is None and not title:
            num_id, ilvl = num
            fmt = self._list_format(num_id, ilvl)
            if fmt is not None:
                pieces: list[_Piece] = []
                self._walk(element, pieces, _Fmt(), sink=False)
                runs = self._runs(pieces)
                if self._has_content(runs):
                    self._count(runs)
                    self._push_item(num_id, ilvl, fmt, runs)
                return
        self._end_list()
        pieces = []
        if level is not None:
            self._walk(element, pieces, _Fmt(), sink=False)
            self._heading(level, pieces)
        elif title and self._title is None:
            self._walk(element, pieces, _Fmt(), sink=False)
            runs = self._runs(pieces)
            if self._has_content(runs):
                self._count(runs)
                self._title = "".join(run.text for run in runs).strip()
        else:
            self._walk(element, pieces, _Fmt(), sink=True)
            self._flush(pieces)

    def _heading(self, level: int, pieces: list[_Piece]) -> None:
        runs = self._runs(pieces)
        if not self._has_content(runs):
            return
        self._count(runs)
        if level == 1:
            chapter_id = self._next_id()
            self._chapters.append(_Chapter(chapter_id, Heading(self._next_id(), 1, runs)))
        else:
            self._add_block(Heading(self._next_id(), level, runs))

    # ---------- listas ----------
    def _push_item(
        self, num_id: str, ilvl: int, fmt: tuple[bool, int], runs: tuple[Inline, ...]
    ) -> None:
        stack = self._list
        if stack and ilvl <= stack[0].level and num_id != stack[0].num_id:
            self._end_list()
        if not stack:
            stack.append(_List(self._next_id(), fmt[0], fmt[1], ilvl, num_id))
        while len(stack) > 1 and stack[-1].level > ilvl:
            stack.pop()
        top = stack[-1]
        if top.level < ilvl and top.items:
            nested = _List(self._next_id(), fmt[0], fmt[1], ilvl, num_id)
            top.items[-1].children.append(nested)
            stack.append(nested)
            top = nested
        top.items.append(_ListItem(self._next_id(), runs))

    def _end_list(self) -> None:
        if self._list:
            block = self._list[0].freeze()
            self._list = []
            self._add_block(block)

    # ---------- tabelas ----------
    def _table(self, element: Element) -> None:
        identifier = self._next_id()
        rows: list[list[_CellBuild]] = []
        flags: list[bool] = []
        open_cells: dict[int, _CellBuild] = {}
        for row in element.findall(_w("tr")):
            props = row.find(_w("trPr"))
            flags.append(props is not None and _on(props.find(_w("tblHeader"))))
            cells: list[_CellBuild] = []
            column = 0
            for cell in row.findall(_w("tc")):
                tc_pr = cell.find(_w("tcPr"))
                span_element = tc_pr.find(_w("gridSpan")) if tc_pr is not None else None
                span = max(
                    _digits(span_element.get(_VAL) if span_element is not None else None, 1), 1
                )
                merge = tc_pr.find(_w("vMerge")) if tc_pr is not None else None
                above = open_cells.get(column)
                if merge is not None and (merge.get(_VAL) or "continue") != "restart" and above:
                    above.rowspan += 1
                    column += span
                    continue
                pieces: list[_Piece] = []
                self._flatten(cell, pieces, _Fmt())
                runs = self._runs(pieces)
                self._count(runs)
                built = _CellBuild(runs, min(span, _MAX_SPAN + 1), 1, flags[-1])
                cells.append(built)
                self._spend(min(span, _MAX_SPAN + 1))  # o laço abaixo anda uma vez por coluna
                for index in range(column, column + min(span, _MAX_SPAN + 1)):
                    if merge is not None:
                        open_cells[index] = built
                    else:
                        open_cells.pop(index, None)
                column += span
            rows.append(cells)
        if not rows:
            return
        header_rows = 0
        while header_rows < len(flags) and flags[header_rows]:
            header_rows += 1
        frozen = tuple(
            tuple(Cell(c.runs, c.colspan, c.rowspan, c.header and index < header_rows) for c in row)
            for index, row in enumerate(rows)
        )
        self._add_block(Table(identifier, header_rows, frozen))

    # ---------- notas de rodapé ----------
    def _note_paragraph_elements(self, parent: Element) -> Iterator[Element]:
        for child in parent:
            tag = _local(child.tag)
            if tag == "p":
                yield child
            elif tag in _CONTAINERS:
                yield from self._note_paragraph_elements(child)

    def _convert_note(self, note_id: str, element: Element) -> None:
        self._note_mode, self._note_paragraphs = True, []
        for paragraph in self._note_paragraph_elements(element):
            pieces: list[_Piece] = []
            self._walk(paragraph, pieces, _Fmt(), sink=True)
            self._flush(pieces)
        self._note_mode = False
        blocks = tuple(self._note_paragraphs)
        self._note_paragraphs = []
        self._footnotes.append(Footnote(f"docx-n{note_id}", blocks))

    # ---------- metadados ----------
    def _metadata(self, digest: str) -> Metadata:
        title = language = author = None
        core = self._optional("docProps/core.xml")
        if core is not None:
            for element in core:
                text = _clean(element.text)
                name = element.tag
                if name == f"{{{_DC}}}title" and title is None and text:
                    title = text
                elif name == f"{{{_DC}}}language" and language is None and text:
                    language = text
                elif name == f"{{{_DC}}}creator" and author is None and text:
                    author = text
        if language is None:
            language = self._default_language()
        chosen = _clean(self._title) or title
        if not chosen:
            chosen = next(
                (c.heading.text for c in self._chapters if c.heading and c.heading.text),
                "Sem título",
            )
        return Metadata(chosen, f"urn:prometeu:sha256:{digest}", language or "und", author)

    def _default_language(self) -> str | None:
        root = self._styles_root
        if root is None:
            return None
        defaults = root.find(_w("docDefaults"))
        if defaults is None:
            return None
        for element in defaults.iter(_w("lang")):
            value = _clean(element.get(_VAL))
            if value:
                return value
        return None


def _unsupported_object() -> UnsupportedDocumentError:
    return UnsupportedDocumentError(
        "DOCX_UNSUPPORTED_CONTENT", "DOCX com objeto embutido não é suportado."
    )
