from pathlib import Path

import pytest

from prometeu.document.codes import NEW_ERROR_CODES, NEW_WARNING_CODES
from prometeu.document.contracts import (
    EXIT_PARTIAL_BATCH,
    ExportError,
    ExtractionError,
    GraphIndexError,
    InputError,
    PrometeuError,
    UnsupportedDocumentError,
    ValidationError,
    VaultConflictError,
)
from prometeu.document.ingest import (
    DocumentFormat,
    FileOutcome,
    IngestResult,
    IngestStatus,
    SourceFile,
)


def test_new_error_categories_have_the_designed_exit_codes():
    assert VaultConflictError("VAULT_NOTE_EDITED", "x").exit_code == 7
    assert GraphIndexError("INDEX_LOCKED", "x").exit_code == 8
    assert EXIT_PARTIAL_BATCH == 9
    assert issubclass(VaultConflictError, PrometeuError)
    assert issubclass(GraphIndexError, PrometeuError)


@pytest.mark.parametrize(
    ("code", "category"),
    [
        ("INPUT_FORMAT_UNKNOWN", InputError),
        ("INPUT_TOO_LARGE", InputError),
        ("VAULT_PATH_OUTSIDE", InputError),
        ("VAULT_NOT_FOUND", InputError),
        ("VAULT_FS_UNSUPPORTED", InputError),
        ("VAULT_PATH_TOO_LONG", InputError),
        ("MCP_INGEST_DISABLED", InputError),
        ("MCP_INGEST_NAME_INVALID", InputError),
        ("EPUB_DRM", UnsupportedDocumentError),
        ("EPUB_FIXED_LAYOUT", UnsupportedDocumentError),
        ("DOCX_UNSUPPORTED_CONTENT", UnsupportedDocumentError),
        ("EPUB_MALFORMED", ExtractionError),
        ("DOCX_MALFORMED", ExtractionError),
        ("ZIP_LIMIT", ExtractionError),
        ("XML_DTD_FORBIDDEN", ExtractionError),
        ("XML_MALFORMED", ExtractionError),
        ("XML_LIMIT", ExtractionError),
        ("SUPERVISION_UNAVAILABLE", ExtractionError),
        ("DOCUMENT_JSON_LIMIT", ExtractionError),
        ("DOCUMENT_JSON_INVALID", ExtractionError),
        ("WORKER_TIMEOUT", ExtractionError),
        ("WORKER_MEMORY_LIMIT", ExtractionError),
        ("WORKER_CPU_LIMIT", ExtractionError),
        ("WORKER_IPC_LIMIT", ExtractionError),
        ("WORKER_FAILED", ExtractionError),
        ("WORKER_PROTOCOL", ExtractionError),
        ("MARKDOWN_FRONTMATTER_INVALID", ExportError),
        ("EPUB_UNSUPPORTED_BLOCK", ExportError),
        ("MARKDOWN_UNSUPPORTED_BLOCK", ExportError),
        ("EPUB_UNSUPPORTED_INLINE", ExportError),
        ("MARKDOWN_TEXT_MISMATCH", ValidationError),
        ("MARKDOWN_ANCHOR_INVALID", ValidationError),
        ("VAULT_NOTE_EDITED", VaultConflictError),
        ("VAULT_ID_COLLISION", VaultConflictError),
        ("VAULT_ATTACHMENT_INVALID", VaultConflictError),
        ("VAULT_NOTE_LOCKED", VaultConflictError),
        ("INDEX_FTS5_MISSING", GraphIndexError),
        ("INDEX_LOCKED", GraphIndexError),
        ("INDEX_CORRUPT", GraphIndexError),
    ],
)
def test_registry_maps_each_designed_code_to_its_category(code, category):
    assert NEW_ERROR_CODES[code] is category


def test_registry_has_no_extra_codes_and_warnings_are_separate():
    assert len(NEW_ERROR_CODES) == 39
    assert not set(NEW_ERROR_CODES) & NEW_WARNING_CODES
    assert {
        "DOCX_MACROS_IGNORED",
        "IMAGE_UNSUPPORTED",
        "LINK_DROPPED",
        "VAULT_BACKUP_SAVED",
    } <= NEW_WARNING_CODES


def test_source_file_keeps_only_a_bare_name_and_a_valid_hash():
    SourceFile("livro.pdf", DocumentFormat.PDF, "a" * 64, 10)
    for name in ("a/b.pdf", "..", "", "x\x00.pdf", "C:\\x.pdf"):
        with pytest.raises(ValueError):
            SourceFile(name, DocumentFormat.PDF, "a" * 64, 10)
    with pytest.raises(ValueError):
        SourceFile("a.pdf", DocumentFormat.PDF, "XYZ", 10)
    with pytest.raises(ValueError):
        SourceFile("a.pdf", DocumentFormat.PDF, "a" * 64, -1)


def test_document_format_is_closed():
    assert {f.value for f in DocumentFormat} == {"pdf", "epub", "docx"}
    with pytest.raises(ValueError):
        DocumentFormat("pptx")


def test_outcome_note_is_relative_to_the_vault():
    with pytest.raises(ValueError):
        FileOutcome("a.pdf", IngestStatus.INGESTED, Path.cwd() / "a.md")


def test_ingest_result_exit_code_follows_the_batch_rules():
    ok = FileOutcome("a.pdf", IngestStatus.INGESTED, Path("prometeu/documentos/a.md"))
    dup = FileOutcome("b.pdf", IngestStatus.UNCHANGED, Path("prometeu/documentos/b.md"))
    bad = FileOutcome("c.pdf", IngestStatus.FAILED, None, code="EPUB_DRM", exit_code=3)
    assert IngestResult((ok, dup)).exit_code == 0
    assert IngestResult((ok, bad)).exit_code == EXIT_PARTIAL_BATCH
    assert IngestResult((bad,), single_file=True).exit_code == 3
    with pytest.raises(ValueError):
        IngestResult(())


@pytest.mark.parametrize("note", ["../fora.md", "a/../../x"])
def test_outcome_refuses_parent_segments_in_the_note(note):
    with pytest.raises(ValueError):
        FileOutcome("a.pdf", IngestStatus.INGESTED, Path(note))


@pytest.mark.parametrize(
    ("status", "exit_code"),
    [
        (IngestStatus.FAILED, 0),
        (IngestStatus.INGESTED, 3),
        (IngestStatus.UNCHANGED, 1),
    ],
)
def test_outcome_status_and_exit_code_must_agree(status, exit_code):
    with pytest.raises(ValueError):
        FileOutcome("a.pdf", status, None, exit_code=exit_code)
