from pathlib import Path

from tests.support.epub import EpubChapter, write_epub

from prometeu.application.ingest import IngestPipeline
from prometeu.cli import main
from prometeu.document.ingest import IngestRequest, IngestStatus

SENTINEL_TEXT = "Minha anotação abaixo da sentinela."


def _setup(tmp_path: Path) -> tuple[Path, Path, Path]:
    epub = write_epub(
        tmp_path / "b.epub",
        [EpubChapter("c1.xhtml", "<h1>Titulo</h1><p>Primeira frase sintética.</p>")],
    )
    vault = tmp_path / "brain"
    vault.mkdir()
    result = IngestPipeline().run(IngestRequest((epub,), vault))
    note = vault / result.files[0].note
    note.write_bytes(
        note.read_text("utf-8")
        .replace("Primeira", "Primeira EDITADA", 1)
        .__add__(f"\n{SENTINEL_TEXT}\n")
        .encode("utf-8")
    )
    return epub, vault, note


def test_request_defaults_to_no_force():
    assert IngestRequest((Path("a.pdf"),), Path("v")).force is False


def test_without_force_the_cli_refuses_a_hand_edited_note(tmp_path, capsys):
    epub, vault, note = _setup(tmp_path)
    before = note.read_bytes()
    assert main(["ingest", str(epub), "--vault", str(vault)]) != 0
    assert "VAULT_NOTE_EDITED" in capsys.readouterr().out
    assert note.read_bytes() == before


def test_force_replaces_the_generated_part_and_saves_a_backup(tmp_path, capsys):
    epub, vault, note = _setup(tmp_path)
    edited = note.read_bytes()
    assert main(["ingest", str(epub), "--vault", str(vault), "--force"]) == 0
    out = capsys.readouterr().out
    assert "VAULT_BACKUP_SAVED" in out and "backup" in out
    text = note.read_text("utf-8")
    assert "EDITADA" not in text and SENTINEL_TEXT in text
    backups = list((vault / ".prometeu" / "backup").glob("*.md"))
    assert [b.read_bytes() for b in backups] == [edited]


def test_force_is_a_noop_on_an_unedited_note(tmp_path):
    epub, vault, note = _setup(tmp_path)
    note.write_bytes(
        note.read_text("utf-8").replace("Primeira EDITADA", "Primeira", 1).encode("utf-8")
    )
    result = IngestPipeline().run(IngestRequest((epub,), vault, force=True))
    assert result.files[0].status is IngestStatus.UNCHANGED
    assert not (vault / ".prometeu" / "backup").exists()


def test_ingest_help_explains_force(capsys):
    try:
        main(["ingest", "--help"])
    except SystemExit:
        pass
    out = " ".join(capsys.readouterr().out.split())
    assert "--force" in out and ".prometeu/backup/" in out
