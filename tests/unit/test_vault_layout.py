import os
import subprocess
import sys
import time

import pytest

from prometeu.document.contracts import InputError
from prometeu.vault import layout as modulo_layout
from prometeu.vault.layout import FOLDERS, VaultLayout, caminho_real


def test_ensure_creates_the_prometeu_tree_and_the_hidden_index_dir(tmp_path):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    for folder in FOLDERS:
        assert (tmp_path / "prometeu" / folder).is_dir()
    assert (tmp_path / ".prometeu").is_dir()
    assert FOLDERS == (
        "documentos",
        "normas",
        "julgados",
        "orgaos",
        "obras",
        "pessoas",
        "anexos",
        "_entrada",
        "notas",
    )


def test_ensure_is_idempotent_and_never_touches_the_rest_of_the_vault(tmp_path):
    (tmp_path / "minha-nota.md").write_text("meu", "utf-8")
    VaultLayout(tmp_path).ensure()
    VaultLayout(tmp_path).ensure()
    assert (tmp_path / "minha-nota.md").read_text("utf-8") == "meu"
    assert sorted(p.name for p in tmp_path.iterdir()) == [".prometeu", "minha-nota.md", "prometeu"]


def test_vault_root_must_exist(tmp_path):
    with pytest.raises(InputError) as caught:
        VaultLayout(tmp_path / "nao-existe").ensure()
    assert caught.value.code == "VAULT_NOT_FOUND"


@pytest.mark.parametrize(
    "name",
    [
        "../fora.md",
        "a/b.md",
        "/abs.md",
        "C:\\x.md",
        "C:x.md",
        "",
        "a\x00.md",
        "x.txt",
        ".md",
        "..md",
        "con.md",
        "NUL.md",
        "lpt1.md",
        "a.md ",
        "nota:fluxo.md",
        "a" * 300 + ".md",
    ],
)
def test_note_names_must_be_bare_markdown_filenames(tmp_path, name):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    with pytest.raises(InputError) as caught:
        layout.note_path("documentos", name)
    assert caught.value.code == "VAULT_PATH_OUTSIDE"


def test_unknown_folder_is_refused(tmp_path):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    with pytest.raises(InputError) as caught:
        layout.note_path("../outside", "a.md")
    assert caught.value.code == "VAULT_PATH_OUTSIDE"


def test_attachment_dir_and_entrada_path_follow_the_same_rules(tmp_path):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    assert layout.attachment_dir("livro-9b1d0000") == tmp_path / "prometeu/anexos/livro-9b1d0000"
    assert layout.entrada_path("a.pdf") == tmp_path / "prometeu/_entrada/a.pdf"
    for bad in ("..", "a/b", "", "CON"):
        with pytest.raises(InputError) as caught:
            layout.attachment_dir(bad)
        assert caught.value.code == "VAULT_PATH_OUTSIDE"
    with pytest.raises(InputError):
        layout.entrada_path("../x.pdf")


def test_note_path_is_inside_the_documents_folder(tmp_path):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    assert layout.note_path("documentos", "a.md") == tmp_path / "prometeu/documentos/a.md"


@pytest.mark.skipif(sys.platform == "win32", reason="symlink exige privilégio")
def test_symlinked_folder_escaping_the_vault_is_refused(tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    vault = tmp_path / "vault"
    (vault / "prometeu").mkdir(parents=True)
    (vault / "prometeu" / "documentos").symlink_to(outside, target_is_directory=True)
    layout = VaultLayout(vault)
    with pytest.raises(InputError) as caught:
        layout.note_path("documentos", "a.md")
    assert caught.value.code == "VAULT_PATH_OUTSIDE"


@pytest.mark.skipif(sys.platform == "win32", reason="symlink exige privilégio")
def test_symlinked_prometeu_root_and_symlinked_note_are_refused(tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "prometeu").symlink_to(outside, target_is_directory=True)
    with pytest.raises(InputError) as caught:
        VaultLayout(vault).ensure()
    assert caught.value.code == "VAULT_PATH_OUTSIDE"
    (vault / "prometeu").unlink()
    layout = VaultLayout(vault)
    layout.ensure()
    (outside / "alvo.md").write_text("x", "utf-8")
    (vault / "prometeu" / "documentos" / "a.md").symlink_to(outside / "alvo.md")
    with pytest.raises(InputError):
        layout.note_path("documentos", "a.md")


@pytest.mark.skipif(sys.platform != "win32", reason="junção é do Windows")
def test_junction_inside_the_vault_is_refused(tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    vault = tmp_path / "vault"
    (vault / "prometeu").mkdir(parents=True)
    link = vault / "prometeu" / "documentos"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=False)
    if made.returncode != 0:
        pytest.skip("não foi possível criar a junção")
    layout = VaultLayout(vault)
    with pytest.raises(InputError) as caught:
        layout.note_path("documentos", "a.md")
    assert caught.value.code == "VAULT_PATH_OUTSIDE"
    with pytest.raises(InputError):
        layout.ensure()


@pytest.mark.parametrize(
    "name",
    [
        "COM¹.md",
        "com².md",
        "LPT³.md",
        "CONOUT$.md",
        "conin$.md",
        "CLOCK$.md",
        "CON .md",
        "nul.x.md",
    ],
)
def test_more_windows_reserved_names_are_refused(tmp_path, name):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    with pytest.raises(InputError) as caught:
        layout.note_path("documentos", name)
    assert caught.value.code == "VAULT_PATH_OUTSIDE"


def test_a_folder_in_place_of_the_note_is_refused(tmp_path):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    (tmp_path / "prometeu" / "documentos" / "nota.md").mkdir()
    with pytest.raises(InputError) as caught:
        layout.note_path("documentos", "nota.md")
    assert caught.value.code == "VAULT_PATH_OUTSIDE"


def _orphan(folder, name, age_seconds):
    path = folder / name
    path.write_bytes(b"x")
    stamp = time.time() - age_seconds
    os.utime(path, (stamp, stamp))
    return path


def test_ensure_sweeps_old_orphan_temporaries_and_nothing_else(tmp_path):
    layout = VaultLayout(tmp_path)
    layout.ensure()
    documents = tmp_path / "prometeu" / "documentos"
    attachments = tmp_path / "prometeu" / "anexos" / "nota-12345678"
    attachments.mkdir()
    index = tmp_path / ".prometeu"
    old = [
        _orphan(documents, ".nota.md.0123456789ab.tmp", 7200),
        _orphan(attachments, ".figura.png.0123456789ab.tmp", 7200),
        _orphan(index, ".nota.md.fedcba987654.tmp", 7200),
    ]
    keep = [
        _orphan(documents, ".nota.md.0123456789ab.tmp".replace("nota", "nova"), 60),  # recente
        _orphan(documents, ".meu-rascunho.tmp", 7200),  # não é do Prometeu
        _orphan(documents, "nota.tmp", 7200),
        _orphan(documents, "nota.md", 7200),
    ]
    layout.ensure()
    assert not any(path.exists() for path in old)
    assert all(path.exists() for path in keep)


def _sem_ler_as_pastas_de_cima(monkeypatch):
    """Como o iOS numa pasta emprestada: abrir pode, ``lstat`` das pastas de cima não."""

    def negar(self, strict=False):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(modulo_layout.Path, "resolve", negar)


@pytest.mark.skipif(sys.platform != "darwin", reason="F_GETPATH só existe nos sistemas da Apple")
def test_the_real_path_comes_from_the_open_file_when_ios_denies_the_parents(tmp_path, monkeypatch):
    real = tmp_path.resolve() / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    _sem_ler_as_pastas_de_cima(monkeypatch)
    assert caminho_real(tmp_path / "real") == real
    with pytest.raises(OSError):
        caminho_real(tmp_path / "link")
    layout = VaultLayout(tmp_path)
    layout.ensure()
    assert layout.directory("prometeu", "normas") == tmp_path / "prometeu" / "normas"


@pytest.mark.skipif(sys.platform in ("darwin", "ios"), reason="ali há o F_GETPATH")
def test_the_real_path_is_refused_when_the_parents_cannot_be_read(tmp_path, monkeypatch):
    _sem_ler_as_pastas_de_cima(monkeypatch)
    with pytest.raises(PermissionError):
        caminho_real(tmp_path)
