import os
import sys
import tempfile
import time
from pathlib import Path

import pytest
from tests.support.docx import paragraph, write_docx, write_hostile_docx
from tests.support.epub import EpubChapter, write_epub, write_hostile_epub
from tests.support.pdf import TextLine, write_pdf

from prometeu.application.ingest import IngestPipeline
from prometeu.document.contracts import (
    ConversionLimits,
    ExtractionError,
    Supervisor,
    ValidationResult,
    ValidationStatus,
    WorkerRequest,
    WorkerResponse,
)
from prometeu.document.ingest import IngestRequest, IngestStatus
from prometeu.markdown.exporter import verify_generated_hash
from prometeu.markdown.frontmatter import parse

SAMPLE = Path(__file__).parents[1] / "fixtures" / "sample.pdf"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
LIMITS = ConversionLimits(timeout_seconds=60)


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "brain"
    vault.mkdir()
    return vault


def _pdf(tmp_path, name="entrada.pdf", text="Texto sintético único."):
    return write_pdf(
        tmp_path / name,
        [[TextLine("Capítulo 1", 72, 770, 20, bold=True), TextLine(text, 72, 730)]],
        {"Title": "Obra"},
    )


def _tree(vault: Path) -> dict[str, tuple[int, bytes]]:
    return {
        path.relative_to(vault).as_posix(): (path.stat().st_mtime_ns, path.read_bytes())
        for path in sorted(vault.rglob("*"))
        if path.is_file()
    }


def _notes(vault: Path) -> list[Path]:
    return sorted((vault / "prometeu" / "documentos").glob("*.md"))


def test_ingests_a_textual_pdf_with_provenance_and_no_personal_path(tmp_path):
    vault = _vault(tmp_path)
    result = IngestPipeline().run(IngestRequest((_pdf(tmp_path),), vault))
    assert result.exit_code == 0 and result.files[0].status is IngestStatus.INGESTED
    text = (vault / result.files[0].note).read_text("utf-8")
    meta, body = parse(text)
    assert meta["origem"]["formato"] == "pdf" and meta["origem"]["arquivo"] == "entrada.pdf"
    assert "Texto sintético único." in body
    assert str(tmp_path) not in text
    assert "Texto sintético único." not in repr(result)  # diagnósticos sem conteúdo
    assert result.mechanisms


def test_reingesting_the_same_file_changes_nothing(tmp_path):
    vault, pdf = _vault(tmp_path), _pdf(tmp_path)
    first = IngestPipeline().run(IngestRequest((pdf,), vault))
    path = vault / first.files[0].note
    stamp = path.stat().st_mtime_ns
    second = IngestPipeline().run(IngestRequest((pdf,), vault))
    assert second.files[0].status is IngestStatus.UNCHANGED
    assert path.stat().st_mtime_ns == stamp


def test_ingests_an_epub_and_detects_the_format_by_content(tmp_path):
    vault = _vault(tmp_path)
    epub = write_epub(
        tmp_path / "livro.pdf",  # extensão trocada de propósito
        [EpubChapter("c1.xhtml", "<h1>Cap</h1><p>Texto do epub.</p>")],
    )
    result = IngestPipeline().run(IngestRequest((epub,), vault))
    assert result.exit_code == 0
    assert "INPUT_EXTENSION_MISMATCH" in [d.code for d in result.files[0].diagnostics]


def test_a_folder_with_one_bad_file_is_a_partial_batch(tmp_path):
    vault, folder = _vault(tmp_path), tmp_path / "lote"
    folder.mkdir()
    _pdf(folder, "bom.pdf")
    (folder / "ruim.pdf").write_bytes(b"%PDF-1.4 lixo")
    result = IngestPipeline().run(IngestRequest((folder,), vault))
    assert result.exit_code == 9
    by_name = {f.name: f for f in result.files}
    assert by_name["bom.pdf"].status is IngestStatus.INGESTED
    assert by_name["ruim.pdf"].status is IngestStatus.FAILED and by_name["ruim.pdf"].code


def test_size_format_and_vault_errors_have_stable_codes(tmp_path):
    vault = _vault(tmp_path)
    big = IngestPipeline().run(
        IngestRequest((_pdf(tmp_path),), vault, ConversionLimits(max_input_bytes=10))
    )
    assert (big.exit_code, big.files[0].code) == (2, "INPUT_TOO_LARGE")
    junk = tmp_path / "x.pdf"
    junk.write_text("texto puro", "utf-8")
    unknown = IngestPipeline().run(IngestRequest((junk,), vault))
    assert (unknown.exit_code, unknown.files[0].code) == (2, "INPUT_FORMAT_UNKNOWN")
    missing = IngestPipeline().run(IngestRequest((_pdf(tmp_path, "y.pdf"),), tmp_path / "nao"))
    assert missing.files[0].code == "VAULT_NOT_FOUND"
    assert not (tmp_path / "nao").exists()


# --- e2e: os três formatos, a nota abre e reingerir não escreve nada ------------------------


def _docx(tmp_path):
    body = paragraph("Título do docx", style="Heading1") + paragraph("Corpo do docx.")
    return write_docx(tmp_path / "doc.docx", body)


def _epub_with_image(tmp_path):
    chapter = EpubChapter("c1.xhtml", '<h1>Cap</h1><p>Texto.</p><img src="f.png" alt="Fig"/>')
    return write_epub(tmp_path / "img.epub", [chapter], images={"f.png": PNG})


@pytest.mark.parametrize("make", [lambda t: SAMPLE, _docx, _epub_with_image])
def test_each_format_publishes_an_openable_note_and_reingest_writes_nothing(tmp_path, make):
    vault = _vault(tmp_path)
    source = make(tmp_path)
    first = IngestPipeline().run(IngestRequest((source,), vault, LIMITS))
    assert first.exit_code == 0, first.files[0].diagnostics
    note = vault / first.files[0].note
    text = note.read_text("utf-8")
    meta, _ = parse(text)
    assert meta["prometeu"] and meta["origem"]["arquivo"] == source.name
    assert verify_generated_hash(text) is True
    before = _tree(vault)
    again = IngestPipeline().run(IngestRequest((source,), vault, LIMITS))
    assert again.files[0].status is IngestStatus.UNCHANGED
    assert _tree(vault) == before


def test_epub_images_are_published_to_the_vault_by_sha(tmp_path):
    vault = _vault(tmp_path)
    result = IngestPipeline().run(IngestRequest((_epub_with_image(tmp_path),), vault, LIMITS))
    assert result.exit_code == 0
    stem = result.files[0].note.stem
    files = list((vault / "prometeu" / "anexos" / stem).iterdir())
    assert len(files) == 1 and files[0].read_bytes() == PNG


def test_the_staging_directory_is_always_removed(tmp_path, monkeypatch):
    staging = tmp_path / "tmp"
    staging.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(staging))
    vault = _vault(tmp_path)
    ok = IngestPipeline().run(IngestRequest((_epub_with_image(tmp_path),), vault, LIMITS))
    bad = IngestPipeline().run(
        IngestRequest((write_hostile_epub(tmp_path / "x.epub", "encryption"),), vault, LIMITS)
    )
    assert ok.exit_code == 0 and bad.exit_code == 3
    assert list(staging.iterdir()) == []


# --- hostis: cada variante com o código certo e nada publicado -------------------------------


@pytest.mark.parametrize(
    ("kind", "code", "exit_code"),
    [
        ("zip_bomb", "ZIP_LIMIT", 4),
        ("oversized_entry", "ZIP_LIMIT", 4),
        ("path_traversal", "ZIP_LIMIT", 4),
        ("absolute_path", "ZIP_LIMIT", 4),
        ("encrypted_entry", "ZIP_LIMIT", 4),
        ("symlink", "ZIP_LIMIT", 4),
        ("duplicate_name", "ZIP_LIMIT", 4),
        ("dtd", "XML_DTD_FORBIDDEN", 4),
        ("external_entity", "XML_DTD_FORBIDDEN", 4),
        ("deep_xml", "XML_LIMIT", 4),
        ("no_container", "EPUB_MALFORMED", 4),
        ("encryption", "EPUB_DRM", 3),
        ("fixed_layout", "EPUB_FIXED_LAYOUT", 3),
    ],
)
def test_hostile_epubs_fail_with_the_right_code_and_publish_nothing(
    tmp_path, kind, code, exit_code
):
    vault = _vault(tmp_path)
    path = write_hostile_epub(tmp_path / f"{kind}.epub", kind)
    result = IngestPipeline().run(IngestRequest((path,), vault, LIMITS))
    assert (result.files[0].code, result.exit_code) == (code, exit_code)
    assert result.files[0].status is IngestStatus.FAILED and result.files[0].note is None
    assert _notes(vault) == []


@pytest.mark.parametrize(
    ("kind", "code", "exit_code"),
    [
        ("zip_bomb", "ZIP_LIMIT", 4),
        ("path_traversal", "ZIP_LIMIT", 4),
        ("not_a_zip", "ZIP_LIMIT", 4),
        ("dtd", "XML_DTD_FORBIDDEN", 4),
        ("wrong_content_type", "DOCX_MALFORMED", 4),
        ("no_document_xml", "INPUT_FORMAT_UNKNOWN", 2),
        ("wrong_extension", "INPUT_FORMAT_UNKNOWN", 2),
        ("encrypted_package", "INPUT_FORMAT_UNKNOWN", 2),
        ("ole_object", "DOCX_UNSUPPORTED_CONTENT", 3),
        ("inline_ole", "DOCX_UNSUPPORTED_CONTENT", 3),
    ],
)
def test_hostile_docx_fail_with_the_right_code_and_publish_nothing(tmp_path, kind, code, exit_code):
    vault = _vault(tmp_path)
    path = write_hostile_docx(tmp_path / f"{kind}.docx", kind)
    result = IngestPipeline().run(IngestRequest((path,), vault, LIMITS))
    assert (result.files[0].code, result.exit_code) == (code, exit_code)
    assert _notes(vault) == []


def test_macros_are_ignored_with_a_warning_not_executed(tmp_path):
    vault = _vault(tmp_path)
    path = write_hostile_docx(tmp_path / "macro.docx", "macro")
    result = IngestPipeline().run(IngestRequest((path,), vault, LIMITS))
    assert result.exit_code == 0
    assert "DOCX_MACROS_IGNORED" in [d.code for d in result.files[0].diagnostics]


def test_zip_with_a_central_directory_of_many_entries_is_refused_before_opening(tmp_path):
    import zipfile

    path = tmp_path / "muitos.docx"
    with zipfile.ZipFile(path, "w") as archive:
        for number in range(2100):
            archive.writestr(f"f{number}.txt", b"x")
    result = IngestPipeline().run(IngestRequest((path,), _vault(tmp_path), LIMITS))
    assert (result.files[0].code, result.exit_code) == ("ZIP_LIMIT", 4)


def test_empty_directory_and_missing_file_are_input_errors(tmp_path):
    vault = _vault(tmp_path)
    folder = tmp_path / "vazia"
    folder.mkdir()
    empty = IngestPipeline().run(IngestRequest((folder,), vault, LIMITS))
    assert (empty.files[0].code, empty.exit_code) == ("INPUT_FORMAT_UNKNOWN", 2)
    missing = IngestPipeline().run(IngestRequest((tmp_path / "nao.pdf",), vault, LIMITS))
    assert (missing.files[0].code, missing.exit_code) == ("INPUT_UNAVAILABLE", 2)
    blank = tmp_path / "vazio.pdf"
    blank.write_bytes(b"")
    empty_file = IngestPipeline().run(IngestRequest((blank,), vault, LIMITS))
    assert (empty_file.files[0].code, empty_file.exit_code) == ("INPUT_SIZE", 2)


@pytest.mark.skipif(sys.platform == "win32", reason="FIFO e symlink exigem POSIX")
def test_fifo_and_symlink_inputs_are_rejected_without_blocking(tmp_path):
    vault = _vault(tmp_path)
    fifo = tmp_path / "fifo.pdf"
    os.mkfifo(fifo)
    result = IngestPipeline().run(IngestRequest((fifo,), vault, LIMITS))
    assert (result.files[0].code, result.exit_code) == ("INPUT_NOT_FILE", 2)


def test_a_hostile_file_never_stops_the_rest_of_the_batch(tmp_path):
    vault, folder = _vault(tmp_path), tmp_path / "lote"
    folder.mkdir()
    _pdf(folder, "a_bom.pdf")
    write_hostile_epub(folder / "b_bomba.epub", "zip_bomb")
    write_hostile_docx(folder / "c_ole.docx", "ole_object")
    (folder / "d_lixo.pdf").write_bytes(b"%PDF-1.4 lixo")
    write_docx(folder / "e_bom.docx", paragraph("Segundo documento válido."))
    (folder / ".oculto.pdf").write_bytes(b"%PDF-1.4 nao entra")
    (folder / "texto.txt").write_text("sem assinatura", "utf-8")
    result = IngestPipeline().run(IngestRequest((folder,), vault, LIMITS))
    summary = [(f.name, f.code) for f in result.files]
    assert summary == [
        ("a_bom.pdf", None),
        ("b_bomba.epub", "ZIP_LIMIT"),
        ("c_ole.docx", "DOCX_UNSUPPORTED_CONTENT"),
        ("d_lixo.pdf", result.files[3].code),
        ("e_bom.docx", None),
    ]
    assert result.files[3].code and result.files[3].exit_code
    assert result.exit_code == 9
    assert len(_notes(vault)) == 2


@pytest.mark.skipif(sys.platform == "win32", reason="symlink exige privilégio no Windows")
def test_folder_scan_skips_symlinks(tmp_path):
    vault, folder = _vault(tmp_path), tmp_path / "lote"
    folder.mkdir()
    real = _pdf(tmp_path, "real.pdf")
    (folder / "atalho.pdf").symlink_to(real)
    result = IngestPipeline().run(IngestRequest((folder,), vault, LIMITS))
    assert [f.code for f in result.files] == ["INPUT_FORMAT_UNKNOWN"]


# --- injeção: exceções, prazo, supervisão e validação ----------------------------------------


class _Boom:
    def __init__(self, error: BaseException) -> None:
        self.error = error

    def run(self, pedido: WorkerRequest, limits: ConversionLimits) -> WorkerResponse:
        raise self.error

    def mecanismos(self) -> tuple[str, ...]:
        return ("falso",)


def test_unexpected_exceptions_become_failed_outcomes_without_leaking_text(tmp_path):
    vault, pdf = _vault(tmp_path), _pdf(tmp_path)
    os_error = IngestPipeline(_Boom(OSError("C:\\segredo\\pessoal"))).run(
        IngestRequest((pdf,), vault, LIMITS)
    )
    assert (os_error.files[0].code, os_error.exit_code) == ("FILESYSTEM_ERROR", 2)
    other = IngestPipeline(_Boom(RuntimeError("SEGREDO"))).run(IngestRequest((pdf,), vault, LIMITS))
    assert (other.files[0].code, other.exit_code) == ("INGEST_FAILED", 1)
    assert "SEGREDO" not in repr(other) and "segredo" not in repr(os_error)


def test_supervision_unavailable_fails_every_file_and_publishes_nothing(tmp_path, monkeypatch):
    def unavailable() -> Supervisor:
        raise ExtractionError("SUPERVISION_UNAVAILABLE", "Nenhum mecanismo.")

    monkeypatch.setattr("prometeu.application.ingest.select_supervisor", unavailable)
    vault = _vault(tmp_path)
    result = IngestPipeline().run(
        IngestRequest((_pdf(tmp_path, "a.pdf"), _pdf(tmp_path, "b.pdf")), vault, LIMITS)
    )
    assert [f.code for f in result.files] == ["SUPERVISION_UNAVAILABLE"] * 2
    assert result.exit_code == 9 and _notes(vault) == []


class _Slow(_Boom):
    def run(self, pedido: WorkerRequest, limits: ConversionLimits) -> WorkerResponse:
        time.sleep(0.4)
        return WorkerResponse({"ok": False}, ())


def test_the_deadline_is_checked_between_stages_even_without_sigalrm(tmp_path):
    vault = _vault(tmp_path)
    result = IngestPipeline(_Slow(RuntimeError())).run(
        IngestRequest((_pdf(tmp_path),), vault, ConversionLimits(timeout_seconds=0.2))
    )
    assert (result.files[0].code, result.exit_code) == ("TIME_LIMIT", 4)


def test_worker_protocol_errors_are_refused(tmp_path):
    class _Garbage(_Boom):
        def run(self, pedido: WorkerRequest, limits: ConversionLimits) -> WorkerResponse:
            return WorkerResponse({"ok": True, "result": {"document": {"x": 1}}}, ())

    result = IngestPipeline(_Garbage(RuntimeError())).run(
        IngestRequest((_pdf(tmp_path),), _vault(tmp_path), LIMITS)
    )
    assert (result.files[0].code, result.exit_code) == ("DOCUMENT_JSON_INVALID", 4)


class _Rejecting:
    def validate(self, note, document):
        from prometeu.document.contracts import Diagnostic, Severity

        return ValidationResult(
            "markdown",
            ValidationStatus.FAILED,
            (Diagnostic("MARKDOWN_TEXT_MISMATCH", "diverge", Severity.ERROR),),
        )


def test_nothing_is_published_when_validation_fails(tmp_path):
    vault = _vault(tmp_path)
    result = IngestPipeline(validator=_Rejecting()).run(
        IngestRequest((_pdf(tmp_path),), vault, LIMITS)
    )
    assert (result.files[0].code, result.exit_code) == ("MARKDOWN_TEXT_MISMATCH", 6)
    assert _tree(vault) == {} and not (vault / "prometeu").exists()


class _NotRun:
    def validate(self, note, document):
        return ValidationResult("markdown", ValidationStatus.NOT_RUN)


def test_a_validation_that_did_not_run_never_counts_as_passed(tmp_path):
    vault = _vault(tmp_path)
    result = IngestPipeline(validator=_NotRun()).run(
        IngestRequest((_pdf(tmp_path),), vault, LIMITS)
    )
    assert result.files[0].status is IngestStatus.FAILED and _notes(vault) == []


def test_the_vault_is_only_created_for_validated_notes(tmp_path):
    vault = _vault(tmp_path)
    junk = tmp_path / "x.pdf"
    junk.write_text("texto puro", "utf-8")
    IngestPipeline().run(IngestRequest((junk,), vault, LIMITS))
    assert not (vault / "prometeu").exists()


# --- o texto do documento nunca vaza para mensagens, logs ou saída ---------------------------

SECRET = "SEGREDO-do-documento"


def _secret_sources(tmp_path: Path) -> list[Path]:
    return [
        _pdf(tmp_path, "s.pdf", text=SECRET),
        write_epub(tmp_path / "s.epub", [EpubChapter("c1.xhtml", f"<h1>T</h1><p>{SECRET}</p>")]),
        write_docx(tmp_path / "s.docx", paragraph(SECRET)),
        # falhas: o segredo está no documento, a recusa vem de outra causa
        write_epub(
            tmp_path / "drm.epub",
            [EpubChapter("c1.xhtml", f"<p>{SECRET}</p>")],
            encryption_xml=(
                '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                "<EncryptedData/></encryption>"
            ),
        ),
        write_docx(tmp_path / "ole.docx", paragraph(SECRET), ole=True),
    ]


def test_document_text_never_reaches_results_logs_or_cli_output(tmp_path, capsys, caplog):
    from prometeu.cli import main

    vault = _vault(tmp_path)
    sources = _secret_sources(tmp_path)
    with caplog.at_level("DEBUG"):
        result = IngestPipeline().run(IngestRequest(tuple(sources), vault, LIMITS))
        code = main(["ingest", *map(str, sources), "--vault", str(vault)])
    assert [f.status for f in result.files][:3] == [IngestStatus.INGESTED] * 3
    assert result.files[3].status is result.files[4].status is IngestStatus.FAILED
    assert code == 9
    shown = capsys.readouterr()
    assert SECRET not in repr(result) and SECRET not in shown.out + shown.err
    assert SECRET not in caplog.text
    assert str(tmp_path) not in repr(result) and str(tmp_path) not in shown.out
    # o documento publicado, sim, contém o texto: é o conteúdo da nota
    assert any(SECRET in note.read_text("utf-8") for note in _notes(vault))
