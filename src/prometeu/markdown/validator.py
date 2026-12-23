"""Validador independente da nota Markdown (design, seção 6.5).

Relê a nota com um leitor próprio do subconjunto que o exportador emite e a compara com
o ``SemanticDocument``: frontmatter, hash da parte gerada, âncoras únicas e em sequência,
texto equivalente (mesma normalização do exportador) e nenhuma sintaxe viva vinda do
texto (``[[``, ``%%``, ``#tag``, autolink, HTML fora do subconjunto). As mensagens nunca
citam o texto do documento: só posição e contagens.

``MARKDOWN_FRONTMATTER_INVALID`` mapeia para ``ExportError`` (exit 5) e as demais falhas
para ``ValidationError`` (exit 6) no pipeline (F14).
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from prometeu.document.contracts import (
    Diagnostic,
    ExportError,
    Severity,
    ValidationResult,
    ValidationStatus,
)
from prometeu.document.ingest import NotaMarkdown, is_safe_attachment_name
from prometeu.document.model import (
    LINE_BREAK,
    Block,
    Heading,
    Image,
    Inline,
    ListBlock,
    Paragraph,
    SemanticDocument,
    Table,
    block_runs,
)
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import (
    ESCAPABLE,
    SENTINEL,
    USER_HEADING,
    expected_links,
    normalize_text,
    verify_generated_hash,
)

_FRONT = "MARKDOWN_FRONTMATTER_INVALID"
_TEXT = "MARKDOWN_TEXT_MISMATCH"
_ANCHOR = "MARKDOWN_ANCHOR_INVALID"
_MAX_REPORTED = 10

_RAW_FORBIDDEN = frozenset("`]>|~^%=$#!&_")  # o exportador sempre escapa estes no texto
_MARKS = re.compile(r"</?(?:strong|em)>|<br>")
_FOOTNOTE_REF = re.compile(r"\[\^([0-9]{1,9})\]")
_HREF = re.compile(r"(?:%[0-9A-Fa-f]{2}|[^%\s<>\\|\[\]()\"`])*")
_HEADING = re.compile(r"(#{1,6}) (.+)")
_ANCHOR_LINE = re.compile(r"\^([a-z])-([0-9]{4,9})")
_PARAGRAPH = re.compile(r"(.*) \^p-([0-9]{4,9})")
_ITEM = re.compile(r"( *)(?:([-*])|[0-9]{1,9}[.)]) (.*)")
_ITEM_REST = re.compile(r"(?:(.*) )?\^i-([0-9]{4,9})")
_DEFINITION = re.compile(r"\[\^([0-9]{1,9})\]: (.*)")
_EMBED = re.compile(r"!\[\[prometeu/anexos/([^/|\[\]\\]+)/([^/|\[\]\\]+?)(?:\|([^\[\]|\\]*))?\]\]")
_LINE_START_LIST = re.compile(r"(?:[-+]|\* |[0-9]{1,9}[.)](?= |$))")
_DEFINITION_START = re.compile(r"\[\^[0-9]+\]:")
# Tudo que o exportador converte em entidade numérica no HTML de tabela: cru, é sintaxe viva.
_HTML_RAW_FORBIDDEN = frozenset("&<>\"'[]|\\`*_~^%=$#!(){}@")
_HTML_RAW_AUTOLINK = re.compile(r":(?=//)|www\.", re.IGNORECASE)
_SHA256 = re.compile(r"[0-9a-f]{64}")
_STEM = re.compile(r"[a-z0-9-]+-[0-9a-f]{8}")
_SPACES = re.compile(r" +")
_AROUND_BREAK = re.compile(r" ?\n ?")
_HTML_TAGS = frozenset(
    {"table", "thead", "tbody", "tr", "th", "td", "a", "br", "strong", "em", "sup"}
)

# Texto com os links: (texto, ((href, título), ...)). O ``href`` é o da nota (já codificado).
Rich = tuple[str, tuple[tuple[str, str], ...]]
# Elemento lido ou esperado: ("h", nível, rich), ("p", rich), ("i", profundidade, ordenada,
# rich), ("t", linhas de cabeçalho, linhas), ("img", nome).
Element = tuple[Any, ...]


class _Bad(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _squash(text: str) -> str:
    """Espaços juntos viram um; quebras de linha ficam, sem espaço em volta nem nas pontas."""
    return _AROUND_BREAK.sub(LINE_BREAK, _SPACES.sub(" ", text)).strip(f" {LINE_BREAK}")


def _runs_text(runs: Iterable[Inline]) -> str:
    return _squash(
        "".join(
            LINE_BREAK if run.text == LINE_BREAK else normalize_text(run.text)
            for run in runs
            if run.note is None
        )
    )


def _rich(runs: Iterable[Inline], *, html: bool = False) -> Rich:
    items = tuple(runs)
    return _runs_text(items), expected_links(items, html=html)


def _has_note(runs: Iterable[Inline]) -> bool:
    return any(run.note is not None for run in runs)


# --- leitor de inline ---------------------------------------------------------------------


def _check_line_start(text: str) -> None:
    if _LINE_START_LIST.match(text):
        raise _Bad(_TEXT, "Marcador de lista sem escape no início do texto.")
    if _DEFINITION_START.match(text):
        raise _Bad(_TEXT, "Definição de nota de rodapé sem escape no início do texto.")


def _read_inline(
    source: str, links: list[tuple[str, str]], *, in_link: bool = False
) -> tuple[str, list[int]]:
    """Texto do documento (sem marcas) e rótulos de nota de rodapé de uma linha de inline;
    os links lidos são acrescentados a ``links`` como ``(href, título)``."""
    out: list[str] = []
    refs: list[int] = []
    tail = ""  # últimos caracteres literais colados (para ``www.``)
    i = 0
    size = len(source)
    while i < size:
        char = source[i]
        if char == "\\":
            if i + 1 >= size or source[i + 1] not in ESCAPABLE:
                raise _Bad(_TEXT, "Escape inválido no texto da nota.")
            out.append(source[i + 1])
            tail = ""
            i += 2
            continue
        if char == "*":
            tail = ""
            i += 1
            continue
        if char == "<":
            match = _MARKS.match(source, i)
            if match is None:
                raise _Bad(_TEXT, "HTML fora do subconjunto emitido no texto da nota.")
            if match.group() == "<br>":
                out.append(LINE_BREAK)
            tail = ""
            i = match.end()
            continue
        if char == "[":
            if in_link:
                raise _Bad(_TEXT, "Colchete sem escape dentro de link.")
            reference = _FOOTNOTE_REF.match(source, i)
            if reference is not None:
                refs.append(int(reference.group(1)))
                tail = ""
                i = reference.end()
                continue
            text, i = _read_link(source, i, links)
            out.append(text)
            tail = ""
            continue
        if char in _RAW_FORBIDDEN:
            raise _Bad(_TEXT, "Sintaxe sem escape no texto da nota.")
        if char == "@" or (char == ":" and source.startswith("//", i + 1)):
            raise _Bad(_TEXT, "Autolink sem escape no texto da nota.")
        if char == "." and tail.lower() == "www":
            raise _Bad(_TEXT, "Autolink sem escape no texto da nota.")
        out.append(char)
        tail = (tail + char)[-3:]
        i += 1
    return "".join(out), refs


def _read_link(source: str, start: int, links: list[tuple[str, str]]) -> tuple[str, int]:
    """``[texto](href "título")``; devolve o texto e a posição seguinte."""
    j = start + 1
    while j < len(source) and source[j] != "]":
        j += 2 if source[j] == "\\" else 1
    if j >= len(source) or not source.startswith("(", j + 1):
        raise _Bad(_TEXT, "Link fora do subconjunto emitido.")
    text, refs = _read_inline(source[start + 1 : j], [], in_link=True)
    if refs:
        raise _Bad(_TEXT, "Link fora do subconjunto emitido.")
    href = _HREF.match(source, j + 2)
    assert href is not None  # o padrão aceita vazio
    k = href.end()
    if source.startswith(")", k):
        links.append((href.group(), ""))
        return text, k + 1
    if not source.startswith(' "', k):
        raise _Bad(_TEXT, "Link fora do subconjunto emitido.")
    p = k + 2
    while p < len(source) and source[p] != '"':
        p += 2 if source[p] == "\\" else 1
    if p >= len(source) or not source.startswith(")", p + 1):
        raise _Bad(_TEXT, "Título de link fora do subconjunto emitido.")
    title, _ = _read_inline(source[k + 2 : p], [], in_link=True)
    links.append((href.group(), title))
    return text, p + 2


# --- tabelas ------------------------------------------------------------------------------


def _split_row(line: str) -> list[str]:
    if not (line.startswith("|") and line.endswith("|") and len(line) >= 2):
        raise _Bad(_TEXT, "Linha de tabela fora do subconjunto emitido.")
    cells: list[str] = []
    current: list[str] = []
    i = 1
    while i < len(line):
        char = line[i]
        if char == "\\":
            current.append(line[i : i + 2])
            i += 2
        elif char == "|":
            cells.append("".join(current))
            current = []
            i += 1
        else:
            current.append(char)
            i += 1
    if current:
        raise _Bad(_TEXT, "Linha de tabela fora do subconjunto emitido.")
    return cells


def _gfm_cell(raw: str) -> str:
    if not (raw.startswith(" ") and raw.endswith(" ") and len(raw) >= 2):
        raise _Bad(_TEXT, "Célula de tabela fora do subconjunto emitido.")
    return raw[1:-1]


class _HtmlTable(HTMLParser):
    """Lê só o HTML de tabela que o exportador emite; qualquer outra coisa é recusada."""

    def __init__(self) -> None:
        # Sem converter entidades: o texto cru e o decodificado têm regras diferentes.
        super().__init__(convert_charrefs=False)
        self.stack: list[str] = []
        self.rows: list[tuple[tuple[Rich, int, int], ...]] = []
        self.header_rows = 0
        self.refs: list[int] = []
        self._cells: list[tuple[Rich, int, int]] = []
        self._links: list[tuple[str, str]] = []
        self._raw: list[str] = []  # texto cru do trecho, com \x00 no lugar de cada entidade
        self._text: list[str] = []
        self._sup: list[str] = []
        self._span = (1, 1)
        self._tables = 0

    @staticmethod
    def _bad() -> _Bad:
        return _Bad(_TEXT, "HTML fora do subconjunto emitido na tabela.")

    def _span_value(self, value: str | None) -> int:
        if value is None:
            return 1
        if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
            raise self._bad()
        return int(value)

    def _flush_raw(self) -> None:
        """Sintaxe viva crua (o exportador a escreve sempre como entidade numérica)."""
        raw = "".join(self._raw)
        self._raw = []
        if _HTML_RAW_FORBIDDEN.intersection(raw) or _HTML_RAW_AUTOLINK.search(raw):
            raise _Bad(_TEXT, "Sintaxe sem escape no texto de célula da tabela HTML.")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._flush_raw()
        names = {name for name, _ in attrs}
        allowed = {"th": {"colspan", "rowspan"}, "td": {"colspan", "rowspan"}}.get(
            tag, {"href", "title"} if tag == "a" else set()
        )
        if tag not in _HTML_TAGS or not names <= allowed or len(names) != len(attrs):
            raise self._bad()
        parent = self.stack[-1] if self.stack else ""
        valid_parent = {
            "table": parent == "" and self._tables == 0,
            "thead": parent == "table",
            "tbody": parent == "table",
            "tr": parent in ("table", "thead", "tbody"),
            "th": parent == "tr",
            "td": parent == "tr",
        }.get(tag, "td" in self.stack or "th" in self.stack)
        if not valid_parent:
            raise self._bad()
        values = dict(attrs)
        if tag == "table":
            self._tables += 1
        elif tag == "tr":
            if "thead" in self.stack:
                self.header_rows += 1
            self._cells = []
        elif tag in ("th", "td"):
            self._span = (
                self._span_value(values.get("colspan")),
                self._span_value(values.get("rowspan")),
            )
            self._text = []
            self._links = []
        elif tag == "a":
            self._links.append((values.get("href") or "", values.get("title") or ""))
        elif tag == "sup":
            self._sup = []
        elif tag == "br":
            self._text.append(LINE_BREAK)
        if tag != "br":
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        self._flush_raw()
        if tag == "br":
            return
        if not self.stack or self.stack.pop() != tag:
            raise self._bad()
        if tag == "tr":
            self.rows.append(tuple(self._cells))
        elif tag in ("th", "td"):
            self._cells.append(((_squash("".join(self._text)), tuple(self._links)), *self._span))
        elif tag == "sup":
            label = "".join(self._sup)
            if not re.fullmatch(r"[0-9]{1,9}", label):
                raise self._bad()
            self.refs.append(int(label))

    def _accept(self, text: str, raw: str) -> None:
        if self.stack and self.stack[-1] == "sup":
            self._sup.append(text)
        elif LINE_BREAK in raw and ("td" in self.stack or "th" in self.stack):
            raise self._bad()  # dentro da célula o exportador só quebra linha com <br>
        elif "td" in self.stack or "th" in self.stack:
            self._text.append(text)
            self._raw.append(raw)
        elif text.strip():
            raise self._bad()

    def handle_data(self, data: str) -> None:
        self._accept(data, data)

    def handle_charref(self, name: str) -> None:
        try:
            code = int(name[1:], 16) if name[:1] in ("x", "X") else int(name)
        except ValueError:
            raise self._bad() from None
        if not 0 < code <= 0x10FFFF or 0xD800 <= code <= 0xDFFF:
            raise self._bad()
        self._accept(chr(code), "\x00")

    def handle_entityref(self, name: str) -> None:
        raise self._bad()  # o exportador só emite entidades numéricas

    def handle_comment(self, data: str) -> None:
        raise self._bad()

    def handle_decl(self, decl: str) -> None:
        raise self._bad()

    def handle_pi(self, data: str) -> None:
        raise self._bad()

    def unknown_decl(self, data: str) -> None:
        raise self._bad()


# --- leitor do corpo ----------------------------------------------------------------------


@dataclass
class _Read:
    elements: list[Element] = field(default_factory=list)
    footnotes: list[tuple[Rich, ...]] = field(default_factory=list)
    body_refs: list[int] = field(default_factory=list)
    definition_labels: list[int] = field(default_factory=list)
    embeds: list[str] = field(default_factory=list)
    errors: list[Diagnostic] = field(default_factory=list)

    def fail(self, code: str, message: str) -> None:
        self.errors.append(Diagnostic(code, message, Severity.ERROR))


class _BodyReader:
    def __init__(self, stem: str) -> None:
        self.stem = stem
        self.read = _Read()
        self._counts = {"p": 0, "t": 0, "i": 0}
        self._table_pending = False
        self._open_definition = False
        self._indents: list[int] = []

    def _anchor(self, kind: str, number: str) -> None:
        self._counts[kind] += 1
        if int(number) != self._counts[kind]:
            raise _Bad(_ANCHOR, "Âncora repetida ou fora de sequência.")

    def _inline(self, text: str, *, body: bool = True) -> Rich:
        links: list[tuple[str, str]] = []
        value, refs = _read_inline(text, links)
        if body:
            self.read.body_refs.extend(refs)
        return _squash(value), tuple(links)

    def read_blocks(self, blocks: list[str]) -> _Read:
        for index, block in enumerate(blocks, 1):
            try:
                self._block(block)
            except _Bad as error:
                self.read.fail(error.code, f"Bloco {index} da nota: {error}")
        if self._table_pending:
            self.read.fail(_ANCHOR, "Tabela sem âncora ^t no fim da nota.")
        return self.read

    def _block(self, block: str) -> None:
        first = block.split("\n", 1)[0]
        if self._table_pending:
            self._table_pending = False
            match = _ANCHOR_LINE.fullmatch(block)
            if match is None or match.group(1) != "t":
                raise _Bad(_ANCHOR, "Tabela sem âncora ^t logo depois.")
            self._anchor("t", match.group(2))
            return
        if block.startswith("    "):
            self._continuation(block)
            return
        self._open_definition = False
        if _ANCHOR_LINE.fullmatch(block):
            raise _Bad(_ANCHOR, "Âncora solta fora de uma tabela.")
        if block.startswith("<table>"):
            self._html_table(block)
        elif first.startswith("|"):
            self._gfm_table(block)
        elif block.startswith("!["):
            self._embed(block)
        elif block.startswith("#"):
            self._heading(block)
        elif _PARAGRAPH.fullmatch(block):
            self._paragraph(block)
        elif block.startswith("[^") and _DEFINITION.fullmatch(first) and "\n" not in block:
            self._definition(block)
        elif _ITEM.fullmatch(first):
            self._list(block)
        else:
            raise _Bad(_TEXT, "Bloco fora do subconjunto emitido.")

    def _heading(self, block: str) -> None:
        match = _HEADING.fullmatch(block)
        if match is None:
            raise _Bad(_TEXT, "Título fora do subconjunto emitido.")
        self.read.elements.append(("h", len(match.group(1)), self._inline(match.group(2))))

    def _paragraph(self, block: str) -> None:
        match = _PARAGRAPH.fullmatch(block)
        assert match is not None
        _check_line_start(match.group(1))
        self.read.elements.append(("p", self._inline(match.group(1))))
        self._anchor("p", match.group(2))

    def _definition(self, block: str) -> None:
        match = _DEFINITION.fullmatch(block)
        assert match is not None
        label = int(match.group(1))
        text = match.group(2)
        paragraphs: list[Rich] = []
        if text:
            _check_line_start(text)
            paragraphs.append(self._inline(text, body=False))
        self.read.definition_labels.append(label)
        self.read.footnotes.append(tuple(paragraphs))
        self._open_definition = True

    def _continuation(self, block: str) -> None:
        if not self._open_definition or "\n" in block:
            raise _Bad(_TEXT, "Continuação de nota de rodapé fora do lugar.")
        text = block[4:]
        _check_line_start(text)
        last = self.read.footnotes[-1]
        self.read.footnotes[-1] = (*last, self._inline(text, body=False))

    def _list(self, block: str) -> None:
        self._indents = []
        for line in block.split("\n"):
            match = _ITEM.fullmatch(line)
            rest = _ITEM_REST.fullmatch(match.group(3)) if match else None
            if match is None or rest is None:
                raise _Bad(_TEXT, "Item de lista fora do subconjunto emitido.")
            indent = len(match.group(1))
            while self._indents and self._indents[-1] >= indent:
                self._indents.pop()
            self._indents.append(indent)
            if len(self._indents) == 1 and indent != 0:
                raise _Bad(_TEXT, "Recuo de lista fora do subconjunto emitido.")
            if rest.group(1):
                _check_line_start(rest.group(1))
            text = self._inline(rest.group(1)) if rest.group(1) else ("", ())
            ordered = match.group(2) is None
            self.read.elements.append(("i", len(self._indents) - 1, ordered, text))
            self._anchor("i", rest.group(2))

    def _gfm_table(self, block: str) -> None:
        lines = block.split("\n")
        if len(lines) < 2:
            raise _Bad(_TEXT, "Tabela fora do subconjunto emitido.")
        rows: list[tuple[tuple[Rich, int, int], ...]] = []
        width = len(_split_row(lines[0]))
        if [c for c in _split_row(lines[1])] != [" --- "] * width:
            raise _Bad(_TEXT, "Tabela sem linha separadora do subconjunto emitido.")
        for number, line in enumerate(lines):
            if number == 1:
                continue
            cells = _split_row(line)
            if len(cells) != width:
                raise _Bad(_TEXT, "Linha de tabela com número de células diferente.")
            rows.append(tuple((self._inline(_gfm_cell(c)), 1, 1) for c in cells))
        self.read.elements.append(("t", 1, tuple(rows)))
        self._table_pending = True

    def _html_table(self, block: str) -> None:
        parser = _HtmlTable()
        parser.feed(block)
        parser.close()
        if parser.stack or not block.endswith("</table>") or not parser.rows:
            raise _Bad(_TEXT, "Tabela HTML fora do subconjunto emitido.")
        self.read.body_refs.extend(parser.refs)
        self.read.elements.append(("t", parser.header_rows, tuple(parser.rows)))
        self._table_pending = True

    def _embed(self, block: str) -> None:
        match = _EMBED.fullmatch(block)
        if match is None or "%%" in block:
            raise _Bad(_TEXT, "Imagem fora do subconjunto emitido.")
        if match.group(1) != self.stem:
            raise _Bad(_TEXT, "Imagem aponta para anexos de outra nota.")
        self.read.embeds.append(match.group(2))
        self.read.elements.append(("img", match.group(2)))


# --- esperado -----------------------------------------------------------------------------


def _expected(document: SemanticDocument, note: NotaMarkdown) -> tuple[list[Element], int, int]:
    """Elementos esperados, nº de referências de nota no corpo e imagens descartadas."""
    attached = {a.name.casefold(): a for a in note.attachments}
    out: list[Element] = []
    refs = 0
    dropped = 0

    def heading(item: Heading) -> None:
        nonlocal refs
        text = _rich(item.runs)
        if text[0] or _has_note(item.runs):
            out.append(("h", item.level, text))
            refs += sum(run.note is not None for run in item.runs)

    def items(block: ListBlock, depth: int) -> None:
        nonlocal refs
        for item in block.items:
            out.append(("i", depth, block.ordered, _rich(item.runs)))
            refs += sum(run.note is not None for run in item.runs)
            for child in item.children:
                items(child, depth + 1)

    def add(block: Block) -> None:
        nonlocal refs, dropped
        if isinstance(block, Heading):
            heading(block)
        elif isinstance(block, Paragraph):
            text = _rich(block.runs)
            if text[0] or _has_note(block.runs):
                out.append(("p", text))
                refs += sum(run.note is not None for run in block.runs)
        elif isinstance(block, ListBlock):
            items(block, 0)
        elif isinstance(block, Table):
            plain = block.header_rows == 1 and all(
                c.colspan == 1 and c.rowspan == 1 for row in block.rows for c in row
            )
            rows = tuple(
                tuple((_rich(c.runs, html=not plain), c.colspan, c.rowspan) for c in row)
                for row in block.rows
            )
            out.append(("t", block.header_rows, rows))
            refs += sum(run.note is not None for run in block_runs(block))
        elif isinstance(block, Image):
            known = attached.get(block.attachment.casefold())
            if is_safe_attachment_name(block.attachment) and known and known.sha256 == block.sha256:
                out.append(("img", known.name))
            else:
                dropped += 1
                alt = _squash(normalize_text(block.alt))
                if alt:
                    out.append(("p", (alt, ())))

    title = normalize_text(document.metadata.title).strip(" ")
    first = document.chapters[0].heading if document.chapters else None
    if title and not (first is not None and normalize_text(first.text).strip(" ") == title):
        out.append(("h", 1, (_squash(title), ())))
    for chapter in document.chapters:
        if chapter.heading is not None:
            heading(chapter.heading)
        for block in chapter.blocks:
            add(block)
    return out, refs, dropped


# --- validador ----------------------------------------------------------------------------


class SubsetMarkdownValidator:
    """Implementa o Protocol `MarkdownValidator`."""

    def validate(self, note: NotaMarkdown, document: SemanticDocument) -> ValidationResult:
        diagnostics = self._check(note, document)
        failed = any(d.severity is Severity.ERROR for d in diagnostics)
        return ValidationResult(
            "markdown", ValidationStatus.FAILED if failed else ValidationStatus.PASSED, diagnostics
        )

    def _check(self, note: NotaMarkdown, document: SemanticDocument) -> tuple[Diagnostic, ...]:
        found: list[Diagnostic] = []

        def error(code: str, message: str) -> None:
            found.append(Diagnostic(code, message, Severity.ERROR))

        try:
            meta, body = frontmatter.parse(note.text)
        except ExportError as caught:
            error(_FRONT, str(caught))
            return tuple(found)
        self._check_meta(note, meta, error)
        try:
            if not verify_generated_hash(note.text):
                error(_TEXT, "A parte gerada da nota não confere com o gerado_sha256.")
        except ExportError as caught:
            error(_FRONT, str(caught))
            return tuple(found)
        if "\r" in note.text:
            error(_TEXT, "A nota contém CR; só LF é aceito.")

        marker = "\n" + SENTINEL + "\n"
        end = body.find(marker)
        if end < 0 or body.count(SENTINEL) != 1 or body[end:] != marker + USER_HEADING + "\n":
            error(_TEXT, "Sentinela da seção do usuário ausente ou fora do lugar.")
            return tuple(found)
        generated = body[:end]
        if generated and not (generated.startswith("\n") and generated.endswith("\n")):
            error(_TEXT, "Corpo gerado fora do formato emitido.")
            return tuple(found)
        content = generated[1:-1] if generated else ""
        stem = note.filename.removesuffix(".md")
        read = _BodyReader(stem).read_blocks(content.split("\n\n") if content else [])
        found.extend(read.errors)
        if read.errors:
            return tuple(found)

        expected, refs, dropped = _expected(document, note)
        self._compare(read, expected, refs, document, note, error)
        has_warning = any(d.code == "IMAGE_UNSUPPORTED" for d in note.diagnostics)
        if bool(dropped) != has_warning:
            error(_TEXT, "Imagens descartadas e aviso IMAGE_UNSUPPORTED não conferem.")
        return tuple(found)

    @staticmethod
    def _check_meta(note: NotaMarkdown, meta: dict[str, Any], error: Any) -> None:
        origin = meta.get("origem")
        sha = origin.get("sha256") if isinstance(origin, dict) else None
        if meta.get("prometeu") != 1 or meta.get("tipo") != "documento":
            error(_FRONT, "Versão ou tipo do frontmatter inesperado.")
        if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
            error(_FRONT, "origem.sha256 ausente ou inválido.")
            return
        if meta.get("id") != f"doc-{sha[:8]}":
            error(_FRONT, "id do frontmatter não corresponde a origem.sha256.")
        stem = note.filename.removesuffix(".md")
        if not _STEM.fullmatch(stem) or not stem.endswith("-" + sha[:8]):
            error(_FRONT, "Nome do arquivo não corresponde a origem.sha256.")

    @staticmethod
    def _compare(
        read: _Read,
        expected: list[Element],
        expected_refs: int,
        document: SemanticDocument,
        note: NotaMarkdown,
        error: Any,
    ) -> None:
        reported = 0
        for index, (got, want) in enumerate(zip(read.elements, expected, strict=False), 1):
            if got != want:
                reported += 1
                if reported <= _MAX_REPORTED:
                    error(_TEXT, f"Elemento {index} ({want[0]}) diverge do documento.")
        if len(read.elements) != len(expected):
            error(_TEXT, f"Lidos {len(read.elements)} elementos; esperados {len(expected)}.")
        if reported > _MAX_REPORTED:
            error(_TEXT, f"{reported} elementos divergem do documento.")
        if sorted(read.footnotes) != sorted(_footnote_texts(document)):
            error(_TEXT, "Notas de rodapé divergem do documento.")
        count = len(document.footnotes)
        if sorted(read.definition_labels) != list(range(1, count + 1)):
            error(_TEXT, "Rótulos das notas de rodapé fora de sequência.")
        if len(read.body_refs) != expected_refs or any(
            label < 1 or label > count for label in read.body_refs
        ):
            error(_TEXT, "Referências de nota de rodapé divergem do documento.")
        first_seen = list(dict.fromkeys(read.body_refs))
        if first_seen != list(range(1, len(first_seen) + 1)):
            error(_ANCHOR, "Rótulos de nota fora da ordem da primeira referência.")
        if {n.casefold() for n in read.embeds} != {a.name.casefold() for a in note.attachments}:
            error(_TEXT, "Imagens embutidas divergem da lista de anexos da nota.")


def _footnote_texts(document: SemanticDocument) -> list[tuple[Rich, ...]]:
    result: list[tuple[Rich, ...]] = []
    for footnote in document.footnotes:
        result.append(
            tuple(_rich(p.runs) for p in footnote.blocks if _runs_text(p.runs) or _has_note(p.runs))
        )
    return result
