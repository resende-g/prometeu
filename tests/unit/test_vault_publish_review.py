"""Achados da revisão independente da F13b: o frontmatter do usuário nunca trava nem
duplica, e a troca por rename durante a publicação não apaga o que o usuário gravou."""

import os

import pytest
from tests.unit.test_vault_publish import _note, _path

from prometeu.document.contracts import VaultConflictError
from prometeu.vault import publish as publish_module
from prometeu.vault.layout import VaultLayout
from prometeu.vault.publish import publish_document


@pytest.fixture
def layout(tmp_path):
    value = VaultLayout(tmp_path)
    value.ensure()
    return value


def _publish(vault_layout, version="0.2.0", force=False):
    return publish_document(vault_layout, _note(version=version), None, force=force)


def _with_user_lines(vault_layout, extra: str):
    """Publica, acrescenta ``extra`` ao fim do frontmatter e um texto do usuário."""
    _publish(vault_layout, "0.1.0")
    path = _path(vault_layout)
    text = path.read_bytes().decode("utf-8")
    close = text.index("\n---\n", 4)
    path.write_bytes((text[: close + 1] + extra + text[close + 1 :] + "\nMeu texto\n").encode())
    return path


@pytest.mark.parametrize(
    "extra",
    ["\n", "# comentario\n", "  # recuado\n", "# um\n\nnota: x\n"],
    ids=["branco", "comentario", "comentario-recuado", "comentario-e-chave"],
)
@pytest.mark.parametrize("force", [False, True])
def test_neutral_line_after_a_generated_key_does_not_lock_the_note(layout, extra, force):
    path = _with_user_lines(layout, extra)
    _publish(layout, "0.3.0", force)
    out = path.read_bytes().decode("utf-8")
    assert "0.3.0" in out and "Meu texto" in out
    for line in extra.splitlines():
        if line.strip():
            assert line in out
    _publish(layout, "0.4.0")  # e continua publicável
    assert "0.4.0" in path.read_bytes().decode("utf-8")


def test_quoted_tags_key_is_not_duplicated(layout):
    path = _with_user_lines(layout, "")
    text = path.read_bytes().decode("utf-8")
    assert text.count("\ntags: []\n") == 1
    path.write_bytes(text.replace("\ntags: []\n", '\n"tags": [a]\n').encode())
    _publish(layout, "0.3.0")
    header = path.read_bytes().decode("utf-8").split("\n---\n", 1)[0]
    assert header.count("tags") == 1
    assert '"tags": [a]' in header


@pytest.mark.parametrize("extra", ['"titulo": x\n', "'id': y\n"])
def test_quoted_generated_key_is_refused_without_loss(layout, extra):
    path = _with_user_lines(layout, extra)
    before = path.read_bytes()
    with pytest.raises(VaultConflictError):
        _publish(layout, "0.3.0")
    assert path.read_bytes() == before


def test_rename_save_during_publication_is_not_lost(layout, monkeypatch):
    path = _with_user_lines(layout, "")
    original = publish_module._Pinned.write_temporary
    saved = []

    def editor_saves_by_rename(self, base, *args, **kwargs):
        result = original(self, base, *args, **kwargs)
        if not saved and base == path.name:
            saved.append(True)
            partial = path.with_name("editor.tmp")
            partial.write_bytes(path.read_bytes() + b"\nGRAVADO NO MEIO\n")
            os.replace(partial, path)
        return result

    monkeypatch.setattr(publish_module._Pinned, "write_temporary", editor_saves_by_rename)
    _publish(layout, "0.3.0")
    out = path.read_bytes().decode("utf-8")
    assert "GRAVADO NO MEIO" in out and "0.3.0" in out
