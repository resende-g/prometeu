"""Pipeline de ingestão: snapshot → formato → worker → Markdown → validação → vault.

Cada arquivo percorre as etapas na mesma ordem e nada chega ao vault antes de a nota
passar na validação. O prazo é verificado entre as etapas (`remaining`), também no
Windows, onde não há SIGALRM. Exceções nunca escapam: viram `FileOutcome(FAILED)`.
Mensagens e diagnósticos nunca carregam texto do documento nem caminho absoluto.
"""

import json
import os
import stat
import struct
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NoReturn

from prometeu import __version__
from prometeu.application.assuntos import ASSUNTOS_EMBUTIDOS, Area, carregar_areas, classificar
from prometeu.application.safety import deadline, open_regular, remaining, snapshot
from prometeu.conversion.safe_zip import SafeZip, ZipLimits
from prometeu.document import serialization
from prometeu.document.codes import NEW_ERROR_CODES
from prometeu.document.contracts import (
    MAX_IPC_BYTES,
    ConversionLimits,
    Diagnostic,
    ExtractionError,
    InputError,
    PrometeuError,
    Severity,
    Supervisor,
    UnsupportedDocumentError,
    ValidationError,
    ValidationStatus,
    WorkerRequest,
)
from prometeu.document.ingest import (
    DocumentFormat,
    FileOutcome,
    IngestRequest,
    IngestResult,
    IngestStatus,
    MarkdownExporter,
    MarkdownOptions,
    MarkdownValidator,
    NotaMarkdown,
    SourceFile,
)
from prometeu.document.model import SemanticDocument
from prometeu.markdown.exporter import MarkdownNoteExporter
from prometeu.markdown.validator import SubsetMarkdownValidator
from prometeu.supervision import select_supervisor
from prometeu.vault.layout import INDEX_FOLDER, ROOT_FOLDER, VaultLayout
from prometeu.vault.publish import PublishStatus, publish_document

_PDF_SIGNATURE = b"%PDF-"
_ZIP_SIGNATURE = b"PK\x03\x04"
_EPUB_MIMETYPE = b"application/epub+zip"
_EXTENSIONS = {
    DocumentFormat.PDF: ".pdf",
    DocumentFormat.EPUB: ".epub",
    DocumentFormat.DOCX: ".docx",
}
_EOCD = b"PK\x05\x06"
_EOCD_TAIL = 22 + 65535  # registro de fim do diretório central + comentário máximo
_MAX_CENTRAL_DIRECTORY = 4 * 1024 * 1024  # quem passar disso não chega a ser aberto
_HIDDEN = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0)

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class _Item:
    """Um item a ingerir; `failure` já vem preenchido quando a expansão o recusou."""

    path: Path
    failure: PrometeuError | None = None


def _error(code: str, message: str) -> InputError:
    return InputError(code, message)


# --- expansão das entradas ----------------------------------------------------------------


def _signature(path: Path) -> bytes | None:
    """Primeiros bytes de um arquivo regular que não é link; `None` se não der para ler."""
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        return os.read(fd, 8)
    except OSError:
        return None
    finally:
        os.close(fd)


def arquivo_visivel(entry: Path) -> bool:
    """Arquivo comum, que não é link nem está oculto."""
    if entry.name.startswith("."):
        return False
    try:
        info = entry.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return False
    return not getattr(info, "st_file_attributes", 0) & _HIDDEN


def parece_documento(entry: Path) -> bool:
    """Arquivo comum, visível, que não é link e começa como PDF ou ZIP (EPUB, DOCX)."""
    if not arquivo_visivel(entry):
        return False
    head = _signature(entry)
    return head is not None and head.startswith((_PDF_SIGNATURE, _ZIP_SIGNATURE))


def _expand(inputs: tuple[Path, ...]) -> tuple[list[_Item], bool]:
    """Itens a processar e se o pedido é de arquivo único (exit específico da categoria)."""
    items: list[_Item] = []
    for path in inputs:
        try:
            is_folder = path.is_dir()
        except OSError:
            is_folder = False
        if not is_folder:
            items.append(_Item(path))
            continue
        try:
            entries = sorted(path.iterdir(), key=lambda p: p.name)
        except OSError:
            items.append(
                _Item(path, _error("FILESYSTEM_ERROR", "Não foi possível listar a pasta."))
            )
            continue
        found = [_Item(entry) for entry in entries if parece_documento(entry)]
        if not found:
            items.append(
                _Item(
                    path,
                    _error(
                        "INPUT_FORMAT_UNKNOWN",
                        "A pasta não contém nenhum arquivo PDF, EPUB ou DOCX.",
                    ),
                )
            )
        items.extend(found)
    single = len(inputs) == 1 and len(items) == 1
    return items, single


# --- formato pelo conteúdo ----------------------------------------------------------------


def _refuse_oversized_directory(path: Path) -> None:
    """Confere o fim do ZIP antes de o `zipfile` ler o diretório central inteiro.

    O `zipfile` lê o diretório central todo antes de qualquer limite de entradas; este
    teste barato evita que um ZIP hostil encareça o processo principal.
    """
    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            stream.seek(max(size - _EOCD_TAIL, 0))
            tail = stream.read()
    except OSError:
        raise InputError("INPUT_UNAVAILABLE", "Não foi possível ler a entrada.") from None
    at = tail.rfind(_EOCD)
    if at < 0 or len(tail) - at < 22:
        return  # sem registro de fim: o SafeZip recusa em seguida
    _, _, _, _, entries, central_size, _, _ = struct.unpack("<4s4H2LH", tail[at : at + 22])
    if entries > ZipLimits().max_entries or central_size > _MAX_CENTRAL_DIRECTORY:
        raise ExtractionError("ZIP_LIMIT", "ZIP com entradas demais.")


def _detect(path: Path) -> DocumentFormat:
    """Formato pelo conteúdo do snapshot; a extensão nunca decide."""
    with path.open("rb") as stream:
        head = stream.read(8)
    if head.startswith(_PDF_SIGNATURE):
        return DocumentFormat.PDF
    if head.startswith(_ZIP_SIGNATURE):
        _refuse_oversized_directory(path)
        with SafeZip(path, ZipLimits()) as archive:
            names = archive.names()
            if "mimetype" in names:
                if archive.read("mimetype", max_bytes=64) == _EPUB_MIMETYPE:
                    return DocumentFormat.EPUB
            elif "word/document.xml" in names:
                return DocumentFormat.DOCX
    raise _error("INPUT_FORMAT_UNKNOWN", "Formato não reconhecido; use PDF, EPUB ou DOCX.")


# --- worker -------------------------------------------------------------------------------


def _raise_worker_error(response: dict[str, Any]) -> NoReturn:
    error = response.get("error")
    if not isinstance(error, dict):
        raise ExtractionError("WORKER_PROTOCOL", "Resposta inválida do leitor isolado.")
    code = error.get("code")
    message = error.get("message")
    if not isinstance(code, str) or not isinstance(message, str):
        raise ExtractionError("WORKER_PROTOCOL", "Resposta inválida do leitor isolado.")
    category = error.get("category")
    if category == "input":
        raise InputError(code, message)
    if category == "unsupported":
        raise UnsupportedDocumentError(code, message)
    raise ExtractionError(code, message)


def _pages(result: dict[str, Any], kind: DocumentFormat, limits: ConversionLimits) -> int | None:
    """Páginas físicas do worker: obrigatório (int ≥ 1, ≤ max_pages) no PDF, ausente no resto."""
    present = "pages" in result
    if kind is not DocumentFormat.PDF:
        if present:
            raise ExtractionError("WORKER_PROTOCOL", "Resposta inválida do leitor isolado.")
        return None
    pages = result.get("pages")
    if type(pages) is not int or not 1 <= pages <= limits.max_pages:
        raise ExtractionError("WORKER_PROTOCOL", "Resposta inválida do leitor isolado.")
    return pages


def _document(
    response: dict[str, Any], kind: DocumentFormat, limits: ConversionLimits
) -> tuple[SemanticDocument, tuple[Diagnostic, ...], int | None]:
    if response.get("ok") is not True:
        _raise_worker_error(response)
    result = response.get("result")
    if not isinstance(result, dict) or "document" not in result:
        raise ExtractionError("WORKER_PROTOCOL", "Resposta inválida do leitor isolado.")
    try:
        encoded = json.dumps(
            result["document"], ensure_ascii=True, separators=(",", ":"), allow_nan=False
        ).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        raise ExtractionError("DOCUMENT_JSON_INVALID", "Documento serializado inválido.") from None
    document = serialization.loads(encoded, MAX_IPC_BYTES)
    pages = _pages(result, kind, limits)
    return document, serialization.diagnostics_from_data(result.get("diagnostics", [])), pages


@dataclass(slots=True)
class _RunState:
    layout: VaultLayout
    supervisor: Supervisor | None
    failure: PrometeuError | None
    prepared: bool = False
    areas: tuple[Area, ...] | None = None

    def subject_areas(self) -> tuple[tuple[Area, ...], Diagnostic | None]:
        """Áreas de assunto do vault, lidas uma vez por execução (aviso só na primeira)."""
        if self.areas is not None:
            return self.areas, None
        try:
            index = self.layout.directory(INDEX_FOLDER)
        except PrometeuError:
            self.areas = ASSUNTOS_EMBUTIDOS
            return self.areas, None
        self.areas, warning = carregar_areas(index)
        return self.areas, warning

    def ensure_vault(self) -> None:
        """Cria a estrutura `prometeu/` só quando há uma nota validada para publicar."""
        if not self.prepared:
            self.layout.ensure()
            self.prepared = True


# --- pipeline -----------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


class IngestPipeline:
    def __init__(
        self,
        supervisor: Supervisor | None = None,
        exporter: MarkdownExporter | None = None,
        validator: MarkdownValidator | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._supervisor = supervisor
        self.exporter: MarkdownExporter = (
            exporter if exporter is not None else MarkdownNoteExporter()
        )
        self.validator: MarkdownValidator = (
            validator if validator is not None else SubsetMarkdownValidator()
        )
        self.clock: Clock = clock if clock is not None else _now

    def run(self, request: IngestRequest) -> IngestResult:
        items, single = _expand(request.inputs)
        if not items:
            items = [_Item(Path("."), _error("INPUT_FORMAT_UNKNOWN", "Nenhuma entrada informada."))]
            single = True
        layout = VaultLayout(request.vault)
        run_failure = self._run_failure(layout)
        supervisor: Supervisor | None = None
        if run_failure is None and any(item.failure is None for item in items):
            try:
                supervisor = (
                    self._supervisor if self._supervisor is not None else select_supervisor()
                )
            except PrometeuError as error:
                run_failure = error
            except Exception:
                run_failure = ExtractionError(
                    "SUPERVISION_UNAVAILABLE", "Nenhum mecanismo de supervisão disponível."
                )
        state = _RunState(layout, supervisor, run_failure)
        outcomes = tuple(
            self._ingest_one(item, request.limits, state, request.force, request.subjects)
            for item in items
        )
        mechanisms: tuple[str, ...] = ()
        if supervisor is not None:
            try:
                mechanisms = supervisor.mecanismos()
            except Exception:
                mechanisms = ()
        return IngestResult(outcomes, single_file=single, mechanisms=mechanisms)

    @staticmethod
    def _run_failure(layout: VaultLayout) -> PrometeuError | None:
        try:
            layout.directory(ROOT_FOLDER)
        except PrometeuError as error:
            return error
        except OSError:
            return _error("FILESYSTEM_ERROR", "Falha de acesso ao vault.")
        return None

    def _ingest_one(
        self,
        item: _Item,
        limits: ConversionLimits,
        state: _RunState,
        force: bool = False,
        subjects: bool = True,
    ) -> FileOutcome:
        name = item.path.name or str(item.path)
        diagnostics: list[Diagnostic] = []
        try:
            if item.failure is not None:
                raise item.failure
            if state.failure is not None:
                raise state.failure
            return self._pipeline(item.path, limits, state, diagnostics, force, subjects)
        except PrometeuError as error:
            diagnostics.append(Diagnostic(error.code, str(error), Severity.ERROR))
            return _failed(name, error.code, error.exit_code, diagnostics)
        except OSError:
            diagnostics.append(
                Diagnostic(
                    "FILESYSTEM_ERROR",
                    "Falha de acesso ao filesystem; arquivo não ingerido.",
                    Severity.ERROR,
                )
            )
            return _failed(name, "FILESYSTEM_ERROR", 2, diagnostics)
        except Exception:
            diagnostics.append(
                Diagnostic(
                    "INGEST_FAILED",
                    "Falha interna de ingestão; nada foi publicado.",
                    Severity.ERROR,
                )
            )
            return _failed(name, "INGEST_FAILED", 1, diagnostics)

    def _pipeline(
        self,
        path: Path,
        limits: ConversionLimits,
        state: _RunState,
        diagnostics: list[Diagnostic],
        force: bool = False,
        subjects: bool = True,
    ) -> FileOutcome:
        started = time.monotonic()
        subject: str | None = None
        supervisor = state.supervisor
        assert supervisor is not None

        def budget() -> ConversionLimits:
            """Limites da etapa seguinte com o tempo que resta do prazo do arquivo."""
            return replace(limits, timeout_seconds=remaining(started, limits))

        with open_regular(path, limits, too_large_code="INPUT_TOO_LARGE") as input_fd:
            # Pasta de preparo fora do vault: snapshot e anexos; sempre descartada.
            with TemporaryDirectory(prefix="prometeu-ingest-", ignore_cleanup_errors=True) as ws:
                working = Path(ws)
                source_path = working / "entrada.bin"
                attachments = working / "anexos"
                attachments.mkdir()
                with deadline(remaining(started, limits)):
                    digest = snapshot(input_fd, source_path, limits)
                    remaining(started, limits)
                    size = source_path.stat().st_size
                    kind = _detect(source_path)
                    remaining(started, limits)
                    if path.suffix.lower() != _EXTENSIONS[kind]:
                        diagnostics.append(
                            Diagnostic(
                                "INPUT_EXTENSION_MISMATCH",
                                "A extensão não corresponde ao conteúdo; vale o conteúdo "
                                f"({kind.value}).",
                            )
                        )
                    response = self._read(supervisor, source_path, kind, attachments, budget())
                    remaining(started, limits)
                    document, read_diagnostics, pages = _document(response, kind, limits)
                    diagnostics.extend(read_diagnostics)
                    remaining(started, limits)
                    source = _source_file(path.name, kind, digest, size)
                    note = self.exporter.export(
                        document, source, MarkdownOptions(self.clock(), __version__, pages)
                    )
                    diagnostics.extend(note.diagnostics)
                    remaining(started, limits)
                    self._validate(note, document, diagnostics)
                    remaining(started, limits)
                    if subjects:
                        areas, warning = state.subject_areas()
                        if warning is not None:
                            diagnostics.append(warning)
                        subject = classificar(note.text, areas).assunto
                        remaining(started, limits)
                    # O prazo encerra aqui: depois só resta a publicação atômica.
                state.ensure_vault()
                outcome = publish_document(
                    state.layout, note, attachments, force=force, subject=subject
                )
        if outcome.backups:
            diagnostics.append(Diagnostic("VAULT_BACKUP_SAVED", outcome.message))
        status = (
            IngestStatus.UNCHANGED
            if outcome.status is PublishStatus.UNCHANGED
            else IngestStatus.INGESTED
        )
        return FileOutcome(path.name, status, outcome.relative_path, diagnostics=tuple(diagnostics))

    @staticmethod
    def _read(
        supervisor: Supervisor,
        snapshot_path: Path,
        kind: DocumentFormat,
        attachments: Path,
        limits: ConversionLimits,
    ) -> dict[str, Any]:
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(snapshot_path, flags)
        try:
            body = {
                "format": kind.value,
                "limits": asdict(limits),
                "attachments_dir": str(attachments),
            }
            worker = WorkerRequest(
                module="prometeu.worker",
                body=body,
                error_prefix="WORKER",
                fd=fd,
                path=snapshot_path,
            )
            return supervisor.run(worker, limits).body
        finally:
            os.close(fd)

    def _validate(
        self, note: NotaMarkdown, document: SemanticDocument, diagnostics: list[Diagnostic]
    ) -> None:
        result = self.validator.validate(note, document)
        diagnostics.extend(result.diagnostics)
        if result.status is ValidationStatus.PASSED:
            return
        errors = [d for d in result.diagnostics if d.severity is Severity.ERROR]
        code = errors[0].code if errors else "MARKDOWN_TEXT_MISMATCH"
        kind = NEW_ERROR_CODES.get(code, ValidationError)
        raise kind(code, "Nota Markdown reprovada na validação; nada foi publicado.")


def _failed(name: str, code: str, exit_code: int, diagnostics: list[Diagnostic]) -> FileOutcome:
    return FileOutcome(
        name,
        IngestStatus.FAILED,
        None,
        code=code,
        exit_code=exit_code,
        diagnostics=tuple(diagnostics),
    )


def _source_file(name: str, kind: DocumentFormat, digest: str, size: int) -> SourceFile:
    try:
        return SourceFile(name, kind, digest, size)
    except ValueError:
        raise _error("INPUT_UNAVAILABLE", "Nome de arquivo de entrada não suportado.") from None


__all__ = ["IngestPipeline", "parece_documento"]
