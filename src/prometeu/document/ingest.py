"""Contratos da ingestão: formatos, entradas, resultado por arquivo e Protocols."""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from prometeu.document.contracts import (
    EXIT_PARTIAL_BATCH,
    ConversionLimits,
    Diagnostic,
    ValidationResult,
)
from prometeu.document.model import SemanticDocument

_SHA256 = re.compile(r"[0-9a-f]{64}")
_ATTACHMENT = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.(?:png|jpe?g|gif|webp)", re.IGNORECASE | re.ASCII
)
_WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{n}" for n in range(1, 10)}
    | {f"LPT{n}" for n in range(1, 10)}
)


def _bare_name(name: str) -> bool:
    return bool(name) and name not in (".", "..") and not any(c in name for c in "/\\\x00")


def is_safe_attachment_name(name: str) -> bool:
    """Nome simples ``[A-Za-z0-9._-]`` de imagem (``.png .jpg .jpeg .gif .webp``).

    Recusa ``..``, nomes reservados do Windows (``CON``, ``NUL``, ``COM1``... com ou sem
    extensão) e, pela extensão obrigatória, nomes terminados em ``.`` ou espaço.
    """
    return (
        _ATTACHMENT.fullmatch(name) is not None
        and ".." not in name
        and name.split(".", 1)[0].upper() not in _WINDOWS_RESERVED
    )


class DocumentFormat(StrEnum):
    PDF = "pdf"
    EPUB = "epub"
    DOCX = "docx"


@dataclass(frozen=True, slots=True)
class SourceFile:
    """Origem de um documento: só o nome base, nunca caminho pessoal."""

    name: str
    format: DocumentFormat
    sha256: str
    size: int

    def __post_init__(self) -> None:
        if not _bare_name(self.name):
            raise ValueError("Origem exige nome de arquivo simples, sem diretórios.")
        if not _SHA256.fullmatch(self.sha256):
            raise ValueError("SHA-256 deve ter 64 hexadecimais minúsculos.")
        if self.size < 0:
            raise ValueError("Tamanho não pode ser negativo.")


class IngestStatus(StrEnum):
    INGESTED = "ingested"
    UNCHANGED = "unchanged"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class FileOutcome:
    name: str
    status: IngestStatus
    note: Path | None  # caminho relativo ao vault, nunca absoluto
    code: str | None = None
    exit_code: int = 0
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.note is not None and (self.note.anchor or self.note.is_absolute()):
            raise ValueError("A nota deve ser informada relativa ao vault.")
        if self.note is not None and ".." in self.note.parts:
            raise ValueError("A nota não pode conter '..'.")
        if (self.status is IngestStatus.FAILED) != (self.exit_code != 0):
            raise ValueError("exit_code deve ser diferente de zero se e somente se FAILED.")


@dataclass(frozen=True, slots=True)
class IngestRequest:
    inputs: tuple[Path, ...]
    vault: Path
    limits: ConversionLimits = ConversionLimits()
    force: bool = False  # substitui a parte gerada editada à mão, com backup antes
    subjects: bool = True  # nota nova vai para prometeu/documentos/<assunto>/ (gate J)


@dataclass(frozen=True, slots=True)
class IngestResult:
    files: tuple[FileOutcome, ...]
    single_file: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()
    mechanisms: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.files:
            raise ValueError("Resultado de ingestão exige ao menos um arquivo.")

    @property
    def exit_code(self) -> int:
        failed = [f for f in self.files if f.status is IngestStatus.FAILED]
        if not failed:
            return 0
        return failed[0].exit_code if self.single_file else EXIT_PARTIAL_BATCH


@dataclass(frozen=True, slots=True)
class ReadResult:
    document: SemanticDocument
    diagnostics: tuple[Diagnostic, ...] = ()
    pages: int | None = None  # só PDF: páginas físicas lidas


@dataclass(frozen=True, slots=True)
class MarkdownOptions:
    ingested_at: datetime
    converter_version: str
    pages: int | None = None  # só PDF; EPUB e DOCX não têm paginação fixa

    def __post_init__(self) -> None:
        if self.pages is not None and self.pages < 1:
            raise ValueError("Número de páginas deve ser positivo.")


@dataclass(frozen=True, slots=True)
class AttachmentRef:
    name: str
    sha256: str

    def __post_init__(self) -> None:
        if not is_safe_attachment_name(self.name) or not _SHA256.fullmatch(self.sha256):
            raise ValueError("Anexo exige nome simples de imagem e SHA-256 hexadecimal minúsculo.")


@dataclass(frozen=True, slots=True)
class NotaMarkdown:
    filename: str
    text: str
    diagnostics: tuple[Diagnostic, ...] = ()
    attachments: tuple[AttachmentRef, ...] = ()

    def __post_init__(self) -> None:
        if not _bare_name(self.filename) or not self.filename.endswith(".md"):
            raise ValueError("A nota exige um nome de arquivo simples terminado em .md.")
        if len({a.name.casefold() for a in self.attachments}) != len(self.attachments):
            raise ValueError("Anexos repetidos na nota.")


class DocumentReader(Protocol):
    """Roda no worker supervisionado."""

    def read(self, snapshot: Path, limits: ConversionLimits) -> ReadResult: ...


class MarkdownExporter(Protocol):
    def export(
        self, document: SemanticDocument, source: SourceFile, options: MarkdownOptions
    ) -> NotaMarkdown: ...


class MarkdownValidator(Protocol):
    def validate(self, note: NotaMarkdown, document: SemanticDocument) -> ValidationResult: ...
