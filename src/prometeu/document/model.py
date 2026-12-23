"""Valores imutáveis, sem objetos de bibliotecas PDF ou markup de exportação.

Coordenadas em pontos (1/72 polegada), origem superior esquerda, x à direita,
y para baixo; páginas a partir de 1. Texto de spans físicos nunca é normalizado.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class BoundingBox:
    x0: float
    top: float
    x1: float
    bottom: float

    def __post_init__(self) -> None:
        if not all(isfinite(v) for v in (self.x0, self.top, self.x1, self.bottom)):
            raise ValueError("Coordenadas devem ser finitas.")
        if self.x1 < self.x0 or self.bottom < self.top:
            raise ValueError("Bounding box invertida.")


@dataclass(frozen=True, slots=True)
class TextStyle:
    font_name: str = ""
    size: float = 12.0
    bold: bool = False
    italic: bool = False

    def __post_init__(self) -> None:
        if not isfinite(self.size) or self.size <= 0:
            raise ValueError("Tamanho de fonte deve ser positivo e finito.")


@dataclass(frozen=True, slots=True)
class LineOrigin:
    page: int
    line_id: str

    def __post_init__(self) -> None:
        if self.page < 1 or not self.line_id:
            raise ValueError("Origem exige página positiva e ID de linha.")


@dataclass(frozen=True, slots=True)
class SourceReference:
    lines: tuple[LineOrigin, ...] = ()


@dataclass(frozen=True, slots=True)
class PhysicalSpan:
    id: str
    text: str
    bbox: BoundingBox
    style: TextStyle


@dataclass(frozen=True, slots=True)
class PhysicalLine:
    id: str
    page: int
    bbox: BoundingBox
    spans: tuple[PhysicalSpan, ...]

    def __post_init__(self) -> None:
        if self.page < 1 or not self.id:
            raise ValueError("Linha exige página positiva e ID.")

    @property
    def text(self) -> str:
        return "".join(span.text for span in self.spans)

    @property
    def source(self) -> SourceReference:
        return SourceReference((LineOrigin(self.page, self.id),))


@dataclass(frozen=True, slots=True)
class PhysicalPage:
    number: int
    width: float
    height: float
    lines: tuple[PhysicalLine, ...]
    image_count: int = 0
    has_visual_content: bool = False
    has_columns: bool = False
    has_table: bool = False

    def __post_init__(self) -> None:
        if self.number < 1 or not all(isfinite(v) and v > 0 for v in (self.width, self.height)):
            raise ValueError("Página exige número e dimensões positivos e finitos.")
        if any(line.page != self.number for line in self.lines):
            raise ValueError("Proveniência da linha não corresponde à página.")
        if len({line.id for line in self.lines}) != len(self.lines):
            raise ValueError("IDs de linha repetidos.")


@dataclass(frozen=True, slots=True)
class PDFMetadata:
    title: str | None = None
    author: str | None = None
    language: str | None = None


@dataclass(frozen=True, slots=True)
class PhysicalDocument:
    id: str
    pages: tuple[PhysicalPage, ...]
    metadata: PDFMetadata = PDFMetadata()

    def __post_init__(self) -> None:
        if tuple(p.number for p in self.pages) != tuple(range(1, len(self.pages) + 1)):
            raise ValueError("Páginas devem ser consecutivas, a partir de 1.")
        ids = [line.id for p in self.pages for line in p.lines]
        if len(set(ids)) != len(ids):
            raise ValueError("IDs físicos devem ser únicos no documento.")


_SAFE_SCHEMES = frozenset({"http", "https", "mailto"})
_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
_SHA256 = re.compile(r"[0-9a-f]{64}")
_MAX_SPAN = 1000


def _has_control_or_space(value: str) -> bool:
    return any(c.isspace() or ord(c) < 32 or 0x7F <= ord(c) <= 0x9F for c in value)


@dataclass(frozen=True, slots=True)
class Metadata:
    title: str
    identifier: str
    language: str = "und"
    author: str | None = None


@dataclass(frozen=True, slots=True)
class Link:
    href: str
    title: str | None = None

    def __post_init__(self) -> None:
        scheme, separator, rest = self.href.partition(":")
        if (
            not separator
            or scheme.lower() not in _SAFE_SCHEMES
            or not rest
            or _has_control_or_space(self.href)
        ):
            raise ValueError("Link exige esquema http, https ou mailto, sem espaços.")


@dataclass(frozen=True, slots=True)
class FootnoteRef:
    note_id: str

    def __post_init__(self) -> None:
        if not self.note_id:
            raise ValueError("Referência de nota exige ID.")


LINE_BREAK = "\n"  # um ``Inline`` com exatamente este texto é uma quebra de linha


@dataclass(frozen=True, slots=True)
class Inline:
    text: str
    bold: bool = False
    italic: bool = False
    source: SourceReference = SourceReference()
    link: Link | None = None
    note: FootnoteRef | None = None

    def __post_init__(self) -> None:
        if self.note is not None and self.text:
            raise ValueError("Marca de nota não é texto do documento.")


@dataclass(frozen=True, slots=True)
class Paragraph:
    id: str
    runs: tuple[Inline, ...]
    source: SourceReference = SourceReference()

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)


@dataclass(frozen=True, slots=True)
class Heading:
    id: str
    level: int
    runs: tuple[Inline, ...]
    source: SourceReference = SourceReference()
    confidence: float = 1.0
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.level not in range(1, 7):
            raise ValueError("Heading exige nível 1–6.")
        if not isfinite(self.confidence) or not 0 <= self.confidence <= 1:
            raise ValueError("Confidence heurística deve estar entre 0 e 1.")

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)


@dataclass(frozen=True, slots=True)
class ListItem:
    id: str
    runs: tuple[Inline, ...]
    children: tuple["ListBlock", ...] = ()


@dataclass(frozen=True, slots=True)
class ListBlock:
    id: str
    ordered: bool
    items: tuple[ListItem, ...]
    start: int = 1

    def __post_init__(self) -> None:
        if not self.items:
            raise ValueError("Lista exige ao menos um item.")


@dataclass(frozen=True, slots=True)
class Cell:
    runs: tuple[Inline, ...]
    colspan: int = 1
    rowspan: int = 1
    header: bool = False

    def __post_init__(self) -> None:
        if not (1 <= self.colspan <= _MAX_SPAN and 1 <= self.rowspan <= _MAX_SPAN):
            raise ValueError(f"colspan e rowspan devem estar entre 1 e {_MAX_SPAN}.")


MAX_TABLE_WIDTH = 1000  # colunas (soma dos colspan da primeira linha)
MAX_TABLE_CELLS = 100_000
MAX_TABLE_ROWS = 10_000
MAX_TABLE_GRID = 1_000_000  # linhas x colunas: limita o trabalho da validação da grade


@dataclass(frozen=True, slots=True)
class Table:
    id: str
    header_rows: int
    rows: tuple[tuple[Cell, ...], ...]

    def __post_init__(self) -> None:
        if not 0 <= self.header_rows <= len(self.rows):
            raise ValueError("Linhas de cabeçalho excedem as linhas da tabela.")
        if not self.rows or not self.rows[0]:
            raise ValueError("Tabela exige ao menos uma célula.")
        if len(self.rows) > MAX_TABLE_ROWS:
            raise ValueError(f"Tabela excede {MAX_TABLE_ROWS} linhas.")
        if sum(len(row) for row in self.rows) > MAX_TABLE_CELLS:
            raise ValueError(f"Tabela excede {MAX_TABLE_CELLS} células.")
        width = sum(cell.colspan for cell in self.rows[0])
        if width > MAX_TABLE_WIDTH:
            raise ValueError(f"Tabela excede {MAX_TABLE_WIDTH} colunas.")
        if width * len(self.rows) > MAX_TABLE_GRID:
            raise ValueError(f"Grade da tabela excede {MAX_TABLE_GRID} posições.")
        pending = [0] * width  # linhas restantes de rowspan por coluna
        for row in self.rows:
            filled = [count > 0 for count in pending]
            pending = [max(count - 1, 0) for count in pending]
            column = 0
            for cell in row:
                while column < width and filled[column]:
                    column += 1
                end = column + cell.colspan
                if end > width or any(filled[column:end]):
                    raise ValueError("Grade da tabela irregular ou com células sobrepostas.")
                for index in range(column, end):
                    filled[index] = True
                    pending[index] = cell.rowspan - 1
                column = end
            if not all(filled):
                raise ValueError("Grade da tabela irregular: linha incompleta.")
        if any(pending):
            raise ValueError("rowspan ultrapassa as linhas da tabela.")


@dataclass(frozen=True, slots=True)
class Image:
    id: str
    attachment: str
    alt: str
    media_type: str
    sha256: str
    size: int

    def __post_init__(self) -> None:
        name = self.attachment
        if not name or name in (".", "..") or any(c in name for c in "/\\\x00") or ".." in name:
            raise ValueError("Anexo deve ser um nome de arquivo simples e seguro.")
        if self.media_type not in _IMAGE_TYPES:
            raise ValueError("Tipo de imagem não suportado.")
        if not _SHA256.fullmatch(self.sha256) or self.size <= 0:
            raise ValueError("Imagem exige SHA-256 hexadecimal minúsculo e tamanho positivo.")


Block = Heading | Paragraph | ListBlock | Table | Image


@dataclass(frozen=True, slots=True)
class Chapter:
    id: str
    heading: Heading | None
    blocks: tuple[Block, ...]

    def __post_init__(self) -> None:
        if self.heading is not None and self.heading.level != 1:
            raise ValueError("Título de capítulo deve ser H1.")
        if any(isinstance(block, Heading) and block.level == 1 for block in self.blocks):
            raise ValueError("H1 pertence a Chapter.heading, nunca aos blocks.")


@dataclass(frozen=True, slots=True)
class Footnote:
    id: str
    blocks: tuple[Paragraph, ...]


def _list_ids(block: ListBlock) -> Iterator[str]:
    yield block.id
    for item in block.items:
        yield item.id
        for child in item.children:
            yield from _list_ids(child)


def _list_runs(block: ListBlock) -> Iterator[Inline]:
    for item in block.items:
        yield from item.runs
        for child in item.children:
            yield from _list_runs(child)


def block_runs(block: Block) -> Iterator[Inline]:
    """Todos os `Inline` de um bloco, inclusive os de itens aninhados e células."""
    if isinstance(block, (Heading, Paragraph)):
        yield from block.runs
    elif isinstance(block, ListBlock):
        yield from _list_runs(block)
    elif isinstance(block, Table):
        for row in block.rows:
            for cell in row:
                yield from cell.runs


@dataclass(frozen=True, slots=True)
class SemanticDocument:
    id: str
    metadata: Metadata
    chapters: tuple[Chapter, ...]
    footnotes: tuple[Footnote, ...] = ()

    def __post_init__(self) -> None:
        ids: list[str] = []
        runs: list[Inline] = []
        for chapter in self.chapters:
            ids.append(chapter.id)
            if chapter.heading:
                ids.append(chapter.heading.id)
                runs.extend(chapter.heading.runs)
            for block in chapter.blocks:
                if isinstance(block, ListBlock):
                    ids.extend(_list_ids(block))
                else:
                    ids.append(block.id)
                if not isinstance(block, Image):
                    runs.extend(block_runs(block))
        for note in self.footnotes:
            ids.append(note.id)
            for paragraph in note.blocks:
                ids.append(paragraph.id)
                runs.extend(paragraph.runs)
        if len(set(ids)) != len(ids) or any(not value for value in ids):
            raise ValueError("IDs semânticos devem ser não vazios e únicos.")
        known = {note.id for note in self.footnotes}
        if any(run.note is not None and run.note.note_id not in known for run in runs):
            raise ValueError("Referência de nota sem nota correspondente.")
