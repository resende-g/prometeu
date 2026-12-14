"""Worker genérico (``python -m prometeu.worker``): lê um formato, devolve o documento.

Roda sempre sob um supervisor. Recebe em stdin um JSON com ``format`` e ``limits`` e
devolve em stdout ``{"ok": true, "result": {"document": ..., "diagnostics": [...]}}`` ou
``{"ok": false, "error": {...}}``. Nenhuma mensagem de erro inclui texto do documento.
"""

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from prometeu.application.metadata import resolve_metadata
from prometeu.cleaning.normalize import normalize
from prometeu.conversion.docx_reader import DocxReader
from prometeu.conversion.epub_reader import EpubReader
from prometeu.document import serialization
from prometeu.document.contracts import (
    MAX_IPC_BYTES,
    ConversionLimits,
    ConversionRequest,
    Diagnostic,
    DocumentKind,
    ExportError,
    ExtractionError,
    InputError,
    PrometeuError,
    Severity,
    UnsupportedDocumentError,
    ValidationError,
)
from prometeu.document.ingest import ReadResult
from prometeu.document.model import PhysicalDocument
from prometeu.extraction.pdfplumber_adapter import (
    WorkerFailure,
    apply_resource_limits,
    error_reply,
    fail,
    input_fd,
    parse_metadata,
    parse_page,
    worker_extract,
    worker_inspect,
)
from prometeu.structure.reconstruct import reconstruct

Reader = Callable[[int, dict[str, Any]], ReadResult]


def _read_pdf(fd: int, request: dict[str, Any]) -> ReadResult:
    """Mesmo caminho do ConversionPipeline: inspeção, recusas, extração e reconstrução."""
    limits = request["limits"]
    inspection = worker_inspect(fd, limits)
    diagnostics = [
        Diagnostic(str(d["code"]), str(d["message"]), Severity(d["severity"]))
        for d in inspection.get("diagnostics", ())
    ]
    if inspection["visual_only_pages"] or inspection["kind"] in (
        DocumentKind.SCANNED.value,
        DocumentKind.MIXED.value,
    ):
        fail(
            "unsupported",
            "PDF_VISUAL_ONLY_CONTENT",
            "Conteúdo visual não extraível; OCR indisponível.",
        )
    if inspection["kind"] == DocumentKind.EMPTY.value:
        fail("unsupported", "PDF_EMPTY", "PDF não contém texto extraível.")
    os.lseek(fd, 0, os.SEEK_SET)
    payload = worker_extract(fd, inspection, limits)
    physical = PhysicalDocument(
        id=str(payload["id"]),
        pages=tuple(parse_page(item) for item in payload["pages"]),
        metadata=parse_metadata(payload["metadata"]),
    )
    if not any(line.text.strip() for page in physical.pages for line in page.lines):
        fail("unsupported", "PDF_EMPTY", "Extração não contém texto utilizável.")
    digest = physical.id.removeprefix("pdf-")
    metadata, metadata_diagnostics = resolve_metadata(
        ConversionRequest(Path("entrada.pdf")), physical.metadata, digest, physical
    )
    diagnostics.extend(metadata_diagnostics)
    reconstruction = reconstruct(physical, metadata)
    diagnostics.extend(reconstruction.diagnostics)
    normalization = normalize(reconstruction.document, physical)
    diagnostics.extend(normalization.diagnostics)
    return ReadResult(normalization.document, tuple(diagnostics), len(physical.pages))


def _read_epub(fd: int, request: dict[str, Any]) -> ReadResult:
    """Lê o EPUB do descritor herdado; ``attachments_dir`` é o diretório privado de anexos."""
    limits = ConversionLimits(**request["limits"])
    attachments = request.get("attachments_dir")
    reader = EpubReader(Path(attachments) if isinstance(attachments, str) else None)
    with os.fdopen(os.dup(fd), "rb") as stream:
        return reader.read(stream, limits)


def _read_docx(fd: int, request: dict[str, Any]) -> ReadResult:
    """Lê o DOCX do descritor herdado; ``attachments_dir`` é o diretório privado de anexos."""
    limits = ConversionLimits(**request["limits"])
    attachments = request.get("attachments_dir")
    reader = DocxReader(Path(attachments) if isinstance(attachments, str) else None)
    with os.fdopen(os.dup(fd), "rb") as stream:
        return reader.read(stream, limits)


READERS: dict[str, Reader] = {"pdf": _read_pdf, "epub": _read_epub, "docx": _read_docx}

_CATEGORIES: tuple[tuple[type[PrometeuError], str], ...] = (
    (InputError, "input"),
    (UnsupportedDocumentError, "unsupported"),
    (ExtractionError, "extraction"),
    (ExportError, "extraction"),
    (ValidationError, "extraction"),
)


def _category(error: PrometeuError) -> str:
    for kind, name in _CATEGORIES:
        if isinstance(error, kind):
            return name
    return "extraction"


def _handle(request: dict[str, Any]) -> dict[str, Any]:
    limits = request["limits"]
    apply_resource_limits(limits)
    reader = READERS.get(str(request["format"]))
    if reader is None:
        fail("input", "INPUT_FORMAT_UNKNOWN", "Formato de documento desconhecido.")
    result = reader(input_fd(request), request)
    data: dict[str, Any] = {
        "document": serialization.to_data(result.document),
        "diagnostics": serialization.diagnostics_to_data(result.diagnostics),
    }
    if result.pages is not None:
        data["pages"] = result.pages
    return {"ok": True, "result": data}


def _reply(request_bytes: bytes) -> dict[str, Any]:
    try:
        if len(request_bytes) > MAX_IPC_BYTES:
            fail("extraction", "WORKER_IPC_LIMIT", "Dados de controle excedem o limite interno.")
        request = json.loads(request_bytes)
        if not isinstance(request, dict):
            raise ValueError
        return _handle(request)
    except WorkerFailure as error:
        code = "WORKER_CPU_LIMIT" if error.code == "PDF_CPU_LIMIT" else error.code
        return error_reply(error.category, code, str(error))
    except PrometeuError as error:
        return error_reply(_category(error), error.code, str(error))
    except MemoryError:
        return error_reply(
            "extraction", "WORKER_MEMORY_LIMIT", "Processamento excedeu a memória limite."
        )
    except BaseException:
        return error_reply("extraction", "WORKER_FAILED", "Falha interna do worker.")


def _encode(reply: dict[str, Any]) -> bytes:
    encoded = json.dumps(reply, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(encoded) > MAX_IPC_BYTES:
        return _encode(
            error_reply("extraction", "DOCUMENT_JSON_LIMIT", "Documento excede o limite interno.")
        )
    return encoded


def main() -> None:
    raw = sys.stdin.buffer.read(MAX_IPC_BYTES + 1)
    sys.stdout.buffer.write(_encode(_reply(raw)))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
