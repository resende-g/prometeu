"""Exportador do `SemanticDocument` para uma nota Markdown de documento (design, seção 6).

A saída é determinística: a mesma entrada gera os mesmos bytes (UTF-8, LF). O texto do
documento vem de arquivo hostil e é tratado como dado: nunca vira sintaxe de Markdown,
de Obsidian (wikilink, embed, comentário ``%%``, tag, âncora ``^id``, callout) nem HTML,
e não imita a sentinela da seção do usuário. As garantias, em ordem de força:

1. todo texto passa por ``normalize_text``: qualquer sequência de controles ASCII, C1,
   U+2028/2029 e espaços vira um espaço (NBSP é preservado), substituto isolado vira
   U+FFFD e caractere de formatação (categoria ``Cf``: bidi como U+202E, U+200B, U+FEFF,
   hífen opcional U+00AD, marcas de tag) é **removido**, não trocado: remover não deixa
   resíduo no meio de palavras (hífen opcional de PDF) e não cria U+FFFD. Cada bloco vira,
   portanto, **uma única linha**. A quebra de linha do documento é um ``Inline`` com
   exatamente ``LINE_BREAK`` e sai como ``<br>``, ainda na mesma linha da nota;
2. o texto é escrito com ``escape_text`` (``\\`` antes da pontuação que tem significado,
   e de ``:`` em ``://``, ``.`` em ``www.`` e ``@`` para nada virar autolink), o que
   desfaz-se por inteiro com a regra de escape do CommonMark;
3. o que vai para o frontmatter é texto simples entre aspas, sem ``[[``/``]]`` (o
   Obsidian transforma colchetes duplos de propriedades em link) e sem ``%%`` literal;
4. tabela com mescla vira ``<table>`` em que toda pontuação com significado vira
   entidade numérica; o HTML emitido é só o do próprio exportador.

Tudo que ``normalize_text`` e ``escape_text`` fazem é a normalização que o validador
(F12) deve repetir para comparar o texto da nota com o do documento.
"""

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC
from typing import Any

from prometeu.document.contracts import Diagnostic, ExportError, Severity
from prometeu.document.ingest import (
    AttachmentRef,
    MarkdownOptions,
    NotaMarkdown,
    SourceFile,
    is_safe_attachment_name,
)
from prometeu.document.model import (
    LINE_BREAK,
    Block,
    Chapter,
    Heading,
    Image,
    Inline,
    Link,
    ListBlock,
    Paragraph,
    SemanticDocument,
    Table,
    block_runs,
)
from prometeu.document.serialization import MAX_LIST_DEPTH
from prometeu.markdown import frontmatter

SENTINEL = "%% prometeu:usuario %%"
USER_HEADING = "## Notas"
FORMAT_VERSION = 1

_WHITESPACE = re.compile(r"[\x00-\x20\x7f-\x9f\u2028\u2029]+")
_SURROGATE = re.compile(r"[\ud800-\udfff]")
_FORMAT = re.compile(f"[{frontmatter.FORMAT_CHARS}]")
_SPACES = re.compile(r" {2,}")
_ESCAPED = frozenset("\\`*_[]<>|~^%=$#!&")
_ESCAPED_IN_CONTEXT = frozenset("-+.):@")  # só no início de linha ou para evitar autolink
_ESCAPED_IN_TITLE = frozenset('"()')  # título de link entre aspas
ESCAPABLE = (
    _ESCAPED | _ESCAPED_IN_CONTEXT | _ESCAPED_IN_TITLE
)  # tudo que o escritor pode emitir depois de ``\\``
_SCHEME_COLON = re.compile(r":(?=//)")
_WWW_DOT = re.compile(r"www\.", re.IGNORECASE)
_NUMERIC_ALT = re.compile(r"[0-9]+(?:[xX][0-9]+)?")
_NUMBERED = re.compile(r"([0-9]{1,9})([.)])(?= |$)")
_LANGUAGE = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,4}")
_HREF_ENCODED = {
    "<": "%3C", ">": "%3E", "\\": "%5C", "|": "%7C", "[": "%5B", "]": "%5D",
    "(": "%28", ")": "%29", '"': "%22", "`": "%60", " ": "%20",
}  # fmt: skip
_BARE_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")
_DEFINITION_START = re.compile(r"^(\[\^[0-9]+\]):")
_HTML_ENTITY = frozenset("&<>\"'[]|\\`*_~^%=$#!(){}@")
_MAX_ORDINAL = 999_999_999
_EDGE = " \u00a0"
_UNHASHED = frozenset({"gerado_sha256", "tags"})  # `tags` é gerada vazia, mas é do usuário
_ALT_PREFIX = "imagem "


# --- texto -----------------------------------------------------------------------------


def normalize_text(text: str) -> str:
    """Espaço em branco vira um espaço; substituto isolado vira U+FFFD; caractere ``Cf`` é
    removido; NBSP é preservado."""
    return _WHITESPACE.sub(" ", _FORMAT.sub("", _SURROGATE.sub("\ufffd", text)))


def escape_text(text: str, *, line_start: bool = False) -> str:
    """``\\`` antes de cada caractere com significado; com ``line_start``, também de
    ``-``, ``+`` e ``<número>.``/``<número>)`` no início da linha. Também neutraliza
    autolinks do GFM e do Obsidian (``http://``, ``www.``, e-mail) com ``\\:``, ``\\.`` e
    ``\\@``: ``unescape(saída) == texto`` continua valendo."""
    escaped = "".join("\\" + char if char in _ESCAPED else char for char in text)
    escaped = _SCHEME_COLON.sub("\\\\:", escaped)
    escaped = _WWW_DOT.sub(lambda m: m.group()[:-1] + "\\.", escaped)
    escaped = escaped.replace("@", "\\@")
    if not line_start:
        return escaped
    if escaped[:1] in ("-", "+"):
        return "\\" + escaped
    match = _NUMBERED.match(escaped)
    if match:
        return match.group(1) + "\\" + escaped[match.start(2) :]
    return escaped


def slugify(title: str) -> str:
    """Título em NFKD, ASCII minúsculo ``[a-z0-9-]``, até 60 caracteres; vazio: ``documento``."""
    ascii_text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:60].strip("-")
    return slug or "documento"


def _meta_text(text: str) -> str:
    """Texto de metadado: uma linha, sem ``[[``/``]]`` (o Obsidian os transforma em link)."""
    flat = normalize_text(text).strip(" ")
    return re.sub(r"\](?=\])", "] ", re.sub(r"\[(?=\[)", "[ ", flat))


def _href_char(char: str) -> str:
    if char in _HREF_ENCODED:
        return _HREF_ENCODED[char]
    if (
        char.isspace()
        or unicodedata.category(char) in ("Cc", "Cf", "Cs", "Zl", "Zp")
        or _FORMAT.fullmatch(char)
    ):
        return "".join(f"%{byte:02X}" for byte in char.encode("utf-8", "replace"))
    return char


def _href(href: str) -> str:
    """Todo ``%`` da saída é seguido de dois hexadecimais: ``%%`` (comentário do Obsidian)
    não nasce nem por ``%<``, que antes virava ``%%3C``."""
    safe = _BARE_PERCENT.sub("%25", href)
    return "".join(_href_char(char) for char in safe)


class _AnyLabel(dict[str, int]):
    def __missing__(self, key: str) -> int:
        return 0


def link_title_text(link: Link) -> str:
    """Título do link como o leitor o recupera (``""`` se não há)."""
    return normalize_text(link.title).strip(" ") if link.title else ""


def expected_links(runs: Iterable[Inline], *, html: bool = False) -> tuple[tuple[str, str], ...]:
    """``(href, título)`` de cada link que o exportador emite para ``runs``, na ordem, com o
    ``href`` já codificado. Em Markdown, peça só de espaços não vira link; em HTML vira.
    É a mesma fusão de peças do exportador: o validador compara com o que lê da nota."""
    found: list[tuple[str, str]] = []
    for piece in _pieces(runs, _AnyLabel()):
        if piece.label is not None or piece.link is None:
            continue
        if not html and not _split_edges(piece.text)[1]:
            continue
        found.append((_href(piece.link.href), link_title_text(piece.link)))
    return tuple(found)


def _html_text(text: str) -> str:
    special = {m.start() for m in _SCHEME_COLON.finditer(text)}
    special |= {m.end() - 1 for m in _WWW_DOT.finditer(text)}
    return "".join(
        f"&#{ord(c)};" if c in _HTML_ENTITY or i in special else c for i, c in enumerate(text)
    )


# --- inline ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Piece:
    text: str
    bold: bool = False
    italic: bool = False
    link: Link | None = None
    label: int | None = None  # rótulo de nota de rodapé; então `text` é vazio

    @property
    def is_break(self) -> bool:
        return self.text == LINE_BREAK


def _pieces(runs: Iterable[Inline], labels: Mapping[str, int]) -> list[_Piece]:
    merged: list[_Piece] = []
    for run in runs:
        if run.note is not None:
            merged.append(_Piece("", label=labels[run.note.note_id]))
            continue
        if run.text == LINE_BREAK:
            merged.append(_Piece(LINE_BREAK))
            continue
        text = normalize_text(run.text)
        if not text:
            continue
        last = merged[-1] if merged else None
        if (
            last is not None
            and last.label is None
            and not last.is_break
            and (last.bold, last.italic, last.link) == (run.bold, run.italic, run.link)
        ):
            merged[-1] = replace(last, text=last.text + text)
        else:
            merged.append(_Piece(text, run.bold, run.italic, run.link))
    pieces: list[_Piece] = []
    for piece in merged:
        if piece.label is not None:
            pieces.append(piece)
            continue
        if piece.is_break:
            _trim_end(pieces, " ")
            if pieces:
                pieces.append(piece)
            continue
        text = _SPACES.sub(" ", piece.text)
        previous = pieces[-1] if pieces else None
        if previous is None or (previous.label is None and previous.text[-1] in f" {LINE_BREAK}"):
            text = text.lstrip(" ")
        if text:
            pieces.append(replace(piece, text=text))
    _trim_end(pieces, f" {LINE_BREAK}")
    return pieces


def _trim_end(pieces: list[_Piece], chars: str) -> None:
    while pieces and pieces[-1].label is None:
        trimmed = pieces[-1].text.rstrip(chars)
        if trimmed:
            pieces[-1] = replace(pieces[-1], text=trimmed)
            break
        pieces.pop()


def _split_edges(text: str) -> tuple[str, str, str]:
    core = text.strip(_EDGE)
    if not core:
        return text, "", ""
    start = text.index(core[0])
    return text[:start], core, text[start + len(core) :]


def _flank_unsafe(char: str) -> bool:
    """Espaço Unicode ou pontuação/símbolo (P*, S*): nessa borda ``*`` pode não abrir/fechar."""
    return char.isspace() or unicodedata.category(char)[0] in "PS"


def _emphasize(text: str, piece: _Piece, *, html: bool) -> str:
    if html:
        if piece.italic:
            text = f"<em>{text}</em>"
        return f"<strong>{text}</strong>" if piece.bold else text
    marks = ("**" if piece.bold else "") + ("*" if piece.italic else "")
    return f"{marks}{text}{marks}"


def _markdown_inline(
    runs: Iterable[Inline],
    labels: Mapping[str, int],
    *,
    line_start: bool = False,
    emphasis: bool = True,
) -> str:
    """``**``/``*`` só quando a regra de flanqueamento do CommonMark garante abrir e fechar
    (bordas alfanuméricas, sem outra ênfase colada); senão ``<strong>``/``<em>``."""
    out: list[str] = []
    starred = False  # a peça anterior terminou em marcador ``*`` colado ao fim
    for piece in _pieces(runs, labels):
        if piece.label is not None:
            out.append(f"[^{piece.label}]")
            starred = False
            continue
        if piece.is_break:
            out.append("<br>")
            starred = False
            continue
        lead, core, trail = _split_edges(piece.text)
        if not core:
            out.append(piece.text)
            starred = False
            continue
        text = escape_text(core, line_start=line_start and not out and not lead)
        if piece.link is not None:
            text = f"[{text}]({_href(piece.link.href)}{_link_title(piece.link)})"
        marked = emphasis and (piece.bold or piece.italic)
        html = marked and (
            _flank_unsafe(text[0]) or _flank_unsafe(text[-1]) or (starred and not lead)
        )
        if marked:
            text = _emphasize(text, piece, html=html)
        starred = marked and not html and not trail
        out.append(f"{lead}{text}{trail}")
    # ``[^N]:`` no início da linha seria uma definição de nota de rodapé viva.
    return _DEFINITION_START.sub(lambda m: m.group(1) + "\\:", "".join(out), count=1)


def _link_title(link: Link) -> str:
    if link.title is None:
        return ""
    title = normalize_text(link.title).strip(" ")
    if not title:
        return ""
    escaped = escape_text(title).replace('"', '\\"').replace("(", "\\(").replace(")", "\\)")
    return f' "{escaped}"'


def _html_inline(runs: Iterable[Inline], labels: Mapping[str, int]) -> str:
    out: list[str] = []
    for piece in _pieces(runs, labels):
        if piece.label is not None:
            out.append(f"<sup>{piece.label}</sup>")
            continue
        if piece.is_break:
            out.append("<br>")
            continue
        text = _html_text(piece.text)
        if piece.link is not None:
            href = _href(piece.link.href).replace("&", "&amp;")
            title = ""
            if piece.link.title and normalize_text(piece.link.title).strip(" "):
                title = f' title="{_html_text(normalize_text(piece.link.title).strip(" "))}"'
            text = f'<a href="{href}"{title}>{text}</a>'
        if piece.italic:
            text = f"<em>{text}</em>"
        if piece.bold:
            text = f"<strong>{text}</strong>"
        out.append(text)
    return "".join(out)


# --- blocos ----------------------------------------------------------------------------


class Anchors:
    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def next(self, kind: str) -> str:
        count = self._counts.get(kind, 0) + 1
        self._counts[kind] = count
        return f"{kind}-{count:04d}"


def render_list(
    block: ListBlock,
    labels: Mapping[str, int],
    anchors: Anchors,
    *,
    variant: int = 0,
    indent: str = "",
    depth: int = 1,
) -> str:
    """Uma linha por item, com ``^i-NNNN``; ``variant`` alterna o marcador entre listas vizinhas.

    Mais de ``MAX_LIST_DEPTH`` níveis (o limite da leitura do JSON) é recusado."""
    if depth > MAX_LIST_DEPTH:
        raise _unsupported("Listas aninhadas além do limite do exportador Markdown.")
    start = block.start
    if not 0 <= start <= _MAX_ORDINAL - len(block.items):
        start = 1
    lines: list[str] = []
    for offset, item in enumerate(block.items):
        if block.ordered:
            marker = f"{start + offset}{'.' if variant % 2 == 0 else ')'} "
        else:
            marker = "- " if variant % 2 == 0 else "* "
        text = _markdown_inline(item.runs, labels, line_start=True)
        anchor = anchors.next("i")
        lines.append(f"{indent}{marker}{text} ^{anchor}" if text else f"{indent}{marker}^{anchor}")
        child_indent = indent + " " * len(marker)
        for position, child in enumerate(item.children):
            lines.append(
                render_list(
                    child, labels, anchors, variant=position, indent=child_indent, depth=depth + 1
                )
            )
    return "\n".join(lines)


def _is_plain_table(table: Table) -> bool:
    return table.header_rows == 1 and all(
        cell.colspan == 1 and cell.rowspan == 1 for row in table.rows for cell in row
    )


def render_table(table: Table, labels: Mapping[str, int], anchors: Anchors) -> tuple[str, bool]:
    """Devolve ``(texto, como_html)``. GFM com 1 linha de cabeçalho e sem mescla; senão HTML."""
    if _is_plain_table(table):
        rows = [
            "| " + " | ".join(_markdown_inline(cell.runs, labels) for cell in row) + " |"
            for row in table.rows
        ]
        separator = "| " + " | ".join("---" for _ in table.rows[0]) + " |"
        text = "\n".join([rows[0], separator, *rows[1:]])
        return f"{text}\n\n^{anchors.next('t')}", False
    lines = ["<table>"]
    sections = (
        ("thead", table.rows[: table.header_rows]),
        ("tbody", table.rows[table.header_rows :]),
    )
    for name, rows_ in sections:
        if not rows_:
            continue
        lines.append(f"<{name}>")
        for row in rows_:
            cells = []
            for cell in row:
                tag = "th" if cell.header or name == "thead" else "td"
                spans = (f' colspan="{cell.colspan}"' if cell.colspan > 1 else "") + (
                    f' rowspan="{cell.rowspan}"' if cell.rowspan > 1 else ""
                )
                cells.append(f"<{tag}{spans}>{_html_inline(cell.runs, labels)}</{tag}>")
            lines.append("<tr>" + "".join(cells) + "</tr>")
        lines.append(f"</{name}>")
    lines.append("</table>")
    return "\n".join(lines) + f"\n\n^{anchors.next('t')}", True


# --- documento -------------------------------------------------------------------------


def _unsupported(message: str) -> ExportError:
    return ExportError("MARKDOWN_UNSUPPORTED_BLOCK", message)


def _check_list_depth(document: SemanticDocument) -> None:
    """Confere a profundidade das listas sem recursão, antes de qualquer passada recursiva."""
    stack = [
        (block, 1)
        for chapter in document.chapters
        for block in chapter.blocks
        if isinstance(block, ListBlock)
    ]
    while stack:
        block, depth = stack.pop()
        if depth > MAX_LIST_DEPTH:
            raise _unsupported("Listas aninhadas além do limite do exportador Markdown.")
        stack.extend((child, depth + 1) for item in block.items for child in item.children)


def _footnote_labels(document: SemanticDocument) -> dict[str, int]:
    """Rótulos ``1..n`` pela ordem da primeira referência; notas sem referência vão ao fim."""
    labels: dict[str, int] = {}
    order: list[str] = []
    by_id = {note.id: note for note in document.footnotes}

    def see(runs: Iterable[Inline]) -> None:
        for run in runs:
            if run.note is not None and run.note.note_id not in labels:
                labels[run.note.note_id] = len(labels) + 1
                order.append(run.note.note_id)

    def drain(start: int) -> None:
        index = start
        while index < len(order):
            for paragraph in by_id[order[index]].blocks:
                see(paragraph.runs)
            index += 1

    for chapter in document.chapters:
        if chapter.heading is not None:
            see(chapter.heading.runs)
        for block in chapter.blocks:
            if not isinstance(block, Image):
                see(block_runs(block))
    drain(0)
    for note in document.footnotes:
        if note.id not in labels:
            labels[note.id] = len(labels) + 1
            order.append(note.id)
            drain(len(order) - 1)
    return labels


def _timestamp(options: MarkdownOptions) -> str:
    moment = options.ingested_at
    moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(meta: Mapping[str, Any], generated: str) -> str:
    """SHA-256 do frontmatter sem ``gerado_sha256`` e sem ``tags`` + corpo até a sentinela."""
    covered = {key: value for key, value in meta.items() if key not in _UNHASHED}
    return hashlib.sha256((frontmatter.render(covered) + generated).encode("utf-8")).hexdigest()


def verify_generated_hash(text: str) -> bool:
    """``True`` se a parte gerada da nota não mudou desde a exportação.

    A parte gerada é o frontmatter das chaves que o exportador gera (``frontmatter.
    GENERATED_KEYS``, sem ``gerado_sha256``) e o corpo até a linha-sentinela, inclusive.
    Qualquer outra chave (``tags``, ``aliases``, ``cssclasses``...) é do usuário, em qualquer
    forma YAML, e não conta. Mexer em ``## Notas`` ou nelas devolve ``True``. Falta de hash
    ou de sentinela devolve ``False``. CRLF, BOM ou frontmatter fora do subconjunto levantam
    ``ExportError`` (``MARKDOWN_FRONTMATTER_INVALID``).
    """
    header = frontmatter.parse_tolerant(text)
    data, body = header.data, header.body
    stored = data.get("gerado_sha256")
    marker = "\n" + SENTINEL + "\n"
    end = body.find(marker)
    if not isinstance(stored, str) or end < 0:
        return False
    return _digest(data, body[: end + len(marker)]) == stored


class _Body:
    """Acumula os blocos da nota, os avisos e os anexos citados."""

    def __init__(self, stem: str, labels: Mapping[str, int]) -> None:
        self.stem = stem
        self.labels = labels
        self.anchors = Anchors()
        self.parts: list[str] = []
        self.attachments: dict[str, AttachmentRef] = {}
        self.html_tables = 0
        self.dropped_images = 0
        self._list_run = 0

    def add(self, block: Block) -> None:
        if isinstance(block, ListBlock):
            self.parts.append(render_list(block, self.labels, self.anchors, variant=self._list_run))
            self._list_run += 1
            return
        self._list_run = 0
        if isinstance(block, Heading):
            self.heading(block)
        elif isinstance(block, Paragraph):
            text = _markdown_inline(block.runs, self.labels, line_start=True)
            if text:
                self.parts.append(f"{text} ^{self.anchors.next('p')}")
        elif isinstance(block, Table):
            text, as_html = render_table(block, self.labels, self.anchors)
            self.html_tables += as_html
            self.parts.append(text)
        elif isinstance(block, Image):
            self.image(block)
        else:
            raise _unsupported("Bloco não suportado pelo exportador Markdown.")

    def heading(self, heading: Heading) -> None:
        text = _markdown_inline(heading.runs, self.labels, emphasis=False)
        if text:
            self.parts.append(f"{'#' * heading.level} {text}")

    def image(self, image: Image) -> None:
        """Embute ``![[prometeu/anexos/<nota>/<nome>|alt]]``. Nome inseguro, ou igual (sem
        distinguir maiúsculas) a outro anexo com SHA-256 diferente, descarta a imagem com o
        aviso ``IMAGE_UNSUPPORTED`` e mantém o ``alt`` como parágrafo de texto escapado."""
        known = self.attachments.get(image.attachment.casefold())
        if not is_safe_attachment_name(image.attachment) or (
            known is not None and known.sha256 != image.sha256
        ):
            self.dropped_images += 1
            alt = escape_text(
                _SPACES.sub(" ", normalize_text(image.alt)).strip(" "), line_start=True
            )
            if alt:
                self.parts.append(f"{alt} ^{self.anchors.next('p')}")
            return
        if known is None:
            known = AttachmentRef(image.attachment, image.sha256)
            self.attachments[image.attachment.casefold()] = known
        alt = re.sub(r"[\[\]|\\]", " ", normalize_text(image.alt))
        alt = _SPACES.sub(" ", alt.replace("%%", "% %")).strip(" ")
        if _NUMERIC_ALT.fullmatch(alt):  # ``|100`` redimensiona a imagem no Obsidian
            alt = _ALT_PREFIX + alt
        target = f"prometeu/anexos/{self.stem}/{known.name}"
        self.parts.append(f"![[{target}|{alt}]]" if alt else f"![[{target}]]")

    def chapters(self, chapters: Sequence[Chapter]) -> None:
        for chapter in chapters:
            if chapter.heading is not None:
                self.heading(chapter.heading)
                self._list_run = 0
            for block in chapter.blocks:
                self.add(block)


class MarkdownNoteExporter:
    """Implementa o Protocol `MarkdownExporter`."""

    def export(
        self, document: SemanticDocument, source: SourceFile, options: MarkdownOptions
    ) -> NotaMarkdown:
        _check_list_depth(document)
        return self._export(document, source, options)

    def _export(
        self, document: SemanticDocument, source: SourceFile, options: MarkdownOptions
    ) -> NotaMarkdown:
        short = source.sha256[:8]
        plain_title = normalize_text(document.metadata.title).strip(" ")
        stem = f"{slugify(plain_title)}-{short}"
        labels = _footnote_labels(document)
        body = _Body(stem, labels)

        first = document.chapters[0].heading if document.chapters else None
        if plain_title and not (
            first is not None and normalize_text(first.text).strip(" ") == plain_title
        ):
            body.parts.append(f"# {escape_text(plain_title)}")
        body.chapters(document.chapters)
        body.parts.extend(self._footnotes(document, labels))
        content = "\n\n".join(body.parts)
        generated = ("\n" + content + "\n\n" if content else "\n") + SENTINEL + "\n"

        meta = self._metadata(document, source, options, short, _meta_text(plain_title))
        digest = _digest(meta, generated)
        text = (
            frontmatter.render({**meta, "gerado_sha256": digest}) + generated + USER_HEADING + "\n"
        )
        return NotaMarkdown(
            f"{stem}.md", text, self._diagnostics(body), tuple(body.attachments.values())
        )

    @staticmethod
    def _footnotes(document: SemanticDocument, labels: Mapping[str, int]) -> list[str]:
        by_id = {note.id: note for note in document.footnotes}
        definitions: list[str] = []
        for note_id, label in sorted(labels.items(), key=lambda item: item[1]):
            paragraphs = [
                _markdown_inline(p.runs, labels, line_start=True) for p in by_id[note_id].blocks
            ]
            paragraphs = [text for text in paragraphs if text]
            definitions.append(f"[^{label}]: " + "\n\n    ".join(paragraphs))
        return definitions

    @staticmethod
    def _metadata(
        document: SemanticDocument,
        source: SourceFile,
        options: MarkdownOptions,
        short: str,
        title: str,
    ) -> dict[str, Any]:
        author = _meta_text(document.metadata.author or "")
        language = document.metadata.language
        origin: dict[str, Any] = {
            "arquivo": _meta_text(source.name),
            "formato": source.format.value,
            "sha256": source.sha256,
            "bytes": source.size,
        }
        if options.pages is not None:
            origin["paginas"] = options.pages
        return {
            "prometeu": FORMAT_VERSION,
            "tipo": "documento",
            "id": f"doc-{short}",
            "titulo": title,
            "autores": [author] if author else [],
            "idioma": language if _LANGUAGE.fullmatch(language) else "und",
            "tags": [],
            "origem": origin,
            "conversor": {"nome": "prometeu", "versao": _meta_text(options.converter_version)},
            "ingerido_em": _timestamp(options),
        }

    @staticmethod
    def _diagnostics(body: _Body) -> tuple[Diagnostic, ...]:
        found: list[Diagnostic] = []
        if body.html_tables:
            found.append(
                Diagnostic(
                    "TABLE_AS_HTML",
                    "Tabela com mescla ou sem cabeçalho simples exportada como HTML.",
                    Severity.WARNING,
                    count=body.html_tables,
                )
            )
        if body.dropped_images:
            found.append(
                Diagnostic(
                    "IMAGE_UNSUPPORTED",
                    "Imagem com nome de anexo inseguro não foi incluída na nota.",
                    Severity.WARNING,
                    count=body.dropped_images,
                )
            )
        return tuple(found)
