import hashlib
import os
import subprocess
import sys

import pytest

from prometeu.conversion import attachments
from prometeu.conversion.attachments import store_attachment
from prometeu.document.contracts import ExtractionError

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _store(directory, data=PNG, extension=".png"):
    return store_attachment(directory, data, extension, error_code="EPUB_MALFORMED")


def test_name_is_the_sha256_plus_the_extension(tmp_path):
    name, digest = _store(tmp_path / "anexos")
    assert digest == hashlib.sha256(PNG).hexdigest()
    assert name == f"{digest}.png"
    assert (tmp_path / "anexos" / name).read_bytes() == PNG
    assert [p.name for p in (tmp_path / "anexos").iterdir()] == [name]


def test_same_content_twice_leaves_a_single_file(tmp_path):
    first = _store(tmp_path / "anexos")
    second = _store(tmp_path / "anexos")
    assert first == second
    assert len(list((tmp_path / "anexos").iterdir())) == 1


def test_extension_outside_the_closed_list_is_refused(tmp_path):
    with pytest.raises(ValueError):
        _store(tmp_path / "anexos", extension=".svg")
    with pytest.raises(ValueError):
        _store(tmp_path / "anexos", extension="/../x.png")


def test_stale_temporary_does_not_block_the_next_run(tmp_path):
    directory = tmp_path / "anexos"
    directory.mkdir()
    (directory / ".deadbeef.tmp").write_bytes(b"resto de uma execucao interrompida")
    name, _ = _store(directory)
    assert (directory / name).read_bytes() == PNG


def test_failed_write_removes_its_temporary_and_the_next_run_succeeds(tmp_path, monkeypatch):
    directory = tmp_path / "anexos"

    def boom(_fd):
        raise OSError("disco cheio simulado")

    monkeypatch.setattr(os, "fsync", boom)
    with pytest.raises(ExtractionError) as caught:
        _store(directory)
    assert caught.value.code == "EPUB_MALFORMED"
    assert list(directory.iterdir()) == []
    monkeypatch.undo()
    name, _ = _store(directory)
    assert (directory / name).read_bytes() == PNG


def test_existing_target_with_other_content_is_a_conflict(tmp_path):
    directory = tmp_path / "anexos"
    name, _ = _store(directory)
    (directory / name).write_bytes(b"adulterado")
    with pytest.raises(ExtractionError) as caught:
        _store(directory)
    assert caught.value.code == "EPUB_MALFORMED"
    assert [p.name for p in directory.iterdir()] == [name]


def test_existing_target_that_is_a_symlink_is_refused(tmp_path):
    directory = tmp_path / "anexos"
    directory.mkdir()
    outside = tmp_path / "fora.png"
    outside.write_bytes(PNG)  # mesmo conteúdo: o symlink é recusado mesmo assim
    target = directory / f"{hashlib.sha256(PNG).hexdigest()}.png"
    try:
        target.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlink indisponível neste sistema")
    with pytest.raises(ExtractionError) as caught:
        _store(directory)
    assert caught.value.code == "EPUB_MALFORMED"


def test_existing_target_that_is_a_directory_is_refused(tmp_path):
    directory = tmp_path / "anexos"
    (directory / f"{hashlib.sha256(PNG).hexdigest()}.png").mkdir(parents=True)
    with pytest.raises(ExtractionError) as caught:
        _store(directory)
    assert caught.value.code == "EPUB_MALFORMED"


def test_existing_target_larger_than_the_ceiling_is_not_read(tmp_path, monkeypatch):
    directory = tmp_path / "anexos"
    name, _ = _store(directory)
    monkeypatch.setattr(attachments, "_MAX_EXISTING_BYTES", 4)
    with pytest.raises(ExtractionError):
        _store(directory)


def test_attachments_dir_that_is_a_symlink_is_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "anexos"
    try:
        link.symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink indisponível neste sistema")
    with pytest.raises(ExtractionError) as caught:
        _store(link)
    assert caught.value.code == "EPUB_MALFORMED"
    assert list(real.iterdir()) == []


def test_attachments_dir_that_is_a_file_is_refused(tmp_path):
    (tmp_path / "anexos").write_bytes(b"x")
    with pytest.raises(ExtractionError) as caught:
        _store(tmp_path / "anexos")
    assert caught.value.code == "EPUB_MALFORMED"


def test_error_code_is_the_one_given_by_the_caller(tmp_path):
    (tmp_path / "anexos").write_bytes(b"x")
    with pytest.raises(ExtractionError) as caught:
        store_attachment(tmp_path / "anexos", PNG, ".png", error_code="DOCX_MALFORMED")
    assert caught.value.code == "DOCX_MALFORMED"


def test_preexisting_hardlink_with_other_content_is_a_conflict(tmp_path):
    directory = tmp_path / "anexos"
    directory.mkdir()
    outside = tmp_path / "fora.bin"
    outside.write_bytes(b"1" * len(PNG))  # mesmo tamanho, outro conteúdo
    target = directory / f"{hashlib.sha256(PNG).hexdigest()}.png"
    try:
        os.link(outside, target)
    except (OSError, NotImplementedError):
        pytest.skip("hardlink indisponível neste sistema")
    with pytest.raises(ExtractionError) as caught:
        _store(directory)
    assert caught.value.code == "EPUB_MALFORMED"
    assert outside.read_bytes() == b"1" * len(PNG)
    assert sorted(p.name for p in directory.iterdir()) == [target.name]


@pytest.mark.skipif(sys.platform != "win32", reason="junction só existe no Windows")
def test_attachments_dir_that_is_a_junction_is_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "anexos"
    done = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(real)], capture_output=True, check=False
    )
    if done.returncode != 0 or not link.exists():
        pytest.skip("junction indisponível (sem privilégio)")
    if not hasattr(os.path, "isjunction"):
        pytest.skip("os.path.isjunction exige Python 3.12+")
    with pytest.raises(ExtractionError) as caught:
        _store(link)
    assert caught.value.code == "EPUB_MALFORMED"
    assert list(real.iterdir()) == []
