import os
from dataclasses import asdict
from pathlib import Path

from tests.support.pdf import write_pdf

from prometeu.application.metadata import resolve_metadata
from prometeu.cleaning.normalize import normalize
from prometeu.document import serialization
from prometeu.document.contracts import ConversionLimits, ConversionRequest, WorkerRequest
from prometeu.document.model import Paragraph
from prometeu.extraction import PdfPlumberExtractor
from prometeu.structure.reconstruct import reconstruct
from prometeu.supervision import select_supervisor

SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "sample.pdf"
LIMITS = ConversionLimits(timeout_seconds=30)


def _run(path: Path, fmt: str):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        request = WorkerRequest(
            module="prometeu.worker",
            body={"format": fmt, "limits": asdict(LIMITS)},
            error_prefix="WORKER",
            fd=fd,
            path=path,
        )
        return select_supervisor().run(request, LIMITS)
    finally:
        os.close(fd)


def _texts(document):
    return [b.text for c in document.chapters for b in c.blocks if isinstance(b, Paragraph)]


def test_worker_pdf_matches_the_in_process_pipeline():
    response = _run(SAMPLE, "pdf")
    assert response.body["ok"] is True
    document = serialization.from_data(response.body["result"]["document"])
    extractor = PdfPlumberExtractor()
    inspection = extractor.inspect(SAMPLE, LIMITS)
    physical = extractor.extract(SAMPLE, inspection, LIMITS)
    metadata, _ = resolve_metadata(ConversionRequest(SAMPLE), physical.metadata, "", physical)
    expected = normalize(reconstruct(physical, metadata).document, physical).document
    assert _texts(document) == _texts(expected)
    assert [c.id for c in document.chapters] == [c.id for c in expected.chapters]
    assert serialization.diagnostics_from_data(response.body["result"]["diagnostics"]) is not None


def test_worker_refuses_empty_pdf_with_the_existing_code(tmp_path):
    # PDF sem texto: PDF_EMPTY; o PDF só-imagem (PDF_VISUAL_ONLY_CONTENT) entra em F15
    empty = write_pdf(tmp_path / "vazio.pdf", [[]])
    response = _run(empty, "pdf")
    assert response.body["ok"] is False
    assert response.body["error"]["category"] == "unsupported"
    assert response.body["error"]["code"] == "PDF_EMPTY"


def test_worker_reports_malformed_pdf_without_leaking_content(tmp_path):
    bad = tmp_path / "ruim.pdf"
    bad.write_bytes(b"%PDF-1.4\nSEGREDO-DO-DOCUMENTO\n")
    response = _run(bad, "pdf")
    assert response.body["ok"] is False
    assert response.body["error"]["code"] == "PDF_MALFORMED"
    assert "SEGREDO" not in str(response.body)


def test_worker_rejects_an_unregistered_format():
    response = _run(SAMPLE, "pptx")
    assert response.body["ok"] is False
    assert response.body["error"]["category"] == "input"
    assert response.body["error"]["code"] == "INPUT_FORMAT_UNKNOWN"
