"""Adapter pdfplumber isolado em processo supervisionado.

O processo principal nunca importa pdfplumber. Cada operação recebe um descritor
aberto pelo principal, portanto troca de nome/arquivo durante o parsing não muda a
entrada observada pelo worker. O protocolo em stdin/stdout é JSON UTF-8 limitado.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import signal
import stat
import sys
from dataclasses import asdict
from functools import cache, reduce
from pathlib import Path
from statistics import median_low
from typing import Any, NoReturn

from prometeu.document.contracts import (
    MAX_IPC_BYTES,
    ConversionLimits,
    Diagnostic,
    DocumentKind,
    ExtractionError,
    InputError,
    InspectionResult,
    Severity,
    Supervisor,
    UnsupportedDocumentError,
    WorkerRequest,
)
from prometeu.document.model import (
    BoundingBox,
    PDFMetadata,
    PhysicalDocument,
    PhysicalLine,
    PhysicalPage,
    PhysicalSpan,
    TextStyle,
)
from prometeu.extraction.tables import has_table
from prometeu.supervision import select_supervisor

_MAX_IPC_BYTES = MAX_IPC_BYTES
_PAGE_GROUPS = ("text_pages", "visual_only_pages", "blank_pages")
_COLUMN_GRID = 600
_MIN_COLUMN_ROWS = 8
_MAX_COLUMN_ROWS = 1000


class PdfPlumberExtractor:
    """Extrai caracteres, posições e estilos sem expor objetos do pdfplumber."""

    def __init__(self, supervisor: Supervisor | None = None) -> None:
        self._supervisor = supervisor

    def inspect(self, path: Path, limits: ConversionLimits) -> InspectionResult:
        payload = _run(path, limits, "inspect", None, self._supervisor)
        try:
            diagnostics = tuple(_diagnostic(item) for item in payload.get("diagnostics", ()))
            return InspectionResult(
                kind=DocumentKind(payload["kind"]),
                page_count=int(payload["page_count"]),
                text_pages=tuple(int(value) for value in payload["text_pages"]),
                visual_only_pages=tuple(int(value) for value in payload["visual_only_pages"]),
                blank_pages=tuple(int(value) for value in payload["blank_pages"]),
                metadata=_metadata(payload["metadata"]),
                diagnostics=diagnostics + (_limits_diagnostic(),),
            )
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            raise ExtractionError(
                "PDF_INSPECTION_PROTOCOL", "Resposta inválida do parser isolado."
            ) from None

    def extract(
        self, path: Path, inspection: InspectionResult, limits: ConversionLimits
    ) -> PhysicalDocument:
        if inspection.visual_only_pages:
            raise UnsupportedDocumentError(
                "PDF_VISUAL_ONLY_CONTENT",
                "PDF contém página com conteúdo visual sem texto extraível; OCR não é suportado.",
            )
        if inspection.kind is DocumentKind.EMPTY:
            raise UnsupportedDocumentError("PDF_EMPTY", "PDF não contém texto extraível.")
        payload = _run(path, limits, "extract", _inspection_dict(inspection), self._supervisor)
        try:
            return PhysicalDocument(
                id=str(payload["id"]),
                pages=tuple(_page(item) for item in payload["pages"]),
                metadata=_metadata(payload["metadata"]),
            )
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            raise ExtractionError(
                "PDF_EXTRACTION_PROTOCOL", "Resposta inválida do parser isolado."
            ) from None


def _run(
    path: Path,
    limits: ConversionLimits,
    operation: str,
    inspection: dict[str, Any] | None = None,
    supervisor: Supervisor | None = None,
) -> dict[str, Any]:
    try:
        fd = os.open(
            path,
            os.O_RDONLY
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0),
        )
    except (FileNotFoundError, NotADirectoryError):
        raise InputError("INPUT_NOT_FOUND", "Arquivo de entrada não encontrado.") from None
    except OSError:
        raise InputError("INPUT_UNREADABLE", "Arquivo de entrada não pôde ser aberto.") from None

    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise InputError("INPUT_NOT_FILE", "Entrada deve ser um arquivo regular.")
        if info.st_size > limits.max_input_bytes:
            raise InputError("INPUT_TOO_LARGE", "Arquivo excede o limite de bytes de entrada.")

        body: dict[str, Any] = {"operation": operation, "limits": asdict(limits)}
        if inspection is not None:
            body["inspection"] = inspection
        prefix = "PDF_INSPECTION" if operation == "inspect" else "PDF_EXTRACTION"
        request = WorkerRequest(
            module="prometeu.extraction._worker",
            body=body,
            error_prefix=prefix,
            fd=fd,
            path=path,
        )
        chosen = supervisor if supervisor is not None else _default_supervisor()
        response = chosen.run(request, limits).body
        if response.get("ok") is not True:
            _raise_worker_error(response, prefix)
        result = response.get("result")
        if not isinstance(result, dict):
            raise ExtractionError(f"{prefix}_PROTOCOL", "Resposta inválida do parser isolado.")
        return result
    finally:
        os.close(fd)


@cache
def _default_supervisor() -> Supervisor:
    return select_supervisor()


def _limits_diagnostic() -> Diagnostic:
    if sys.platform.startswith("linux"):
        message = (
            "Limites aplicados: tempo de parede supervisionado; CPU por RLIMIT_CPU; "
            "memória virtual por RLIMIT_AS e RSS por /proc, amostrada a cada 20 ms."
        )
        code = "PDF_LIMITS_LINUX"
    elif sys.platform == "darwin":
        message = (
            "Limites aplicados: tempo de parede supervisionado; CPU por RLIMIT_CPU; "
            "RSS por libproc, amostrada a cada 20 ms; RLIMIT_AS não é usado no macOS."
        )
        code = "PDF_LIMITS_MACOS"
    elif sys.platform == "win32":
        message = (
            "Limites aplicados: tempo de parede supervisionado; CPU e memória por limites "
            "do Job Object; criação de processos filhos bloqueada."
        )
        code = "PDF_LIMITS_WINDOWS"
    else:
        message = "Limite aplicado: tempo de parede supervisionado; CPU e memória indisponíveis."
        code = "PDF_LIMITS_PARTIAL"
    return Diagnostic(code, message, Severity.INFO)


def _inspection_dict(value: InspectionResult) -> dict[str, Any]:
    return {
        "kind": value.kind.value,
        "page_count": value.page_count,
        "text_pages": list(value.text_pages),
        "visual_only_pages": list(value.visual_only_pages),
        "blank_pages": list(value.blank_pages),
        "metadata": asdict(value.metadata),
    }


def _metadata(value: dict[str, Any]) -> PDFMetadata:
    return PDFMetadata(
        title=value.get("title"),
        author=value.get("author"),
        language=value.get("language"),
    )


def _diagnostic(value: dict[str, Any]) -> Diagnostic:
    return Diagnostic(str(value["code"]), str(value["message"]), Severity(value["severity"]))


def _page(value: dict[str, Any]) -> PhysicalPage:
    return PhysicalPage(
        number=int(value["number"]),
        width=float(value["width"]),
        height=float(value["height"]),
        lines=tuple(_line(item) for item in value["lines"]),
        image_count=int(value["image_count"]),
        has_visual_content=bool(value["has_visual_content"]),
        has_columns=bool(value.get("has_columns", False)),
        has_table=bool(value.get("has_table", False)),
    )


def _line(value: dict[str, Any]) -> PhysicalLine:
    return PhysicalLine(
        id=str(value["id"]),
        page=int(value["page"]),
        bbox=_bbox(value["bbox"]),
        spans=tuple(_span(item) for item in value["spans"]),
    )


def _span(value: dict[str, Any]) -> PhysicalSpan:
    style = value["style"]
    return PhysicalSpan(
        id=str(value["id"]),
        text=str(value["text"]),
        bbox=_bbox(value["bbox"]),
        style=TextStyle(
            font_name=str(style["font_name"]),
            size=float(style["size"]),
            bold=bool(style["bold"]),
            italic=bool(style["italic"]),
        ),
    )


def _bbox(value: list[float]) -> BoundingBox:
    return BoundingBox(*(float(item) for item in value))


class _WorkerFailure(Exception):
    def __init__(self, category: str, code: str, message: str) -> None:
        super().__init__(message)
        self.category = category
        self.code = code


def _fail(category: str, code: str, message: str) -> NoReturn:
    raise _WorkerFailure(category, code, message)


def _worker_main() -> None:
    try:
        raw = sys.stdin.buffer.read(_MAX_IPC_BYTES + 1)
        if len(raw) > _MAX_IPC_BYTES:
            _fail("extraction", "PDF_IPC_LIMIT", "Dados de controle excedem o limite interno.")
        request = json.loads(raw)
        if not isinstance(request, dict):
            raise ValueError
        limits = request["limits"]
        _apply_resource_limits(limits)
        operation = request["operation"]
        if operation == "inspect":
            result = _worker_inspect(_input_fd(request), limits)
        elif operation == "extract":
            result = _worker_extract(_input_fd(request), request["inspection"], limits)
        else:
            raise ValueError
        _send({"ok": True, "result": result})
    except _WorkerFailure as error:
        _send(_error_reply(error.category, error.code, str(error)))
    except MemoryError:
        _send(
            _error_reply(
                "extraction", "PDF_MEMORY_LIMIT", "Processamento do PDF excedeu a memória limite."
            )
        )
    except BaseException:
        _send(_error_reply("extraction", "PDF_MALFORMED", "PDF inválido ou malformado."))


def _error_reply(category: str, code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"category": category, "code": code, "message": message}}


def _input_fd(request: dict[str, Any]) -> int:
    """Descritor do arquivo de entrada: herdado (POSIX) ou aberto pelo snapshot (Windows)."""
    if request.get("fd") is not None:
        return int(request["fd"])
    path, expected = request.get("path"), request.get("sha256")
    if not isinstance(path, str) or not isinstance(expected, str):
        _fail("input", "INPUT_UNREADABLE", "Arquivo de entrada não informado ao worker.")
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except OSError:
        _fail("input", "INPUT_UNREADABLE", "Arquivo de entrada não pôde ser aberto.")
    digest = hashlib.sha256()
    while chunk := os.read(fd, 1024 * 1024):
        digest.update(chunk)
    if digest.hexdigest() != expected:
        os.close(fd)
        _fail("input", "INPUT_CHANGED", "Arquivo de entrada mudou durante o processamento.")
    os.lseek(fd, 0, os.SEEK_SET)
    return fd


def _apply_resource_limits(limits: dict[str, Any]) -> None:
    if sys.platform == "win32":
        return  # o Job Object impõe CPU e memória
    import resource

    cpu = max(1, math.ceil(float(limits["cpu_seconds"])))

    def cpu_exceeded(_signum: int, _frame: Any) -> NoReturn:
        _fail("extraction", "PDF_CPU_LIMIT", "Processamento do PDF excedeu o limite de CPU.")

    signal.signal(signal.SIGXCPU, cpu_exceeded)
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
    if sys.platform.startswith("linux"):
        memory = int(limits["memory_bytes"])
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))


def _open_pdf(fd: int) -> tuple[Any, Any]:
    import pdfplumber
    from pdfminer.pdfdocument import PDFEncryptionError, PDFPasswordIncorrect
    from pdfplumber.utils.exceptions import PdfminerException

    stream = os.fdopen(os.dup(fd), "rb")
    try:
        pdf = pdfplumber.open(stream)
    except PdfminerException as error:
        stream.close()
        cause = error.args[0] if error.args else None
        if isinstance(cause, (PDFPasswordIncorrect, PDFEncryptionError)):
            _fail("unsupported", "PDF_ENCRYPTED", "PDF criptografado não é suportado.")
        _fail("extraction", "PDF_MALFORMED", "PDF inválido ou malformado.")
    except Exception:
        stream.close()
        _fail("extraction", "PDF_MALFORMED", "PDF inválido ou malformado.")
    if pdf.doc.encryption is not None:
        stream.close()
        _fail("unsupported", "PDF_ENCRYPTED", "PDF criptografado não é suportado.")
    return pdf, stream


def _check_page_limit(pdf: Any, max_pages: int) -> None:
    """Percorre só a árvore de páginas, sem interpretar o conteúdo de nenhuma.

    O total declarado no arquivo (``/Count``) não serve: pode estar errado.
    """
    from pdfminer.pdfpage import PDFPage

    try:
        exceeded = any(
            index > max_pages for index, _ in enumerate(PDFPage.create_pages(pdf.doc), 1)
        )
    except Exception:
        _fail("extraction", "PDF_MALFORMED", "PDF inválido ou malformado.")
    if exceeded:
        _fail_page_limit(max_pages)


def _fail_page_limit(max_pages: int) -> NoReturn:
    _fail("input", "PDF_TOO_MANY_PAGES", f"PDF excede o limite de {max_pages} páginas.")


def _iter_pages(pdf: Any, max_pages: int) -> Any:
    from pdfminer.pdfpage import PDFPage
    from pdfplumber.page import Page

    doctop = 0.0
    try:
        source = PDFPage.create_pages(pdf.doc)
        for index, page_object in enumerate(source, 1):
            if index > max_pages:
                _fail_page_limit(max_pages)
            page = Page(pdf, page_object, page_number=index, initial_doctop=doctop)
            try:
                yield page
            finally:
                doctop += page.height
                page.close()
    except _WorkerFailure:
        raise
    except Exception:
        _fail("extraction", "PDF_MALFORMED", "PDF inválido ou malformado.")


def _classify_page(page: Any, chars: list[dict[str, Any]], groups: dict[str, list[int]]) -> bool:
    """Registra a página em um dos _PAGE_GROUPS; devolve se há conteúdo visual."""
    has_text = any(_char_text(char).strip() for char in chars)
    has_visual = _has_visual_content(page.objects)
    if has_text:
        groups["text_pages"].append(page.page_number)
    elif has_visual:
        groups["visual_only_pages"].append(page.page_number)
    else:
        groups["blank_pages"].append(page.page_number)
    return has_visual


def _worker_inspect(fd: int, limits: dict[str, Any]) -> dict[str, Any]:
    pdf, stream = _open_pdf(fd)
    groups: dict[str, list[int]] = {name: [] for name in _PAGE_GROUPS}
    characters = 0
    page_count = 0
    try:
        _check_page_limit(pdf, int(limits["max_pages"]))
        metadata, diagnostics = _read_metadata(pdf)
        for page in _iter_pages(pdf, int(limits["max_pages"])):
            page_count = page.page_number
            _page_dimensions(page)
            chars = page.chars
            characters += sum(len(_char_text(char)) for char in chars)
            if characters > int(limits["max_characters"]):
                _fail("input", "PDF_TOO_MANY_CHARACTERS", "PDF excede o limite de caracteres.")
            _classify_page(page, chars, groups)
    finally:
        pdf.flush_cache()
        stream.close()

    text_pages, visual_only_pages = groups["text_pages"], groups["visual_only_pages"]
    if text_pages and visual_only_pages:
        kind = "mixed"
    elif text_pages:
        kind = "textual"
    elif visual_only_pages:
        kind = "scanned"
    else:
        kind = "empty"
    return {
        "kind": kind,
        "page_count": page_count,
        **groups,
        "metadata": metadata,
        "diagnostics": diagnostics,
    }


def _worker_extract(fd: int, inspection: dict[str, Any], limits: dict[str, Any]) -> dict[str, Any]:
    pdf, stream = _open_pdf(fd)
    pages: list[dict[str, Any]] = []
    characters = 0
    budget = 0
    observed: dict[str, list[int]] = {name: [] for name in _PAGE_GROUPS}
    try:
        metadata, _ = _read_metadata(pdf)
        for page in _iter_pages(pdf, int(limits["max_pages"])):
            width, height = _page_dimensions(page)
            chars = page.chars
            page_chars = sum(len(_char_text(char)) for char in chars)
            characters += page_chars
            if characters > int(limits["max_characters"]):
                _fail("input", "PDF_TOO_MANY_CHARACTERS", "PDF excede o limite de caracteres.")
            has_visual = _classify_page(page, chars, observed)
            rows = _char_rows(chars)
            lines = _physical_lines(page.page_number, rows)
            budget += 256 + page_chars * 4 + len(lines) * 256
            budget += sum(len(line["spans"]) * 192 for line in lines)
            if budget > _MAX_IPC_BYTES // 2:
                _fail("extraction", "PDF_IPC_LIMIT", "Documento físico excede o limite interno.")
            has_columns = _has_columns(rows, width)
            pages.append(
                {
                    "number": page.page_number,
                    "width": width,
                    "height": height,
                    "lines": lines,
                    "image_count": len(page.objects.get("image", ())),
                    "has_visual_content": has_visual,
                    "has_columns": has_columns,
                    "has_table": has_table(rows, has_columns),
                }
            )
    finally:
        pdf.flush_cache()
        stream.close()

    if (
        len(pages) != int(inspection["page_count"])
        or any(observed[name] != inspection[name] for name in _PAGE_GROUPS)
        or metadata != inspection["metadata"]
    ):
        _fail(
            "extraction",
            "PDF_INSPECTION_MISMATCH",
            "PDF não corresponde à inspeção fornecida.",
        )
    return {
        "id": _content_id(fd, int(limits["max_input_bytes"])),
        "pages": pages,
        "metadata": metadata,
    }


def _char_rows(chars: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Caracteres agrupados por linha, de cima para baixo e da esquerda para a direita."""
    prepared = [_prepared_char(char) for char in chars if _char_text(char)]
    prepared.sort(key=lambda char: (char["bottom"], char["x0"]))
    groups: list[dict[str, Any]] = []
    for char in prepared:
        if groups and _same_line(groups[-1], char):
            group = groups[-1]
            group["chars"].append(char)
            count = len(group["chars"])
            group["baseline"] += (char["bottom"] - group["baseline"]) / count
            group["top"] = min(group["top"], char["top"])
            group["bottom"] = max(group["bottom"], char["bottom"])
        else:
            groups.append(
                {
                    "chars": [char],
                    "baseline": char["bottom"],
                    "top": char["top"],
                    "bottom": char["bottom"],
                }
            )

    groups.sort(key=lambda group: (group["top"], min(char["x0"] for char in group["chars"])))
    rows: list[list[dict[str, Any]]] = [group["chars"] for group in groups]
    for row in rows:
        row.sort(key=lambda char: (char["x0"], char["top"]))
    return rows


def _has_columns(rows: list[list[dict[str, Any]]], page_width: float) -> bool:
    """Faixa vertical vazia no meio da página, com texto dos dois lados em linhas seguidas.

    Espaços entre palavras não se alinham por tantas linhas. Exigir letras dos dois
    lados deixa de fora a maioria das tabelas, em que um dos lados é numérico.
    """
    inked = (
        [
            char
            for char in row
            if char["text"].strip() and char["x1"] > 0 and char["x0"] < page_width
        ]
        for row in rows
    )
    visible = [row for row in inked if row]
    if not _MIN_COLUMN_ROWS <= len(visible) <= _MAX_COLUMN_ROWS:
        return False
    scale = _COLUMN_GRID / page_width
    size = median_low([char["size"] for row in visible for char in row])
    gutter = max(1, math.ceil(size / 2 * scale))

    def cell(x: float) -> int:
        return min(max(int(x * scale), 0), _COLUMN_GRID)

    # Um inteiro por linha: bit ligado é célula da grade coberta por algum caractere.
    masks: list[int] = []
    for row in visible:
        mask = 0
        for char in row:
            start, end = cell(char["x0"]), cell(char["x1"]) + 1
            mask |= ((1 << (end - start)) - 1) << start
        masks.append(mask)
    left = min(cell(row[0]["x0"]) for row in visible)
    right = max(mask.bit_length() for mask in masks)
    quarter = (right - left) // 4
    best: tuple[int, int, int, int] = (0, 0, 0, 0)
    for start in range(left + quarter, right - quarter - gutter):
        strip = ((1 << gutter) - 1) << start
        before = after = first = 0
        for index, mask in enumerate(masks):
            if mask & strip:
                before = after = 0
                first = index + 1
                continue
            before += bool(mask & ((1 << start) - 1))
            after += bool(mask >> start)
            if min(before, after) > best[0]:
                best = (min(before, after), start, first, index + 1)
    count, start, first, last = best
    if count < _MIN_COLUMN_ROWS:
        return False
    sides = [0, 0]
    for row in visible[first:last]:
        letters = [cell(char["x0"]) > start for char in row if char["text"].isalpha()]
        on_right = sum(letters)
        sides[0] += len(letters) - on_right >= 3
        sides[1] += on_right >= 3
    return min(sides) >= _MIN_COLUMN_ROWS


def _physical_lines(page_number: int, rows: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for line_index, group in enumerate(rows, 1):
        line_id = f"p{page_number}-l{line_index}"
        spans: list[dict[str, Any]] = []
        for char in group:
            style = _style(char)
            if spans and spans[-1]["style"] == style:
                spans[-1]["text"] += char["text"]
                spans[-1]["bbox"] = _union(spans[-1]["bbox"], _char_bbox(char))
            else:
                spans.append(
                    {
                        "id": "",
                        "text": char["text"],
                        "bbox": _char_bbox(char),
                        "style": style,
                    }
                )
        for span_index, span in enumerate(spans, 1):
            span["id"] = f"{line_id}-s{span_index}"
        lines.append(
            {
                "id": line_id,
                "page": page_number,
                "bbox": _union_many([span["bbox"] for span in spans]),
                "spans": spans,
            }
        )
    return lines


def _prepared_char(char: dict[str, Any]) -> dict[str, Any]:
    text = _char_text(char)
    x0 = _finite(char.get("x0"))
    top = _finite(char.get("top"))
    x1 = _finite(char.get("x1"))
    bottom = _finite(char.get("bottom"))
    size = _finite(char.get("size"))
    if x1 < x0 or bottom < top or size <= 0:
        _fail("extraction", "PDF_INVALID_GEOMETRY", "PDF contém geometria textual inválida.")
    return {
        "text": text,
        "x0": x0,
        "top": top,
        "x1": x1,
        "bottom": bottom,
        "fontname": str(char.get("fontname", "")),
        "size": size,
    }


def _char_text(char: dict[str, Any]) -> str:
    value = char.get("text", "")
    if not isinstance(value, str):
        _fail("extraction", "PDF_INVALID_TEXT", "PDF contém texto inválido.")
    return value


def _same_line(group: dict[str, Any], char: dict[str, Any]) -> bool:
    # Valores já passaram por _finite(); mesma linha = sobreposição vertical ou baseline próxima.
    overlap: float = min(group["bottom"], char["bottom"]) - max(group["top"], char["top"])
    smaller_height: float = min(group["bottom"] - group["top"], char["bottom"] - char["top"])
    baseline_gap: float = abs(group["baseline"] - char["bottom"])
    return overlap >= smaller_height * 0.5 or baseline_gap <= 2


def _style(char: dict[str, Any]) -> dict[str, Any]:
    name = char["fontname"]
    normalized = name.casefold()
    return {
        "font_name": name,
        "size": char["size"],
        "bold": any(marker in normalized for marker in ("bold", "black", "heavy", "semibold")),
        "italic": "italic" in normalized or "oblique" in normalized,
    }


def _char_bbox(char: dict[str, Any]) -> list[float]:
    return [char["x0"], char["top"], char["x1"], char["bottom"]]


def _union(left: list[float], right: list[float]) -> list[float]:
    return [
        min(left[0], right[0]),
        min(left[1], right[1]),
        max(left[2], right[2]),
        max(left[3], right[3]),
    ]


def _union_many(values: list[list[float]]) -> list[float]:
    return reduce(_union, values)


def _has_visual_content(objects: dict[str, list[dict[str, Any]]]) -> bool:
    return any(objects.get(kind) for kind in ("image", "line", "rect", "curve"))


def _page_dimensions(page: Any) -> tuple[float, float]:
    width, height = _finite(page.width), _finite(page.height)
    if width <= 0 or height <= 0:
        _fail("extraction", "PDF_INVALID_GEOMETRY", "PDF contém geometria de página inválida.")
    return width, height


def _read_metadata(pdf: Any) -> tuple[dict[str, str | None], list[dict[str, str]]]:
    from pdfminer.pdftypes import resolve1
    from pdfminer.utils import decode_text

    diagnostics: list[dict[str, str]] = []

    def value(raw: Any) -> str | None:
        raw = resolve1(raw)
        if isinstance(raw, bytes):
            raw = decode_text(raw)
        if not isinstance(raw, str) or not raw:
            return None
        if len(raw) > 16384:
            diagnostics.append(
                {
                    "code": "PDF_METADATA_TRUNCATED",
                    "message": "Metadado PDF excedeu o limite interno e foi truncado.",
                    "severity": "WARNING",
                }
            )
            return raw[:16384]
        return raw

    language = value(pdf.doc.catalog.get("Lang"))
    return (
        {
            "title": value(pdf.metadata.get("Title")),
            "author": value(pdf.metadata.get("Author")),
            "language": language,
        },
        diagnostics,
    )


def _content_id(fd: int, max_bytes: int) -> str:
    digest = hashlib.sha256()
    total = 0
    os.lseek(fd, 0, os.SEEK_SET)
    while chunk := os.read(fd, 1024 * 1024):
        total += len(chunk)
        if total > max_bytes:
            _fail("input", "INPUT_TOO_LARGE", "Arquivo excede o limite de bytes de entrada.")
        digest.update(chunk)
    return f"pdf-{digest.hexdigest()}"


def _finite(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        _fail("extraction", "PDF_INVALID_GEOMETRY", "PDF contém geometria textual inválida.")
    if not math.isfinite(result):
        _fail("extraction", "PDF_INVALID_GEOMETRY", "PDF contém geometria textual inválida.")
    return result


def _send(value: dict[str, Any]) -> None:
    encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    if len(encoded) > _MAX_IPC_BYTES:
        encoded = json.dumps(
            _error_reply(
                "extraction", "PDF_IPC_LIMIT", "Resposta do parser excedeu o limite interno."
            ),
            separators=(",", ":"),
        ).encode("utf-8")
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def _raise_worker_error(response: dict[str, Any], prefix: str) -> NoReturn:
    error = response.get("error")
    if not isinstance(error, dict):
        raise ExtractionError(f"{prefix}_PROTOCOL", "Resposta inválida do parser isolado.")
    code = str(error.get("code", f"{prefix}_FAILED"))
    if code in {"PDF_CPU_LIMIT", "PDF_MEMORY_LIMIT"}:
        code = f"{prefix}_{code.removeprefix('PDF_')}"
    message = str(error.get("message", "Processamento isolado do PDF falhou."))
    category = error.get("category")
    if category == "input":
        raise InputError(code, message)
    if category == "unsupported":
        raise UnsupportedDocumentError(code, message)
    raise ExtractionError(code, message)


# Interface do worker genérico (``prometeu.worker``); os nomes privados seguem valendo.
__all__ = [
    "PdfPlumberExtractor",
    "WorkerFailure",
    "apply_resource_limits",
    "error_reply",
    "fail",
    "input_fd",
    "parse_metadata",
    "parse_page",
    "worker_extract",
    "worker_inspect",
]
WorkerFailure = _WorkerFailure
fail = _fail
error_reply = _error_reply
input_fd = _input_fd
apply_resource_limits = _apply_resource_limits
worker_inspect = _worker_inspect
worker_extract = _worker_extract
parse_page = _page
parse_metadata = _metadata
