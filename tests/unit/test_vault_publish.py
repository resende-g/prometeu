import errno
import hashlib
import os
import re
import stat
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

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

    def denied(src, dst, **kwargs):
        raise PermissionError("em uso")

    monkeypatch.setattr(os, "replace", denied)
    monkeypatch.setattr(publish_module.time, "sleep", lambda _: None)
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_LOCKED"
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


# --- F13b: frontmatter do usuário, backup, janela de corrida e erros tipados -------------------


def _set_header(path, old, new):
    text = path.read_text("utf-8")
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode("utf-8"))


def _header_lines(path):
    return path.read_text("utf-8").split("\n---\n", 1)[0]


def _backups(layout):
    folder = layout.root / ".prometeu" / "backup"
    return sorted(folder.iterdir()) if folder.is_dir() else []


def _index_leftovers(layout):
    return [p.name for p in (layout.root / ".prometeu").iterdir() if p.name.endswith(".tmp")]


@pytest.mark.parametrize(
    "written, expected",
    [
        ("tags: foo", ["foo"]),
        ('tags: "a b"', ["a b"]),
        ("tags: a b", ["a b"]),
        ("tags: 2026", 2026),
        ("tags: true", True),
        ("tags: [lgpd, direito]", ["lgpd", "direito"]),
        ("tags:\n  - lgpd\n  - direito", ["lgpd", "direito"]),
    ],
)
def test_scalar_tags_are_never_lost(layout, written, expected):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    _set_header(path, "tags: []", written)
    assert verify_generated_hash(path.read_text("utf-8"))
    publish_document(layout, _note(version="0.3.0"), None)
    result = path.read_text("utf-8")
    meta, _ = frontmatter.parse(result)
    assert meta["tags"] == expected and meta["conversor"]["versao"] == "0.3.0"
    assert verify_generated_hash(result)


def test_tags_that_the_reader_cannot_parse_are_kept_line_for_line(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    odd = "tags:\n  # meus rótulos\n  - {a: 1}\n  - 'b'"
    _set_header(path, "tags: []", odd)
    publish_document(layout, _note(version="0.3.0"), None)
    assert odd in path.read_text("utf-8") and verify_generated_hash(path.read_text("utf-8"))


USER_KEYS = (
    "aliases: [x, 'y z']\n"
    'cssclasses:\n  - wide\n  - "a b"\n'
    "# comentário meu\n"
    "custom: 'entre aspas simples' # e comentário\n"
    "nested:\n  deep:\n    - 1\n    - {a: b}\n"
    "descricao: |\n  linha 1\n\n  linha 2\n"
    '"chave com espaço": 3'
)


def _add_user_keys(path):
    _set_header(path, "\n---\n", "\n" + USER_KEYS + "\n---\n")


@pytest.mark.parametrize("force", [False, True])
def test_user_frontmatter_keys_survive_republishing_byte_for_byte(layout, force):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    _add_user_keys(path)
    assert verify_generated_hash(path.read_text("utf-8"))  # chave do usuário não é edição
    if force:
        _set_header(path, "Texto", "Texto EDITADO")
    publish_document(layout, _note(version="0.3.0"), None, force=force)
    result = path.read_text("utf-8")
    assert USER_KEYS in result and "0.3.0" in result and "EDITADO" not in result
    assert verify_generated_hash(result)
    assert "tags: []" in result  # a gerada continua no lugar de sempre


def test_user_keys_alone_are_not_an_edit_and_the_same_version_stays_unchanged(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    _add_user_keys(path)
    before = path.read_bytes()
    outcome = publish_document(layout, _note(version="0.2.0"), None)
    assert outcome.status is PublishStatus.UNCHANGED and path.read_bytes() == before


def test_editing_a_generated_key_counts_as_an_edit(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    _add_user_keys(path)
    _set_header(path, "tipo: documento", "tipo: norma")
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_EDITED"
    outcome = publish_document(layout, _note(version="0.3.0"), None, force=True)
    assert outcome.status is PublishStatus.UPDATED and USER_KEYS in path.read_text("utf-8")


def test_force_keeps_a_byte_exact_backup_of_the_old_note(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    text = path.read_text("utf-8").replace("Texto", "Texto EDITADO", 1) + "\nminha anotação\n"
    path.write_bytes(text.encode("utf-8"))
    outcome = publish_document(layout, _note(version="0.2.0"), None, force=True)
    (saved,) = _backups(layout)
    assert saved.read_bytes() == text.encode("utf-8")
    stem = _note().filename.removesuffix(".md")
    assert re.fullmatch(re.escape(stem) + r"\.[0-9]{8}T[0-9]{6}Z\.md", saved.name)
    assert outcome.backup == Path(".prometeu") / "backup" / saved.name
    assert "backup" in outcome.message and not _index_leftovers(layout)


def test_a_false_sentinel_cannot_make_force_lose_text(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    text = path.read_text("utf-8")
    cut = text.index("%% prometeu:usuario %%")
    # o usuário apagou a sentinela real e escreveu outra, num bloco de código, bem abaixo
    forged = (
        text[:cut] + "anotação importante A\n\n```\n%% prometeu:usuario %%\n```\n\nanotação B\n"
    ).replace("Texto", "Texto EDITADO", 1)
    path.write_bytes(forged.encode("utf-8"))
    publish_document(layout, _note(version="0.3.0"), None, force=True)
    (saved,) = _backups(layout)
    recovered = saved.read_text("utf-8")
    assert (
        recovered == forged and "anotação importante A" in recovered and "anotação B" in recovered
    )


def test_no_backup_when_the_generated_part_is_intact_or_not_forced(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    publish_document(layout, _note(version="0.3.0"), None, force=True)  # íntegra: sem backup
    assert _backups(layout) == []


def test_backups_never_overwrite_each_other(layout, monkeypatch):
    monkeypatch.setattr(publish_module, "_utcnow", lambda: T0)
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    texts = []
    for round_ in range(3):
        text = path.read_text("utf-8").replace("Texto", f"Texto E{round_}", 1)
        path.write_bytes(text.encode("utf-8"))
        texts.append(text.encode("utf-8"))
        publish_document(layout, _note(version="0.2.0"), None, force=True)
    saved = _backups(layout)
    assert len(saved) == 3 and sorted(p.read_bytes() for p in saved) == sorted(texts)
    assert len({p.name for p in saved}) == 3 and not _index_leftovers(layout)


def test_user_text_written_in_place_during_the_replace_is_merged_back(layout, monkeypatch):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    _append(path, "\nanotação antiga\n")
    real_replace = os.replace
    state = {"done": False}

    def typing_at_the_worst_moment(src, dst, **kwargs):
        if not state["done"]:
            state["done"] = True
            _append(path, "anotação no pior momento\n")  # no mesmo arquivo, em curso
        return real_replace(src, dst, **kwargs)

    monkeypatch.setattr(os, "replace", typing_at_the_worst_moment)
    outcome = publish_document(layout, _note(version="0.3.0"), None)
    text = path.read_text("utf-8")
    assert outcome.status is PublishStatus.UPDATED
    assert "anotação antiga" in text and "anotação no pior momento" in text and "0.3.0" in text
    assert verify_generated_hash(text) and not _leftovers(layout) and not _index_leftovers(layout)
    assert [p.read_bytes() for p in _backups(layout)] and outcome.backups  # nunca se perde


def test_an_unmergeable_race_keeps_the_text_in_a_backup_and_reports_a_conflict(layout, monkeypatch):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    real_replace = os.replace
    state = {"done": False}

    def edits_the_generated_part(src, dst, **kwargs):
        if not state["done"]:
            state["done"] = True
            _append(path, "texto do usuário perdido?\n")
            _set_header(path, "tipo: documento", "tipo: norma")
        return real_replace(src, dst, **kwargs)

    monkeypatch.setattr(os, "replace", edits_the_generated_part)
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_EDITED" and "backup" in str(caught.value)
    (saved,) = _backups(layout)
    assert "texto do usuário perdido?" in saved.read_text("utf-8") and not _index_leftovers(layout)


def test_a_read_only_or_locked_note_gets_its_own_code_and_message(layout, monkeypatch):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    calls = {"n": 0, "slept": 0.0}

    def denied(src, dst, **kwargs):
        calls["n"] += 1
        raise PermissionError("em uso")

    monkeypatch.setattr(os, "replace", denied)
    monkeypatch.setattr(
        publish_module.time, "sleep", lambda s: calls.__setitem__("slept", calls["slept"] + s)
    )
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_LOCKED" and caught.value.exit_code == 7
    assert "outro programa" in str(caught.value)
    assert calls["n"] == 8 and 1.5 <= calls["slept"] <= 2.5  # recuo exponencial, ~2 s
    os.chmod(path, stat.S_IREAD)
    try:
        calls["n"] = 0
        with pytest.raises(VaultConflictError) as read_only:
            publish_document(layout, _note(version="0.3.0"), None)
        assert read_only.value.code == "VAULT_NOTE_LOCKED"
        assert "outro programa" not in str(read_only.value) and "somente leitura" in str(
            read_only.value
        )
        assert calls["n"] <= 1  # sem esperar à toa (no Windows nem tenta)
    finally:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    assert not _leftovers(layout) and not _index_leftovers(layout)


def test_an_unlink_failure_never_masks_the_real_error(layout, monkeypatch):
    def broken(fd):
        raise OSError("disco cheio")

    def stuck(*args, **kwargs):
        raise PermissionError("antivírus segurando o temporário")

    monkeypatch.setattr(os, "fsync", broken)
    monkeypatch.setattr(os, "unlink", stuck)
    with pytest.raises(OSError, match="disco cheio"):
        publish_document(layout, _note(), None)


def test_a_folder_in_place_of_the_note_is_a_typed_refusal(layout):
    _path(layout).mkdir()
    with pytest.raises(InputError) as caught:
        publish_document(layout, _note(), None)
    assert caught.value.code == "VAULT_PATH_OUTSIDE"


def _too_long(winerror):
    error = OSError(errno.ENOENT, "caminho")
    error.winerror = winerror
    return error


@pytest.mark.parametrize(
    "error", [_too_long(206), _too_long(3), OSError(errno.ENAMETOOLONG, "longo")]
)
def test_a_too_long_path_is_a_typed_refusal(layout, monkeypatch, error):
    def refuse(src, dst, **kwargs):
        raise error

    monkeypatch.setattr(os, "link", refuse)
    with pytest.raises(InputError) as caught:
        publish_document(layout, _note(), None)
    assert caught.value.code == "VAULT_PATH_TOO_LONG" and caught.value.exit_code == 2
    assert not _leftovers(layout)


def test_long_paths_are_refused_up_front_on_windows_without_long_path_support(monkeypatch):
    long_path = Path("C:/") / ("a" * 100) / ("b" * 100) / ("c" * 70) / "nota.md"
    assert len(str(long_path)) > 259
    monkeypatch.setattr(publish_module, "_long_paths_enabled", lambda: False)
    with pytest.raises(InputError) as caught:
        publish_module._ensure_fits([long_path], windows=True)
    assert caught.value.code == "VAULT_PATH_TOO_LONG"
    publish_module._ensure_fits([long_path], windows=False)  # POSIX: sem limite de 259
    monkeypatch.setattr(publish_module, "_long_paths_enabled", lambda: True)
    publish_module._ensure_fits([long_path], windows=True)
    publish_module._ensure_fits([Path("C:/curto/nota.md")], windows=True)


def test_a_filesystem_without_hardlinks_is_its_own_input_error(layout, tmp_path, monkeypatch):
    def unsupported(src, dst, **kwargs):
        raise OSError(errno.EPERM, "sem hardlink")

    monkeypatch.setattr(os, "link", unsupported)
    # No macOS o clone da Apple resolveria (test_vault_sem_hardlink.py): esta pasta não tem nenhum.
    monkeypatch.setattr(publish_module, "_clone", lambda *_: False)
    with pytest.raises(InputError) as caught:
        publish_document(layout, _note(), None)
    assert caught.value.code == "VAULT_FS_UNSUPPORTED" and caught.value.exit_code == 2
    note = _note(document=_document_with_image(), sha="b" * 64)
    with pytest.raises(InputError) as with_attachment:
        publish_document(layout, note, _staged(tmp_path))
    assert with_attachment.value.code == "VAULT_FS_UNSUPPORTED"


def test_an_oversized_existing_note_is_refused_without_being_read(layout, monkeypatch):
    publish_document(layout, _note(version="0.2.0"), None)
    before = _path(layout).read_bytes()
    monkeypatch.setattr(publish_module, "MAX_NOTE_BYTES", 100)
    with pytest.raises(InputError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "INPUT_TOO_LARGE" and _path(layout).read_bytes() == before


@pytest.mark.skipif(sys.platform == "win32", reason="modo POSIX")
def test_the_new_note_inherits_the_mode_of_the_old_one(layout):
    publish_document(layout, _note(version="0.2.0"), None)
    path = _path(layout)
    os.chmod(path, 0o640)
    publish_document(layout, _note(version="0.3.0"), None)
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_staged_attachment_problems_have_their_own_code(layout, tmp_path, monkeypatch):
    note = _note(document=_document_with_image())
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    cases = {
        "ausente": tmp_path / "vazio",
        "sha": _staged(tmp_path / "a", data=PNG + b"x"),
    }
    for staging in cases.values():
        with pytest.raises(VaultConflictError) as caught:
            publish_document(layout, note, staging)
        assert caught.value.code == "VAULT_ATTACHMENT_INVALID" and caught.value.exit_code == 7
    monkeypatch.setattr(publish_module, "MAX_ATTACHMENT_BYTES", 5)
    with pytest.raises(VaultConflictError) as too_big:
        publish_document(layout, note, _staged(tmp_path / "b"))
    assert too_big.value.code == "VAULT_ATTACHMENT_INVALID"
    assert list(_folder(layout).iterdir()) == []


def test_a_note_that_fails_to_publish_leaves_no_orphan_attachments(layout, tmp_path, monkeypatch):
    note = _note(document=_document_with_image())
    monkeypatch.setattr(os, "link", _real_link_with_winner(os.link))
    with pytest.raises(VaultConflictError):
        publish_document(layout, note, _staged(tmp_path))
    assert not (layout.root / "prometeu" / "anexos" / note.filename.removesuffix(".md")).exists()


def test_attachments_come_after_the_note_and_an_unchanged_note_restores_missing_ones(
    layout, tmp_path
):
    note = _note(document=_document_with_image())
    staging = _staged(tmp_path)
    publish_document(layout, note, staging)
    target = (
        layout.root / "prometeu" / "anexos" / note.filename.removesuffix(".md") / "figura-1.png"
    )
    target.unlink()
    outcome = publish_document(layout, _note(document=_document_with_image()), staging)
    assert outcome.status is PublishStatus.UNCHANGED and target.read_bytes() == PNG
    target.write_bytes(b"outra imagem")  # colisão continua sendo colisão
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(document=_document_with_image()), staging)
    assert caught.value.code == "VAULT_ID_COLLISION" and target.read_bytes() == b"outra imagem"


def test_windows_read_during_a_concurrent_replace_retries_then_locks(layout, monkeypatch):
    # No Windows, abrir a nota no instante em que outra publicação a troca dá PermissionError
    # (arquivo com exclusão pendente). A leitura recua e tenta de novo, como a troca; se o
    # arquivo continua preso, o erro é o código estável, nunca um PermissionError cru.
    publish_document(layout, _note(version="0.1.0"), None)
    original = publish_module._Pinned._open
    falhas = {"restantes": 2}

    def ocupado(self, name, flags, mode=0o644):
        if falhas["restantes"] > 0:
            falhas["restantes"] -= 1
            raise PermissionError(errno.EACCES, "exclusão pendente")
        return original(self, name, flags, mode)

    monkeypatch.setattr(publish_module, "_WINDOWS", True)
    monkeypatch.setattr(publish_module._Pinned, "_open", ocupado)
    monkeypatch.setattr(publish_module.time, "sleep", lambda _: None)
    assert publish_document(layout, _note(version="0.2.0"), None).status is PublishStatus.UPDATED

    falhas["restantes"] = 10_000
    with pytest.raises(VaultConflictError) as caught:
        publish_document(layout, _note(version="0.3.0"), None)
    assert caught.value.code == "VAULT_NOTE_LOCKED"
