from pathlib import Path

from prometeu.cli import main
from prometeu.document.contracts import Diagnostic
from prometeu.document.ingest import FileOutcome, IngestResult, IngestStatus


def test_ingest_prints_one_line_per_file_escapes_controls_and_returns_the_exit_code(
    monkeypatch, capsys
):
    outcome = (
        FileOutcome("a.pdf", IngestStatus.INGESTED, Path("prometeu/documentos/a.md")),
        FileOutcome(
            "b.pdf",
            IngestStatus.FAILED,
            None,
            code="EPUB_DRM",
            exit_code=3,
            diagnostics=(Diagnostic("EPUB_DRM", "Falha\x1b[31m"),),
        ),
    )
    monkeypatch.setattr("prometeu.cli.IngestPipeline.run", lambda *_: IngestResult(outcome))
    assert main(["ingest", "pasta", "--vault", "cofre"]) == 9
    out = capsys.readouterr().out
    assert "a.pdf" in out and "EPUB_DRM" in out
    assert "\x1b" not in out and "\\u001b" in out


def test_ingest_labels_unchanged_and_single_file_uses_the_category_exit_code(monkeypatch, capsys):
    outcome = (
        FileOutcome("a.pdf", IngestStatus.UNCHANGED, Path("prometeu/documentos/a.md")),
        FileOutcome("b\x1b.pdf", IngestStatus.FAILED, None, code="EPUB_DRM", exit_code=3),
    )
    monkeypatch.setattr(
        "prometeu.cli.IngestPipeline.run", lambda *_: IngestResult(outcome[1:], single_file=True)
    )
    assert main(["ingest", "b.pdf", "--vault", "cofre"]) == 3
    out = capsys.readouterr().out
    assert "FALHA b\\u001b.pdf: EPUB_DRM" in out and "\x1b" not in out
    monkeypatch.setattr("prometeu.cli.IngestPipeline.run", lambda *_: IngestResult(outcome[:1]))
    assert main(["ingest", "a.pdf", "--vault", "cofre"]) == 0
    assert "SEM MUDANÇA a.pdf -> prometeu/documentos/a.md" in capsys.readouterr().out


def test_top_level_help_lists_convert_and_ingest(capsys):
    try:
        main(["--help"])
    except SystemExit as exit_:
        assert exit_.code == 0
    out = capsys.readouterr().out
    assert "convert" in out and "ingest" in out


def test_ingest_requires_a_vault(capsys):
    try:
        main(["ingest", "x.pdf"])
    except SystemExit as exit_:
        assert exit_.code == 2
    assert "--vault" in capsys.readouterr().err
