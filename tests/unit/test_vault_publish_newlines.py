"""Nota regravada com CRLF ou BOM (git autocrlf, OneDrive, outro editor) não trava: a parte
gerada é lida em LF e sem BOM, a seção do usuário fica byte a byte, e a versão original vai
para o backup antes de qualquer reescrita."""

import pytest
from tests.unit.test_vault_publish import _note, _path

from prometeu.document.contracts import VaultConflictError
from prometeu.markdown.exporter import SENTINEL
from prometeu.vault.layout import VaultLayout
from prometeu.vault.publish import PublishStatus, publish_document

BOM = b"\xef\xbb\xbf"
CONVERSIONS = {
    "crlf": lambda data: data.replace(b"\n", b"\r\n"),
    "bom": lambda data: BOM + data,
    "crlf-bom": lambda data: BOM + data.replace(b"\n", b"\r\n"),
}


@pytest.fixture
def layout(tmp_path):
    value = VaultLayout(tmp_path)
    value.ensure()
    return value


def _publish(vault_layout, version="0.2.0", force=False):
    return publish_document(vault_layout, _note(version=version), None, force=force)


def _converted_note(vault_layout, conversion: str, user_text: str = "\nMeu texto\n") -> bytes:
    _publish(vault_layout, "0.1.0")
    path = _path(vault_layout)
    data = CONVERSIONS[conversion](path.read_bytes() + user_text.encode("utf-8"))
    path.write_bytes(data)
    return data


def _split(data: bytes) -> tuple[bytes, bytes]:
    """Parte gerada (até a linha da sentinela, com a quebra dela) e seção do usuário."""
    end = data.index(SENTINEL.encode()) + len(SENTINEL)
    end += 2 if data[end : end + 2] == b"\r\n" else 1
    return data[:end], data[end:]


def _backups(vault_layout):
    folder = vault_layout.root / ".prometeu" / "backup"
    return sorted(folder.iterdir()) if folder.exists() else []


@pytest.mark.parametrize("conversion", sorted(CONVERSIONS))
@pytest.mark.parametrize("force", [False, True])
def test_converted_note_is_republished_in_lf_with_a_backup(layout, conversion, force):
    original = _converted_note(layout, conversion)
    outcome = _publish(layout, "0.3.0", force)
    out = _path(layout).read_bytes()
    assert outcome.status is PublishStatus.UPDATED
    generated, user = _split(out)
    assert b"\r" not in generated and not out.startswith(BOM) and b"0.3.0" in generated
    assert user == _split(original)[1]  # a seção do usuário fica byte a byte
    (saved,) = _backups(layout)
    assert saved.read_bytes() == original  # o original, byte a byte
    assert outcome.backup is not None


@pytest.mark.parametrize("conversion", sorted(CONVERSIONS))
def test_converted_note_with_same_version_is_left_untouched(layout, conversion):
    _publish(layout, "0.1.0")
    path = _path(layout)
    original = CONVERSIONS[conversion](path.read_bytes())
    path.write_bytes(original)
    outcome = _publish(layout, "0.1.0")
    assert outcome.status is PublishStatus.UNCHANGED
    assert path.read_bytes() == original and not _backups(layout)


def test_converted_note_edited_in_the_generated_part_still_needs_force(layout):
    original = _converted_note(layout, "crlf")
    path = _path(layout)
    edited = original.replace(b"Fim.", b"Fim editado.", 1)
    assert edited != original
    path.write_bytes(edited)
    with pytest.raises(VaultConflictError) as caught:
        _publish(layout, "0.3.0")
    assert caught.value.code == "VAULT_NOTE_EDITED"
    assert path.read_bytes() == edited
    _publish(layout, "0.3.0", force=True)
    assert b"\r" not in _split(path.read_bytes())[0]
    (saved,) = _backups(layout)
    assert saved.read_bytes() == edited


def test_crlf_only_in_the_frontmatter_is_normalized_and_user_crlf_is_kept(layout):
    _publish(layout, "0.1.0")
    path = _path(layout)
    generated, _ = _split(path.read_bytes())
    original = generated.replace(b"\n", b"\r\n") + b"\r\nlinha minha\r\n"
    path.write_bytes(original)
    _publish(layout, "0.3.0")
    out = path.read_bytes()
    assert b"\r" not in _split(out)[0] and _split(out)[1] == b"\r\nlinha minha\r\n"


def test_after_normalizing_the_note_is_stable(layout):
    _converted_note(layout, "crlf-bom")
    _publish(layout, "0.3.0")
    assert _publish(layout, "0.3.0").status is PublishStatus.UNCHANGED
    assert len(_backups(layout)) == 1
