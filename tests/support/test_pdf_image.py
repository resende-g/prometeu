from pathlib import Path

from prometeu.document.contracts import ConversionLimits, DocumentKind
from prometeu.extraction import PdfPlumberExtractor
from tests.support.pdf import write_image_only_pdf


def test_image_only_pdf_is_classified_as_scanned(tmp_path: Path):
    path = write_image_only_pdf(tmp_path / "scan.pdf")
    inspection = PdfPlumberExtractor().inspect(path, ConversionLimits(timeout_seconds=20))
    assert inspection.kind is DocumentKind.SCANNED and inspection.visual_only_pages == (1,)
