import hashlib
import os
import sys
import threading
from datetime import UTC, datetime, timedelta

import pytest
from tests.support.semantic import rich_document

from prometeu.document.contracts import InputError, VaultConflictError
from prometeu.document.ingest import DocumentFormat, MarkdownOptions, SourceFile
from prometeu.document.model import Chapter, Image, Inline, Metadata, Paragraph, SemanticDocument
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import SENTINEL, MarkdownNoteExporter, verify_generated_hash
from prometeu.vault import publish as publish_module
from prometeu.vault.layout import VaultLayout
from prometeu.vault.publish import PublishStatus, publish_document

T0 = datetime(2026, 12, 13, 14, 0, 0, tzinfo=UTC)
PNG = b"\x89PNG" + b"0" * 8


def _note(sha="a" * 64, version="0.2.0", when=T0, document=None):
    source = SourceFile("livro.pdf", DocumentFormat.PDF, sha, 10)
    return MarkdownNoteExporter().export(
        document or rich_document(), source, MarkdownOptions(when, version)
    )


@pytest.fixture
def layout(tmp_path):
    value = VaultLayout(tmp_path)
    value.ensure()
    return value


def _path(layout, note=None):
    return layout.note_path("documentos", (note or _note()).filename)


def _folder(layout):
    return layout.root / "prometeu" / "documentos"


def _leftovers(layout):
    return [p.name for p in _folder(layout).iterdir() if p.name.endswith(".tmp")]


def _append(path, text):
    path.write_bytes(path.read_bytes() + text.encode("utf-8"))


def test_creates_the_note_atomically_and_leaves_no_temporary(layout):
    outcome = publish_document(layout, _note(), None)
    assert outcome.status is PublishStatus.CREATED
    assert outcome.relative_path.as_posix() == f"prometeu/documentos/{_note().filename}"
    assert [p.name for p in _folder(layout).iterdir()] == [_note().filename]


def test_written_bytes_are_utf8_lf_exactly_as_exported(layout, monkeypatch):
    # o autocrlf global do git e o modo texto do Windows nunca podem aparecer no arquivo
    document = SemanticDocument(
        "d",
        Metadata("Título", "urn:x"),
        (Chapter("c", None, (Paragraph("p", (Inline("ação — 世界"),)),)),),
    )
    note = _note(document=document)
    publish_document(layout, note, None)
    data = _path(layout, note).read_bytes()
    assert b"\r" not in data and data == note.text.encode("utf-8")
    assert not data.startswith(b"\xef\xbb\xbf")


def test_same_source_and_version_changes_nothing(layout):
    publish_document(layout, _note(), None)
    path = _path(layout)
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    outcome = publish_document(layout, _note(when=T0 + timedelta(days=1)), None)
    assert outcome.status is PublishStatus.UNCHANGED
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not _leftovers(layout)


def test_user_section_survives_regeneration_by_a_newer_converter(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    path.write_text(path.read_text("utf-8") + "\nminha anotação\n", "utf-8", newline="\n")
    outcome = publish_document(layout, _note(version="0.3.0"), None)
    assert outcome.status is PublishStatus.UPDATED
    text = path.read_text("utf-8")
    assert "minha anotação" in text and "0.3.0" in text and "0.2.0" not in text
    assert verify_generated_hash(text)
    assert b"\r" not in path.read_bytes()


def test_user_section_is_preserved_byte_for_byte_even_when_odd(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    odd = "\n\n%% comentário %%\r\n- [ ] tarefa\tcom TAB\r\n[[outra nota]] #tag ^ancora\n\n\n"
    _append(path, odd)
    tail_before = path.read_bytes().split(b"\n" + SENTINEL.encode() + b"\n", 1)[1]
    publish_document(layout, _note(version="0.3.0"), None)
    tail_after = path.read_bytes().split(b"\n" + SENTINEL.encode() + b"\n", 1)[1]
    assert tail_after == tail_before and tail_after.endswith(odd.encode("utf-8"))


def test_tags_edited_by_the_user_survive_in_line_or_block_form(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    text = path.read_text("utf-8").replace("tags: []", "tags:\n  - lgpd\n  - privacidade", 1)
    path.write_bytes(text.encode("utf-8"))
    assert verify_generated_hash(path.read_text("utf-8"))  # tags não entram no hash
    publish_document(layout, _note(version="0.3.0"), None)
    meta, _ = frontmatter.parse(path.read_text("utf-8"))
    assert meta["tags"] == ["lgpd", "privacidade"] and meta["conversor"]["versao"] == "0.3.0"
    assert verify_generated_hash(path.read_text("utf-8"))


def test_hand_edit_above_the_sentinel_is_never_overwritten(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    edited = path.read_text("utf-8").replace("Texto", "Texto EDITADO", 1)
    path.write_text(edited, "utf-8", newline="\n")
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_EDITED" and caught.value.exit_code == 7
    assert path.read_text("utf-8") == edited
    assert not _leftovers(layout)


def test_hand_edit_is_reported_even_for_the_same_version(layout):
    publish_document(layout, _note(), None)
    path = _path(layout)
    edited = path.read_text("utf-8").replace("Texto", "Texto EDITADO", 1)
    path.write_text(edited, "utf-8", newline="\n")
    with pytest.raises(VaultConflictError):
        publish_document(layout, _note(), None)
    assert path.read_text("utf-8") == edited


def test_force_regenerates_the_edited_part_but_keeps_user_section_and_tags(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    text = path.read_text("utf-8").replace("Texto", "Texto EDITADO", 1)
    text = text.replace("tags: []", "tags: [meu]", 1) + "\nminha anotação\n"
    path.write_bytes(text.encode("utf-8"))
    outcome = publish_document(layout, _note(version="0.2.0"), None, force=True)
    assert outcome.status is PublishStatus.UPDATED
    result = path.read_text("utf-8")
    assert "EDITADO" not in result and "minha anotação" in result
    assert frontmatter.parse(result)[0]["tags"] == ["meu"] and verify_generated_hash(result)


def test_force_cannot_preserve_what_it_cannot_find(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    broken = path.read_text("utf-8").replace(SENTINEL, "removida", 1) + "\nminha anotação\n"
    path.write_bytes(broken.encode("utf-8"))
    for force in (False, True):
        with pytest.raises(VaultConflictError) as caught:
            publish_document(layout, _note(version="0.3.0"), None, force=force)
        assert caught.value.code == "VAULT_NOTE_EDITED"
        assert path.read_bytes() == broken.encode("utf-8")


def test_unreadable_existing_note_is_never_overwritten_even_with_force(layout):
    note = _note()
    for content in (b"vencedor", b"\xff\xfe\x00", b"---\nprometeu: &x 1\n---\nx"):
        _path(layout, note).write_bytes(content)
        for force in (False, True):
            with pytest.raises(VaultConflictError) as caught:
                publish_document(layout, note, None, force=force)
            assert caught.value.code == "VAULT_NOTE_EDITED"
            assert _path(layout, note).read_bytes() == content


def test_same_id_with_a_different_source_hash_is_a_collision(layout):
    publish_document(layout, _note(sha="a" * 64), None)
    other = "a" * 8 + "b" * 56  # mesmo prefixo de 8 hex => mesmo id/arquivo
    before = _path(layout).read_bytes()
    for force in (False, True):
        with pytest.raises(VaultConflictError) as caught:
            publish_document(layout, _note(sha=other, version="0.3.0"), None, force=force)
        assert caught.value.code == "VAULT_ID_COLLISION"
    assert _path(layout).read_bytes() == before


def _real_link_with_winner(real_link, winner=b"vencedor"):
    def race(src, dst, **kwargs):
        fd = os.open(
            dst,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0),
            dir_fd=kwargs.get("dst_dir_fd"),
        )
        os.write(fd, winner)
        os.close(fd)
        return real_link(src, dst, **kwargs)

    return race


def test_a_concurrent_creation_is_never_overwritten(layout, monkeypatch):
    note = _note()
    monkeypatch.setattr(os, "link", _real_link_with_winner(os.link))
    with pytest.raises(VaultConflictError):
        publish_document(layout, note, None)
    assert layout.note_path("documentos", note.filename).read_bytes() == b"vencedor"
    assert not _leftovers(layout)


def test_a_concurrent_creation_of_the_same_document_is_accepted_as_unchanged(layout, monkeypatch):
    note = _note()
    real_link = os.link
    state = {"raced": False}

    def race(src, dst, **kwargs):
        if not state["raced"]:
            state["raced"] = True
            other = _folder(layout) / "origem.tmp"
            other.write_bytes(note.text.encode("utf-8"))
            real_link(other, _folder(layout) / note.filename)
            other.unlink()
        return real_link(src, dst, **kwargs)

    monkeypatch.setattr(os, "link", race)
    assert publish_document(layout, note, None).status is PublishStatus.UNCHANGED
    assert _path(layout, note).read_bytes() == note.text.encode("utf-8")
    assert not _leftovers(layout)


def test_text_the_user_writes_between_reading_and_replacing_is_not_lost(layout, monkeypatch):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    _append(path, "\nanotação antiga\n")
    state = {"done": False}

    def user_types_meanwhile():
        if not state["done"]:
            state["done"] = True
            _append(path, "anotação feita durante a publicação\n")

    monkeypatch.setattr(publish_module, "_before_commit", user_types_meanwhile)
    outcome = publish_document(layout, _note(version="0.3.0"), None)
    assert outcome.status is PublishStatus.UPDATED
    text = path.read_text("utf-8")
    assert "anotação antiga" in text and "feita durante a publicação" in text
    assert "0.3.0" in text and not _leftovers(layout)


def test_a_note_that_keeps_changing_fails_cleanly_without_losing_text(layout, monkeypatch):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    counter = {"n": 0}

    def user_keeps_typing():
        counter["n"] += 1
        _append(path, f"linha {counter['n']}\n")

    monkeypatch.setattr(publish_module, "_before_commit", user_keeps_typing)
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_EDITED"
    text = path.read_text("utf-8")
    assert "linha 1" in text and "linha 2" in text and not _leftovers(layout)


def test_a_failed_write_leaves_no_partial_note_or_temporary(layout, monkeypatch):
    def broken(fd):
        raise OSError("disco cheio")

    monkeypatch.setattr(os, "fsync", broken)
    with pytest.raises(OSError):
        publish_document(layout, _note(), None)
    assert list(_folder(layout).iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Obsidian com o arquivo aberto")
def test_replace_blocked_by_another_program_becomes_a_clean_conflict(layout, monkeypatch):
    publish_document(layout, _note(version="0.2.0"), None)
    before = _path(layout).read_bytes()

    def denied(src, dst):
        raise PermissionError("em uso")

    monkeypatch.setattr(os, "replace", denied)
    monkeypatch.setattr(publish_module.time, "sleep", lambda _: None)
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_EDITED"
    assert _path(layout).read_bytes() == before and not _leftovers(layout)


def test_concurrent_ingestions_of_the_same_document_never_corrupt_the_note(layout):
    publish_document(layout, _note(version="0.1.0"), None)
    path = _path(layout)
    _append(path, "\nminha anotação\n")
    outcomes = []
    errors = []

    def run(version):
        try:
            outcomes.append(publish_document(layout, _note(version=version), None).status)
        except VaultConflictError as error:
            errors.append(error.code)

    threads = [threading.Thread(target=run, args=(f"0.{2 + i % 3}.0",)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    text = path.read_text("utf-8")
    assert verify_generated_hash(text) and "minha anotação" in text and "\r" not in text
    assert text.count(SENTINEL) == 1 and not _leftovers(layout)
    assert len(outcomes) + len(errors) == 8 and set(errors) <= {"VAULT_NOTE_EDITED"}
    assert outcomes  # ao menos uma publicou


def test_concurrent_first_ingestions_create_exactly_one_note(layout):
    results = []

    def run():
        results.append(publish_document(layout, _note(), None).status)

    threads = [threading.Thread(target=run) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(PublishStatus.CREATED) == 1
    assert set(results) <= {PublishStatus.CREATED, PublishStatus.UNCHANGED}
    assert [p.name for p in _folder(layout).iterdir()] == [_note().filename]
    assert _path(layout).read_bytes() == _note().text.encode("utf-8")


def _document_with_image(data=PNG, name="figura-1.png"):
    digest = hashlib.sha256(data).hexdigest()
    image = Image("im1", name, "alt", "image/png", digest, len(data))
    return SemanticDocument("d", Metadata("Com figura", "urn:x"), (Chapter("c", None, (image,)),))


def _staged(tmp_path, data=PNG, name="figura-1.png"):
    staging = tmp_path / "staging"
    staging.mkdir(exist_ok=True)
    (staging / name).write_bytes(data)
    return staging


def test_attachments_are_published_before_the_note(layout, tmp_path):
    note = _note(document=_document_with_image())
    published = publish_document(layout, note, _staged(tmp_path))
    stem = note.filename.removesuffix(".md")
    target = layout.root / "prometeu" / "anexos" / stem / "figura-1.png"
    assert published.status is PublishStatus.CREATED and target.read_bytes() == PNG
    assert [p.name for p in target.parent.iterdir()] == ["figura-1.png"]


def test_attachments_failure_publishes_no_note(layout, tmp_path):
    note = _note(document=_document_with_image())
    staging = _staged(tmp_path, data=PNG + b"adulterado")  # SHA-256 diferente do declarado
    with pytest.raises(VaultConflictError):
        publish_document(layout, note, staging)
    assert list(_folder(layout).iterdir()) == []
    with pytest.raises(VaultConflictError):  # arquivo ausente
        publish_document(layout, note, tmp_path / "vazio")
    assert list(_folder(layout).iterdir()) == []


def test_existing_attachment_with_other_content_is_a_collision(layout, tmp_path):
    note = _note(document=_document_with_image())
    stem = note.filename.removesuffix(".md")
    folder = layout.root / "prometeu" / "anexos" / stem
    folder.mkdir(parents=True)
    (folder / "figura-1.png").write_bytes(b"outra imagem")
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, note, _staged(tmp_path))
    assert caught.value.code == "VAULT_ID_COLLISION"
    assert (folder / "figura-1.png").read_bytes() == b"outra imagem"
    assert list(_folder(layout).iterdir()) == []


def test_identical_existing_attachment_is_skipped(layout, tmp_path):
    note = _note(document=_document_with_image())
    staging = _staged(tmp_path)
    publish_document(layout, note, staging)
    stem = note.filename.removesuffix(".md")
    target = layout.root / "prometeu" / "anexos" / stem / "figura-1.png"
    before = target.stat().st_mtime_ns
    again = _note(document=_document_with_image(), version="0.3.0")
    assert publish_document(layout, again, staging).status is PublishStatus.UPDATED
    assert target.stat().st_mtime_ns == before and target.read_bytes() == PNG


def test_publishing_never_follows_a_symlinked_documents_folder(layout, tmp_path):
    if sys.platform == "win32":
        pytest.skip("symlink exige privilégio")
    outside = tmp_path / "fora"
    outside.mkdir()
    folder = _folder(layout)
    folder.rmdir()
    folder.symlink_to(outside, target_is_directory=True)
    with pytest.raises(InputError) as caught:
        publish_document(layout, _note(), None)
    assert caught.value.code == "VAULT_PATH_OUTSIDE" and list(outside.iterdir()) == []


def test_publishing_never_writes_through_a_symlinked_note(layout, tmp_path):
    if sys.platform == "win32":
        pytest.skip("symlink exige privilégio")
    victim = tmp_path / "alvo.md"
    victim.write_text("não toque", "utf-8")
    _path(layout).symlink_to(victim)
    with pytest.raises(InputError) as caught:
        publish_document(layout, _note(), None)
    assert caught.value.code == "VAULT_PATH_OUTSIDE" and victim.read_text("utf-8") == "não toque"


def test_note_name_with_traversal_is_refused_before_any_write(layout):
    note = _note()
    object.__setattr__(note, "filename", "..\\fora.md" if sys.platform == "win32" else "a/../b.md")
    with pytest.raises(InputError) as caught:
        publish_document(layout, note, None)
    assert caught.value.code == "VAULT_PATH_OUTSIDE"
    assert list(_folder(layout).iterdir()) == []
