"""Leitor de EPUB 2/3: ZIP -> container -> OPF -> XHTML do spine -> ``SemanticDocument``.

Roda no worker supervisionado. Só ``SafeZip`` e ``parse_xml`` tocam o arquivo e o markup.
Nenhuma mensagem de erro inclui nomes de entrada nem texto do documento.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Callable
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
    LINE_BREAK,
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
_MAX_IDENTIFIER = 200
_MAX_SPINE = 2000  # itemref no spine; o ZIP já limita as entradas (2000)
_MAX_NODES = 200_000  # elementos XML analisados no livro inteiro (orçamento global)
_MAX_DIGITS = 4  # colspan/rowspan
_MAX_START_DIGITS = 9  # início de lista numerada

_NS_CONTAINER = "urn:oasis:names:tc:opendocument:xmlns:container"
_NS_OPF = "http://www.idpf.org/2007/opf"
_NS_DC = "http://purl.org/dc/elements/1.1/"
_NS_OPS = "http://www.idpf.org/2007/ops"
_EPUB_TYPE = f"{{{_NS_OPS}}}type"

# ofuscação de fonte não é DRM
_OBFUSCATION = frozenset({"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"})
_XHTML_TYPES = frozenset({"application/xhtml+xml", "text/html"})
_DRM_FILES = frozenset({"meta-inf/rights.xml", "meta-inf/sinf.xml", "meta-inf/license.lcpl"})
_IMAGE_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
_SAFE_SCHEMES = frozenset({"http", "https", "mailto"})
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_HTML_SPACE = re.compile(r"[ \t\n\r\f]+")

_SKIPPED = frozenset(
    {
        "head",
        "script",
        "style",
        "svg",
        "math",
        "object",
        "iframe",
        "audio",
        "video",
        "canvas",
        "template",
        "noscript",
    }
)
# contêineres de bloco: o fluxo de texto pendente é fechado antes e depois deles
_CONTAINERS = frozenset(
    {
        "body",
        "div",
        "section",
        "article",
        "main",
        "blockquote",
        "figure",
        "figcaption",
        "header",
        "footer",
        "nav",
        "center",
        "address",
        "hgroup",
        "details",
        "summary",
        "dl",
        "aside",
        "fieldset",
        "form",
    }
)
_PARAGRAPHS = frozenset({"p", "pre", "dt", "dd", "li", "caption", "tr", "td", "th"})
_HEADINGS = {f"h{level}": level for level in range(1, 7)}
# em contexto de texto corrido estas marcas só separam palavras
_BLOCKISH = _CONTAINERS | _PARAGRAPHS | frozenset({"ul", "ol", "table", "thead", "tbody", "tfoot"})
_NOTE_TYPES = frozenset({"footnote", "endnote", "rearnote"})
# numerador sobrescrito, colado ao inteiro, seguido da barra e do denominador
_FRACTION = re.compile(r"(\d{1,9}) ?[/\u2044] ?\d")
# expoente, carga de íon ou chamada de nota sem marca: "6", "-6", "2+"
_RAISED_NUMBER = re.compile(r"[+\-\u2212]?[0-9]+[+\-\u2212]?\s*")
_SUPERSCRIPTS = str.maketrans("0123456789+-\u2212", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻")
# o que sobra depois do número da nota quando o link de volta sai: "[1] ", "1. "
_AFTER_MARK = re.compile(r"[\])]?[.:)]?(?!\s*\.)")
_CALL_TYPES = frozenset({"noteref", "doc-noteref"})
_NODES_MESSAGE = "EPUB excede o número máximo de elementos."
_IMAGE_WARNING = ("IMAGE_UNSUPPORTED", "Imagem não suportada; o texto alternativo foi mantido.")
_MAGIC: dict[str, Callable[[bytes], bool]] = {
    "image/png": lambda d: d.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda d: d.startswith(b"\xff\xd8\xff"),
    "image/gif": lambda d: d.startswith((b"GIF87a", b"GIF89a")),
    "image/webp": lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP",
}


def _malformed(message: str = "EPUB malformado.") -> ExtractionError:
    return ExtractionError("EPUB_MALFORMED", message)


def _drm() -> UnsupportedDocumentError:
    return UnsupportedDocumentError("EPUB_DRM", "EPUB protegido por DRM não é suportado.")


def _limit(message: str) -> ExtractionError:
    return ExtractionError("XML_LIMIT", message)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _tokens(value: str | None) -> frozenset[str]:
    return frozenset((value or "").split())


def _clean(value: str | None) -> str:
    return unicodedata.normalize("NFC", _HTML_SPACE.sub(" ", value or "")).strip()


def _resolve(base: str, href: str) -> str | None:
    """Caminho dentro do ZIP (POSIX, normalizado); ``None`` se escapa, é externo ou vazio."""
    target = unquote(href.split("#", 1)[0].split("?", 1)[0])
    if not target or "\\" in target or "\x00" in target or _SCHEME.match(target):
        return None
    if target.startswith("/"):
        return None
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


def _digits(value: str | None, default: int, *, max_digits: int = _MAX_DIGITS) -> int:
    """Inteiro decimal ASCII; vazio ou não ASCII vale ``default``; longo demais é limitado."""
    text = (value or "").strip()
    if not (text.isascii() and text.isdigit()):
        return default
    return int(text) if len(text) <= max_digits else 10**max_digits - 1


def _fragment(href: str) -> str:
    return unquote(href.partition("#")[2])


@dataclass(frozen=True, slots=True)
class _Fmt:
    bold: bool = False
    italic: bool = False
    link: Link | None = None
    pre: bool = False
    raised: bool = False


@dataclass(slots=True)
class _Piece:
    text: str
    fmt: _Fmt = field(default_factory=_Fmt)
    note: FootnoteRef | None = None
    line_break: bool = False
    backlink: bool = False  # lugar de um link de volta removido; sem texto


def _keep_raised_numbers(pieces: list[_Piece]) -> None:
    """Impede que um número sobrescrito se junte ao que vem antes e mude o valor.

    ``3<sup>1</sup>/<sub>2</sub>`` vira "3 1/2", não "31/2"; ``10<sup>6</sup>`` vira "10⁶",
    não "106". Só números: não há sobrescrito Unicode para tudo, e "1<sup>o</sup>" é ordinal.
    """
    text = "".join(LINE_BREAK if p.note or p.line_break else p.text for p in pieces)
    start = 0
    index = 0
    while index < len(pieces):
        first, begin = index, start
        while index < len(pieces) and pieces[index].fmt.raised == pieces[first].fmt.raised:
            piece = pieces[index]
            start += 1 if piece.note or piece.line_break else len(piece.text)
            index += 1
        if not pieces[first].fmt.raised or not begin:
            continue
        before = text[begin - 1]
        fraction = _FRACTION.match(text, begin)
        if fraction is not None and fraction.end(1) <= start:
            if before.isdecimal():
                pieces[first].text = f"\u00a0{pieces[first].text}"
        elif _glues(before) and _RAISED_NUMBER.fullmatch(text, begin, start):
            for piece in pieces[first:index]:
                piece.text = piece.text.translate(_SUPERSCRIPTS)


def _glues(before: str) -> bool:
    """O número vem colado a texto; depois de espaço, barra ou abertura, ele já está separado."""
    return not (
        before.isspace() or before in "/\u2044" or unicodedata.category(before) in ("Ps", "Pi")
    )


def _mark(text: str) -> str:
    """Só letras e números: "[1]" e "1." são a mesma marca; "↩" é vazia."""
    return "".join(char for char in text.casefold() if char.isalnum())


def _trim_mark(pieces: list[_Piece]) -> None:
    """Tira a pontuação que cercava o número da nota quando ela começa pelo link de volta."""
    index = next((i for i, piece in enumerate(pieces) if piece.backlink), None)
    if index is None or "".join(p.text for p in pieces[:index]).strip() not in ("", "[", "("):
        return
    for piece in pieces[:index]:
        piece.text = ""
    for piece in pieces[index + 1 :]:
        if piece.note is not None:
            return
        if piece.text.strip():
            text = piece.text.lstrip()
            match = _AFTER_MARK.match(text)
            piece.text = text[match.end() :].lstrip() if match else text
            return


@dataclass(slots=True)
class _Item:
    id: str
    href: str
    media_type: str
    properties: frozenset[str]


@dataclass(slots=True)
class _Chapter:
    id: str
    heading: Heading | None
    blocks: list[Block] = field(default_factory=list)


class EpubReader:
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
            raise _limit("EPUB excede a profundidade máxima.") from None
        except ValueError:
            # invariantes do modelo (grade de tabela, spans, links) violadas pelo conteúdo
            raise _malformed("Estrutura do EPUB inválida.") from None


class _Run:
    """Estado de uma leitura: um EPUB, uma passada."""

    def __init__(self, attachments_dir: Path | None, limits: ConversionLimits) -> None:
        self._attachments_dir = attachments_dir
        self._limits = limits
        self._zip: SafeZip
        self._items_by_path: dict[str, _Item] = {}
        self._chapters: list[_Chapter] = []
        self._footnotes: list[Footnote] = []
        self._note_ids: dict[tuple[str, str], str] = {}
        self._file_notes: dict[str, list[str]] = {}
        # para achar links de volta sem marca: o bloco de cada id e, por nota (arquivo, id),
        # os blocos que a chamam com o texto da chamada
        self._blocks: dict[tuple[str, str], int] = {}
        self._calls: dict[tuple[str, str], set[tuple[int, str]]] = {}
        self._note_key = ("", "")
        self._block_count = 0
        self._warnings: dict[str, tuple[str, int]] = {}
        self._declared: set[str | None] = set()
        self._itemref_properties: list[frozenset[str]] = []
        self._images: dict[str, Image | None] = {}
        self._image_count = 0
        self._image_bytes = 0
        self._characters = 0
        self._nodes = 0
        self._counted: set[str] = set()
        # contexto do documento em conversão
        self._path = ""
        self._spine = 0
        self._order = 0
        self._note_mode = False
        self._note_paragraphs: list[Paragraph] = []

    # ---------- orquestração ----------
    def run(self, stream: IO[bytes]) -> ReadResult:
        digest = self._sha256(stream)
        with SafeZip(stream, ZipLimits()) as archive:
            self._zip = archive
            package_path = self._package_path()
            self._check_encryption()
            opf = self._parse(package_path, plain=False)
            if _local(opf.tag) != "package":
                raise _malformed()
            base = package_path.rpartition("/")[0]
            manifest = self._manifest(opf, base)
            spine = self._spine_items(opf, manifest)
            self._check_layout(opf, spine)
            documents = [(n, item) for n, (item, linear) in enumerate(spine, start=1) if linear]
            for n, item in documents:
                self._collect_notes(n, item)
            for n, item in documents:
                self._convert(n, item)
            metadata = self._metadata(opf, digest)
        chapters = tuple(
            Chapter(chapter.id, chapter.heading, tuple(chapter.blocks))
            for chapter in self._chapters
        )
        document = SemanticDocument(f"epub-{digest}", metadata, chapters, tuple(self._footnotes))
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

    def _warn(self, code: str, message: str) -> None:
        _, count = self._warnings.get(code, (message, 0))
        self._warnings[code] = (message, count + 1)

    # ---------- ZIP e XML ----------
    def _parse(self, name: str, *, plain: bool) -> Element:
        if name not in self._zip.names():
            raise _malformed()
        data = self._zip.read(name, max_bytes=_XML_MAX_BYTES)
        first = name not in self._counted
        # um arquivo já contado (segunda passada) não gasta o orçamento outra vez
        ceiling = _MAX_NODES - self._nodes if first else _MAX_NODES
        try:
            root = parse_xml(
                data, max_bytes=_XML_MAX_BYTES, max_nodes=ceiling, allow_plain_doctype=plain
            )
        except UndefinedEntityError:
            raise _malformed("XML do EPUB com entidade não declarada.") from None
        except ExtractionError as error:
            if error.code == "XML_MALFORMED":
                raise _malformed("XML do EPUB malformado.") from None
            if error.code == "XML_LIMIT" and "elementos" in str(error):
                raise _limit(_NODES_MESSAGE) from None
            raise
        if first:
            self._counted.add(name)
            self._nodes += sum(1 for _ in root.iter())
            if self._nodes > _MAX_NODES:
                raise _limit(_NODES_MESSAGE)
        return root

    def _package_path(self) -> str:
        container = self._parse("META-INF/container.xml", plain=False)
        if _local(container.tag) != "container":
            raise _malformed()
        names = set(self._zip.names())
        for rootfile in container.iter(f"{{{_NS_CONTAINER}}}rootfile"):
            path = _resolve("", rootfile.get("full-path") or "")
            if path is not None and path in names:
                return path
        raise _malformed("EPUB sem arquivo de pacote (OPF).")

    def _check_encryption(self) -> None:
        names = self._zip.names()
        if any(name.casefold() in _DRM_FILES for name in names):
            raise _drm()
        if "META-INF/encryption.xml" not in names:
            return
        root = self._parse("META-INF/encryption.xml", plain=False)
        for data in root.iter():
            if _local(data.tag) != "EncryptedData":
                continue  # qualquer namespace: o elemento é o que importa
            method = next((c for c in data if _local(c.tag) == "EncryptionMethod"), None)
            if method is None or method.get("Algorithm") not in _OBFUSCATION:
                raise _drm()

    # ---------- OPF ----------
    def _manifest(self, opf: Element, base: str) -> dict[str, _Item]:
        manifest: dict[str, _Item] = {}
        names = set(self._zip.names())
        for element in opf.iter(f"{{{_NS_OPF}}}item"):
            identifier, href = element.get("id"), element.get("href")
            if not identifier or href is None:
                raise _malformed()
            path = _resolve(base, href)
            if path is None or path not in names:
                continue  # item ausente só importa se o spine ou uma imagem o usar
            item = _Item(
                identifier,
                path,
                (element.get("media-type") or "").lower(),
                _tokens(element.get("properties")),
            )
            manifest[identifier] = item
            self._items_by_path[path] = item
        self._declared = {e.get("id") for e in opf.iter(f"{{{_NS_OPF}}}item")}
        return manifest

    def _spine_items(self, opf: Element, manifest: dict[str, _Item]) -> list[tuple[_Item, bool]]:
        spine = opf.find(f"{{{_NS_OPF}}}spine")
        if spine is None:
            raise _malformed("EPUB sem spine.")
        result: list[tuple[_Item, bool]] = []
        refs = spine.findall(f"{{{_NS_OPF}}}itemref")
        if len(refs) > _MAX_SPINE:
            raise _limit("EPUB excede o número máximo de itens do spine.")
        seen: set[str] = set()
        for ref in refs:
            idref = ref.get("idref")
            if idref not in self._declared:
                raise _malformed("Item do spine sem manifesto correspondente.")
            item = manifest.get(idref or "")
            if item is None:
                raise _malformed("Item do spine ausente no arquivo.")
            if item.id in seen or item.href in seen:
                raise _malformed("Item do spine repetido.")
            seen.update((item.id, item.href))
            readable = (
                item.media_type in _XHTML_TYPES
                and "nav" not in item.properties
                and (ref.get("linear") or "yes").lower() != "no"
            )
            if not readable and item.media_type.startswith("image/"):
                self._warn(_IMAGE_WARNING[0], _IMAGE_WARNING[1])
            result.append((item, readable))
            self._itemref_properties.append(_tokens(ref.get("properties")))
        return result

    def _check_layout(self, opf: Element, spine: list[tuple[_Item, bool]]) -> None:
        package_fixed = False
        for meta in opf.iter(f"{{{_NS_OPF}}}meta"):
            text = _clean(meta.text)
            if (meta.get("property") or "").casefold() == "rendition:layout" and (
                text.casefold() == "pre-paginated"
            ):
                package_fixed = True
            if (meta.get("name") or "").casefold() == "fixed-layout" and (
                (meta.get("content") or "").strip().casefold() == "true"
            ):
                package_fixed = True
        for (item, readable), properties in zip(spine, self._itemref_properties, strict=True):
            if not readable:
                continue
            fixed = package_fixed
            both = frozenset(t.casefold() for t in properties | item.properties)
            if "rendition:layout-pre-paginated" in both:
                fixed = True
            elif "rendition:layout-reflowable" in both:
                fixed = False
            if fixed:
                raise UnsupportedDocumentError(
                    "EPUB_FIXED_LAYOUT", "EPUB de layout fixo não é suportado."
                )

    def _metadata(self, opf: Element, digest: str) -> Metadata:
        metadata = opf.find(f"{{{_NS_OPF}}}metadata")
        title = language = author = None
        identifiers: dict[str | None, str] = {}
        first_identifier: str | None = None
        if metadata is not None:
            for element in metadata:
                text = _clean(element.text)
                name = element.tag
                if name == f"{{{_NS_DC}}}title" and title is None and text:
                    title = text
                elif name == f"{{{_NS_DC}}}language" and language is None and text:
                    language = text
                elif name == f"{{{_NS_DC}}}creator" and author is None and text:
                    author = text
                elif name == f"{{{_NS_DC}}}identifier" and text:
                    identifiers[element.get("id")] = text
                    first_identifier = first_identifier or text
        unique = identifiers.get(opf.get("unique-identifier")) or first_identifier
        valid = (
            unique is not None
            and len(unique) <= _MAX_IDENTIFIER
            and not any(c.isspace() or ord(c) < 32 or 0x7F <= ord(c) <= 0x9F for c in unique)
        )
        identifier = unique if valid and unique else f"urn:prometeu:sha256:{digest}"
        if title is None:
            title = next(
                (c.heading.text for c in self._chapters if c.heading and c.heading.text),
                "Sem título",
            )
        return Metadata(title, identifier, language or "und", author)

    # ---------- notas de rodapé (passada 1) ----------
    def _body(self, item: _Item) -> Element:
        root = self._parse(item.href, plain=True)
        body = next((e for e in root.iter() if _local(e.tag) == "body"), None)
        if body is None:
            raise _malformed()
        return body

    @staticmethod
    def _is_note(element: Element) -> bool:
        if _local(element.tag) not in ("aside", "section", "div", "li", "p"):
            return False
        if not element.get("id"):
            return False  # sem id ninguém a referencia: segue como conteúdo comum
        kinds = _tokens(element.get(_EPUB_TYPE))
        roles = _tokens(element.get("role"))
        return bool(kinds & _NOTE_TYPES or roles & {"doc-footnote", "doc-endnote"})

    def _collect_notes(self, spine: int, item: _Item) -> None:
        ids: list[str] = []
        body = self._body(item)
        self._collect_calls(item, body)
        for element in body.iter():
            identifier = element.get("id")
            if identifier and self._is_note(element):
                note_id = f"epub-{spine}-n{len(ids) + 1}"
                ids.append(note_id)
                # id repetido no arquivo: uma nota por ocorrência; a referência vai à primeira
                self._note_ids.setdefault((item.href, identifier), note_id)
        self._file_notes[item.href] = ids

    def _collect_calls(self, item: _Item, body: Element) -> None:
        """Percorre o arquivo guardando a que bloco de texto pertence cada id e cada chamada."""
        self._path = item.href
        stack: list[tuple[Element, int]] = [(body, 0)]
        while stack:
            element, current = stack.pop()
            tag = _local(element.tag)
            if tag in _BLOCKISH or tag in _HEADINGS:
                self._block_count += 1
                current = self._block_count
            identifier = element.get("id")
            if identifier:
                self._blocks.setdefault((item.href, identifier), current)
            if tag == "a" and self._kinds(element) & _CALL_TYPES:
                target = self._target((element.get("href") or "").strip())
                if target is not None:
                    label = _mark("".join(element.itertext()))
                    # a marca vazia aceita o link de volta que é só um símbolo ("↩")
                    self._calls.setdefault(target, set()).update({(current, label), (current, "")})
            stack.extend((child, current) for child in reversed(element))

    # ---------- conversão (passada 2) ----------
    def _next_id(self, prefix: str = "") -> str:
        self._order += 1
        return f"epub-{self._spine}-{prefix}{self._order}"

    def _convert(self, spine: int, item: _Item) -> None:
        self._path, self._spine, self._order = item.href, spine, 0
        body = self._body(item)
        self._note_mode = False
        pieces: list[_Piece] = []
        self._flow(body, pieces)
        self._flush(pieces)
        queue = iter(self._file_notes.get(item.href, ()))
        for element in body.iter():
            if element.get("id") and self._is_note(element):
                self._convert_note(next(queue), element)

    def _convert_note(self, note_id: str, element: Element) -> None:
        self._note_mode, self._note_paragraphs = True, []
        self._note_key = (self._path, element.get("id") or "")
        pieces: list[_Piece] = []
        self._flow(element, pieces)
        self._flush(pieces)
        self._note_mode = False
        blocks = tuple(self._note_paragraphs)
        self._note_paragraphs = []
        self._footnotes.append(Footnote(note_id, blocks))

    def _count(self, runs: tuple[Inline, ...]) -> None:
        self._characters += sum(len(run.text) for run in runs)
        if self._characters > self._limits.max_characters:
            raise _limit("Documento excede o limite de caracteres.")

    @staticmethod
    def _break_line(runs: list[Inline]) -> None:
        while runs and runs[-1].note is None:
            text = runs[-1].text.rstrip(" ")
            if text:
                runs[-1] = replace(runs[-1], text=text)
                break
            runs.pop()
        if runs:  # quebra no início do bloco não separa nada
            runs.append(Inline(LINE_BREAK))

    def _runs(self, pieces: list[_Piece]) -> tuple[Inline, ...]:
        _keep_raised_numbers(pieces)
        runs: list[Inline] = []
        last_space, last_pre = True, False
        for piece in pieces:
            if piece.note is not None:
                runs.append(Inline("", note=piece.note))
                last_space = False
                continue
            if piece.line_break:
                self._break_line(runs)
                last_space, last_pre = True, False
                continue
            text = piece.text
            if not piece.fmt.pre:
                text = _HTML_SPACE.sub(" ", text)
                if last_space and text.startswith(" "):
                    text = text[1:]
            text = unicodedata.normalize("NFC", text)
            if not text:
                continue
            last_space, last_pre = text[-1] in " \n", piece.fmt.pre
            fmt = piece.fmt
            # um trecho por nó de texto: as fronteiras de elemento ficam visíveis no modelo
            runs.append(Inline(text, fmt.bold, fmt.italic, link=fmt.link))
        while runs and runs[-1].note is None and not runs[-1].text.strip(f" {LINE_BREAK}"):
            runs.pop()
        if runs and runs[-1].note is None and not last_pre:
            runs[-1] = replace(runs[-1], text=runs[-1].text.rstrip(" "))
        return tuple(runs)

    @staticmethod
    def _has_content(runs: tuple[Inline, ...]) -> bool:
        return any(run.note is not None or run.text.strip() for run in runs)

    def _flush(self, pieces: list[_Piece]) -> None:
        if self._note_mode:
            _trim_mark(pieces)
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

    # ---------- fluxo de blocos ----------
    def _flow(self, element: Element, pieces: list[_Piece]) -> None:
        if element.text:
            pieces.append(_Piece(element.text))
        for child in element:
            self._flow_node(child, pieces)
            if child.tail:
                pieces.append(_Piece(child.tail))

    def _flow_node(self, element: Element, pieces: list[_Piece]) -> None:
        tag = _local(element.tag)
        if tag in _SKIPPED or self._is_note(element):
            return
        if tag in _HEADINGS and not self._note_mode:
            self._flush(pieces)
            self._heading(_HEADINGS[tag], element)
        elif tag in _CONTAINERS:
            self._flush(pieces)
            self._flow(element, pieces)
            self._flush(pieces)
        elif tag in ("ul", "ol") and not self._note_mode:
            self._flush(pieces)
            block = self._list(element)
            if block is not None:
                self._add_block(block)
        elif tag == "table" and not self._note_mode:
            self._flush(pieces)
            self._table(element, pieces)
        elif tag in _PARAGRAPHS or tag in _HEADINGS or tag in ("ul", "ol", "table"):
            self._flush(pieces)
            self._children(element, pieces, _Fmt(pre=tag == "pre"), sink=True)
            self._flush(pieces)
        else:
            self._node(element, pieces, _Fmt(), sink=True)

    def _heading(self, level: int, element: Element) -> None:
        pieces: list[_Piece] = []
        self._children(element, pieces, _Fmt(), sink=False)
        # título é uma linha só: a quebra vira espaço
        runs = self._runs([_Piece(" ", p.fmt) if p.line_break else p for p in pieces])
        if not self._has_content(runs):
            return
        self._count(runs)
        if level == 1:
            chapter_id = self._next_id()
            self._chapters.append(_Chapter(chapter_id, Heading(self._next_id(), 1, runs)))
        else:
            self._add_block(Heading(self._next_id(), level, runs))

    # ---------- texto corrido ----------
    def _children(self, element: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool) -> None:
        if element.text:
            pieces.append(_Piece(element.text, fmt))
        for child in element:
            self._node(child, pieces, fmt, sink=sink)
            if child.tail:
                pieces.append(_Piece(child.tail, fmt))

    def _node(self, element: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool) -> None:
        tag = _local(element.tag)
        if tag in _SKIPPED or self._is_note(element):
            return
        if tag == "br":
            pieces.append(_Piece("", fmt, line_break=True))
        elif tag == "img":
            self._inline_image(element, pieces, fmt, sink=sink)
        elif tag == "a":
            self._anchor(element, pieces, fmt, sink=sink)
        elif tag in ("strong", "b"):
            self._children(element, pieces, replace(fmt, bold=True), sink=sink)
        elif tag in ("em", "i"):
            self._children(element, pieces, replace(fmt, italic=True), sink=sink)
        elif tag == "sup":
            self._children(element, pieces, replace(fmt, raised=True), sink=sink)
        elif tag in _BLOCKISH or tag in _HEADINGS:
            pieces.append(_Piece(" ", fmt))
            self._children(element, pieces, replace(fmt, pre=fmt.pre or tag == "pre"), sink=False)
            pieces.append(_Piece(" ", fmt))
        else:
            self._children(element, pieces, fmt, sink=sink)

    @staticmethod
    def _kinds(element: Element) -> frozenset[str]:
        return _tokens(element.get(_EPUB_TYPE)) | _tokens(element.get("role"))

    def _target(self, href: str) -> tuple[str, str] | None:
        """``(arquivo, id)`` de um link interno do livro."""
        file = href.partition("#")[0]
        path = self._path if not file else _resolve(self._path.rpartition("/")[0], file)
        return (path, _fragment(href)) if path else None

    def _is_backlink(self, element: Element, href: str) -> bool:
        """Link de volta sem marca: dentro da nota, aponta para o bloco que a chama e só repete
        o texto da chamada ou um símbolo. Com qualquer outro texto, o link é conteúdo."""
        target = self._target(href) if self._note_mode else None
        block = self._blocks.get(target) if target else None
        if block is None:
            return False
        mark = _mark("".join(element.itertext()))
        return (block, mark) in self._calls.get(self._note_key, ())

    def _anchor(self, element: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool) -> None:
        kinds = self._kinds(element)
        href = (element.get("href") or "").strip()
        if kinds & {"backlink", "doc-backlink"} or self._is_backlink(element, href):
            pieces.append(_Piece("", fmt, backlink=True))
            return
        if kinds & _CALL_TYPES:
            target = self._target(href)
            note_id = self._note_ids.get(target) if target else None
            if note_id is not None:
                pieces.append(_Piece("", fmt, FootnoteRef(note_id)))
                return
        link = fmt.link
        scheme = _SCHEME.match(href)
        if scheme is not None:
            try:
                if scheme.group(0)[:-1].lower() not in _SAFE_SCHEMES:
                    raise ValueError
                link = Link(href)  # o ``title`` não é usado pelo modelo e é descartado
            except ValueError:
                self._warn(
                    "LINK_DROPPED",
                    "Link com esquema não permitido foi removido; o texto foi mantido.",
                )
        self._children(element, pieces, replace(fmt, link=link), sink=sink)

    # ---------- listas e tabelas ----------
    def _list(self, element: Element) -> ListBlock | None:
        identifier = self._next_id()
        start = (
            _digits(element.get("start"), 1, max_digits=_MAX_START_DIGITS)
            if _local(element.tag) == "ol"
            else 1
        )
        items: list[ListItem] = []
        for child in element:
            if _local(child.tag) == "li" and not self._is_note(child):
                items.append(self._list_item(child))
        if not items:
            return None
        return ListBlock(identifier, _local(element.tag) == "ol", tuple(items), start)

    def _list_item(self, element: Element) -> ListItem:
        identifier = self._next_id()
        pieces: list[_Piece] = []
        children: list[ListBlock] = []
        if element.text:
            pieces.append(_Piece(element.text))
        for child in element:
            if _local(child.tag) in ("ul", "ol"):
                nested = self._list(child)
                if nested is not None:
                    children.append(nested)
            else:
                self._node(child, pieces, _Fmt(), sink=False)
            if child.tail:
                pieces.append(_Piece(child.tail))
        runs = self._runs(pieces)
        self._count(runs)
        return ListItem(identifier, runs, tuple(children))

    def _table(self, element: Element, pieces: list[_Piece]) -> None:
        identifier = self._next_id()
        rows: list[tuple[Cell, ...]] = []
        header_rows = 0
        for section in element:
            tag = _local(section.tag)
            if tag == "caption":
                self._flush(pieces)
                self._children(section, pieces, _Fmt(), sink=False)
                self._flush(pieces)
                continue
            if tag == "tr":
                candidates = [section]
            elif tag in ("thead", "tbody", "tfoot"):
                candidates = list(section)
            else:
                candidates = []
            for row in candidates:
                if _local(row.tag) != "tr":
                    continue
                cells = tuple(self._cell(c) for c in row if _local(c.tag) in ("td", "th"))
                if cells:
                    rows.append(cells)
                    if tag == "thead":
                        header_rows += 1
        if rows:
            self._add_block(Table(identifier, header_rows, tuple(rows)))

    def _cell(self, element: Element) -> Cell:
        pieces: list[_Piece] = []
        self._children(element, pieces, _Fmt(), sink=False)
        runs = self._runs(pieces)
        self._count(runs)
        return Cell(
            runs,
            self._span(element.get("colspan")),
            self._span(element.get("rowspan")),
            _local(element.tag) == "th",
        )

    @staticmethod
    def _span(value: str | None) -> int:
        return _digits(value, 1) or 1

    # ---------- imagens ----------
    def _inline_image(
        self, element: Element, pieces: list[_Piece], fmt: _Fmt, *, sink: bool
    ) -> None:
        alt = _clean(element.get("alt"))
        can_emit = sink and not self._note_mode
        image = self._image(element, alt) if can_emit else None
        if image is not None:
            self._flush(pieces)
            self._add_block(image)
            return
        if not can_emit:
            self._warn(_IMAGE_WARNING[0], _IMAGE_WARNING[1])
        if alt:
            pieces.append(_Piece(f" {alt} ", fmt))

    def _image(self, element: Element, alt: str) -> Image | None:
        path = _resolve(self._path.rpartition("/")[0], element.get("src") or "")
        if path is not None and path in self._images:
            cached = self._images[path]
            if cached is None:
                self._warn(_IMAGE_WARNING[0], _IMAGE_WARNING[1])
                return None
            return replace(cached, id=self._next_id(), alt=alt)
        image = self._store_image(path, alt) if path is not None else None
        if path is not None:
            self._images[path] = image
        if image is None:
            self._warn(_IMAGE_WARNING[0], _IMAGE_WARNING[1])
        return image

    def _store_image(self, path: str, alt: str) -> Image | None:
        item = self._items_by_path.get(path)
        if item is None or item.media_type not in _IMAGE_EXTENSIONS:
            return None
        if self._image_count >= _MAX_IMAGES:
            raise ExtractionError("ZIP_LIMIT", "EPUB com imagens demais.")
        data = self._zip.read(path, max_bytes=_MAX_IMAGE_BYTES)
        self._image_bytes += len(data)
        if self._image_bytes > _MAX_IMAGES_TOTAL:
            raise ExtractionError("ZIP_LIMIT", "Imagens do EPUB excedem o tamanho total máximo.")
        if not data or not _MAGIC[item.media_type](data):
            return None
        if self._attachments_dir is None:
            raise InputError("INPUT_UNREADABLE", "Diretório de anexos não informado ao leitor.")
        self._image_count += 1
        name, digest = store_attachment(
            self._attachments_dir,
            data,
            _IMAGE_EXTENSIONS[item.media_type],
            error_code="EPUB_MALFORMED",
        )
        return Image(self._next_id(), name, alt, item.media_type, digest, len(data))
