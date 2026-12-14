import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from tests.support.docx import paragraph, write_docx
from tests.support.epub import EpubChapter, write_epub
from tests.support.pdf import TextLine, write_pdf

from prometeu.application.ingest import IngestPipeline
from prometeu.document.contracts import ConversionLimits, WorkerRequest, WorkerResponse
from prometeu.document.ingest import IngestRequest, IngestStatus
from prometeu.markdown.exporter import verify_generated_hash
from prometeu.markdown.frontmatter import parse
from prometeu.supervision import select_supervisor

LIMITS = ConversionLimits(timeout_seconds=60)


def _pdf(tmp_path: Path, pages: int) -> Path:
    return write_pdf(
        tmp_path / "p.pdf",
        [
            [TextLine(f"Pagina {n}", 72, 770, 20, bold=True), TextLine(f"Texto {n}.", 72, 730)]
            for n in range(1, pages + 1)
        ],
        {"Title": "Obra"},
    )


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "brain"
    vault.mkdir()
    return vault


class _Tamper:
    """Supervisor real cuja resposta é alterada antes de chegar ao pipeline."""

    def __init__(self, change: Callable[[dict[str, Any]], None]) -> None:
        self.inner = select_supervisor()
        self.change = change

    def run(self, pedido: WorkerRequest, limits: ConversionLimits) -> WorkerResponse:
        response = self.inner.run(pedido, limits)
        body = copy.deepcopy(response.body)
        self.change(body)
        return WorkerResponse(body, response.mechanisms)

    def mecanismos(self) -> tuple[str, ...]:
        return self.inner.mecanismos()


def test_pdf_note_records_the_physical_page_count_in_the_frontmatter(tmp_path):
    vault = _vault(tmp_path)
    result = IngestPipeline().run(IngestRequest((_pdf(tmp_path, 3),), vault, LIMITS))
    assert result.exit_code == 0
    text = (vault / result.files[0].note).read_text("utf-8")
    meta, _ = parse(text)
    assert meta["origem"]["paginas"] == 3
    assert verify_generated_hash(text)


def test_republishing_a_pdf_note_with_paginas_is_unchanged(tmp_path):
    vault, pdf = _vault(tmp_path), _pdf(tmp_path, 2)
    IngestPipeline().run(IngestRequest((pdf,), vault, LIMITS))
    again = IngestPipeline().run(IngestRequest((pdf,), vault, LIMITS))
    assert again.files[0].status is IngestStatus.UNCHANGED


def test_epub_and_docx_notes_have_no_paginas(tmp_path):
    epub = write_epub(tmp_path / "b.epub", [EpubChapter("c1.xhtml", "<h1>T</h1><p>Texto.</p>")])
    docx = write_docx(tmp_path / "c.docx", paragraph("T", style="Heading1") + paragraph("Texto."))
    vault = _vault(tmp_path)
    result = IngestPipeline().run(IngestRequest((epub, docx), vault, LIMITS))
    assert result.exit_code == 0
    for outcome in result.files:
        meta, _ = parse((vault / outcome.note).read_text("utf-8"))
        assert "paginas" not in meta["origem"]


@pytest.mark.parametrize("bad", [0, -1, True, False, "3", 3.0, None, 501])
def test_invalid_pages_in_a_pdf_worker_reply_is_refused(tmp_path, bad):
    def change(body: dict[str, Any]) -> None:
        body["result"]["pages"] = bad

    vault = _vault(tmp_path)
    result = IngestPipeline(_Tamper(change)).run(IngestRequest((_pdf(tmp_path, 1),), vault, LIMITS))
    assert result.files[0].code == "WORKER_PROTOCOL"
    assert not (vault / "prometeu" / "documentos").exists() or not any(
        (vault / "prometeu" / "documentos").glob("*.md")
    )


def test_missing_pages_in_a_pdf_worker_reply_is_refused(tmp_path):
    def change(body: dict[str, Any]) -> None:
        del body["result"]["pages"]

    result = IngestPipeline(_Tamper(change)).run(
        IngestRequest((_pdf(tmp_path, 1),), _vault(tmp_path), LIMITS)
    )
    assert result.files[0].code == "WORKER_PROTOCOL"


@pytest.mark.parametrize("kind", ["epub", "docx"])
def test_pages_in_an_epub_or_docx_worker_reply_is_refused(tmp_path, kind):
    if kind == "epub":
        path = write_epub(tmp_path / "b.epub", [EpubChapter("c1.xhtml", "<p>Texto.</p>")])
    else:
        path = write_docx(tmp_path / "c.docx", paragraph("Texto."))

    def change(body: dict[str, Any]) -> None:
        body["result"]["pages"] = 2

    result = IngestPipeline(_Tamper(change)).run(IngestRequest((path,), _vault(tmp_path), LIMITS))
    assert result.files[0].code == "WORKER_PROTOCOL"
