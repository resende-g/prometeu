"""Registro dos códigos de erro e aviso novos do gate F, com a categoria de cada um."""

from collections.abc import Mapping

from prometeu.document.contracts import (
    ExportError,
    ExtractionError,
    GraphIndexError,
    InputError,
    PrometeuError,
    UnsupportedDocumentError,
    ValidationError,
    VaultConflictError,
)

NEW_ERROR_CODES: Mapping[str, type[PrometeuError]] = {
    # exit 2
    "INPUT_FORMAT_UNKNOWN": InputError,
    "INPUT_TOO_LARGE": InputError,
    "VAULT_PATH_OUTSIDE": InputError,
    "VAULT_NOT_FOUND": InputError,
    "VAULT_FS_UNSUPPORTED": InputError,
    "VAULT_PATH_TOO_LONG": InputError,
    "MCP_INGEST_DISABLED": InputError,
    "MCP_INGEST_NAME_INVALID": InputError,
    # exit 3
    "EPUB_DRM": UnsupportedDocumentError,
    "EPUB_FIXED_LAYOUT": UnsupportedDocumentError,
    "DOCX_UNSUPPORTED_CONTENT": UnsupportedDocumentError,
    # exit 4
    "EPUB_MALFORMED": ExtractionError,
    "DOCX_MALFORMED": ExtractionError,
    "ZIP_LIMIT": ExtractionError,
    "XML_DTD_FORBIDDEN": ExtractionError,
    "XML_MALFORMED": ExtractionError,
    "XML_LIMIT": ExtractionError,
    "SUPERVISION_UNAVAILABLE": ExtractionError,
    "DOCUMENT_JSON_LIMIT": ExtractionError,
    "DOCUMENT_JSON_INVALID": ExtractionError,
    "WORKER_TIMEOUT": ExtractionError,
    "WORKER_MEMORY_LIMIT": ExtractionError,
    "WORKER_CPU_LIMIT": ExtractionError,
    "WORKER_IPC_LIMIT": ExtractionError,
    "WORKER_FAILED": ExtractionError,
    "WORKER_PROTOCOL": ExtractionError,
    # exit 5
    "MARKDOWN_FRONTMATTER_INVALID": ExportError,
    "EPUB_UNSUPPORTED_BLOCK": ExportError,
    "MARKDOWN_UNSUPPORTED_BLOCK": ExportError,
    "EPUB_UNSUPPORTED_INLINE": ExportError,
    # exit 6
    "MARKDOWN_TEXT_MISMATCH": ValidationError,
    "MARKDOWN_ANCHOR_INVALID": ValidationError,
    # exit 7
    "VAULT_NOTE_EDITED": VaultConflictError,
    "VAULT_ID_COLLISION": VaultConflictError,
    "VAULT_ATTACHMENT_INVALID": VaultConflictError,
    "VAULT_NOTE_LOCKED": VaultConflictError,
    # exit 8
    "INDEX_FTS5_MISSING": GraphIndexError,
    "INDEX_LOCKED": GraphIndexError,
    "INDEX_CORRUPT": GraphIndexError,
}

# Avisos não falham a ingestão; ficam como Diagnostic de severidade WARNING.
NEW_WARNING_CODES: frozenset[str] = frozenset(
    {
        "LINK_TARGET_MISSING",
        "TABLE_AS_HTML",
        "INDEX_SCHEMA_REBUILT",
        "DOCX_MACROS_IGNORED",
        "DOCX_TRACKED_CHANGES",
        "INPUT_EXTENSION_MISMATCH",
        "LINK_DROPPED",
        "IMAGE_UNSUPPORTED",
        "VAULT_BACKUP_SAVED",
        # PDF: conteúdo que a reconstrução não preserva (structure/signals.py)
        "PDF_NOTES_NOT_LINKED",
        "PDF_COLUMNS_NOT_SEPARATED",
        "PDF_TABLES_FLATTENED",
        # PDF: idioma declarado que não combina com o texto (application/metadata.py)
        "PDF_LANGUAGE_MISMATCH",
        # parser de nota do grafo (gate G, G2): o `LeitorNota` os levanta como `ExtractionError`
        # quando a nota inteira fica de fora, e os devolve como `Diagnostic` quando só parte.
        "INDEX_LIMIT",
        "INDEX_NOTE_SKIPPED",
        # indexador (gate G, G10): arquitetura, seções 4.2, 5 e 8
        "INDEX_FILE_CHANGED",
        "INDEX_ID_DUPLICATE",
        "LINK_TARGET_AMBIGUOUS",
        # notas de entidade (gate G, G11): arquitetura, seções 5 passo 8, 8 e P8
        "INDEX_ENTITY_NOTE_EDITED",
        "INDEX_ENTITY_ORPHAN",
        # assuntos (gate J, J6): `.prometeu/assuntos.toml` recusado; valem os embutidos
        "SUBJECT_RULES_INVALID",
    }
)
