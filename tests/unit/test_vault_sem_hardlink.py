"""Pasta que não aceita hardlink (a de outro aplicativo no iPhone): publica por clone da Apple."""

import errno
import os
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from prometeu.document.contracts import InputError
from prometeu.vault import publish
from prometeu.vault.escritas import NotasEscritas
from prometeu.vault.layout import VaultLayout

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="o Windows segue outro caminho")


def _clone_de_mentira(origem: int, nome: str, destino: int, novo: str) -> bool:
    """O contrato do ``clonefileat`` onde ele não existe: cópia que falha se o destino existe."""
    escrita = os.open(novo, os.O_WRONLY | os.O_CREAT | os.O_EXCL, dir_fd=destino)
    with (
        os.fdopen(escrita, "wb") as saida,
        os.fdopen(os.open(nome, os.O_RDONLY, dir_fd=origem), "rb") as entrada,
    ):
        shutil.copyfileobj(entrada, saida)
    return True


@pytest.fixture(params=[errno.EPERM, errno.ENOTSUP], ids=["EPERM", "ENOTSUP"])
def sem_hardlink(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    def recusar(*_: Any, **__: Any) -> None:
        raise OSError(request.param, "sem hardlink")

    monkeypatch.setattr(os, "link", recusar)
    if sys.platform != "darwin":  # no macOS roda o clone de verdade
        monkeypatch.setattr(publish, "_clone", _clone_de_mentira)


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    VaultLayout(tmp_path).ensure()
    return tmp_path


@pytest.mark.usefixtures("sem_hardlink")
def test_cria_sem_cair_em_cima_salva_e_move(vault: Path) -> None:
    notas = NotasEscritas(vault, max_bytes=1000)
    primeira = notas.criar("", "Ideia", b"um\n")
    segunda = notas.criar("", "Ideia", b"dois\n")
    assert (primeira.caminho, segunda.caminho) == (
        "prometeu/notas/Ideia.md",
        "prometeu/notas/Ideia 2.md",
    )
    movida = notas.salvar(primeira.caminho, primeira.versao, b"tres\n", pasta="Sub", titulo="Outra")
    assert (vault / movida.caminho).read_bytes() == b"tres\n"
    assert not (vault / primeira.caminho).exists()
    assert (vault / segunda.caminho).read_bytes() == b"dois\n"
    assert not [p for p in vault.rglob("*.tmp")]


@pytest.mark.usefixtures("sem_hardlink")
def test_atualiza_nota_de_entidade(vault: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    (vault / "a.md").write_text("# A\n\nArt. 7º da Lei 13.709/2018.\n", "utf-8")
    indexar_vault(vault)
    norma = next(p for p in (vault / "prometeu" / "normas").iterdir() if "art" not in p.name)
    antes = norma.read_text("utf-8")
    (vault / "b.md").write_text("# B\n\nArt. 9º da Lei 13.709/2018.\n", "utf-8")
    indexar_vault(vault)
    depois = norma.read_text("utf-8")
    assert depois.count("[[") > antes.count("[[")
    assert not [p for p in vault.rglob("*.tmp")]


def test_sem_hardlink_e_sem_clone_explica(vault: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def recusar(*_: Any, **__: Any) -> None:
        raise OSError(errno.EPERM, "sem hardlink")

    monkeypatch.setattr(os, "link", recusar)
    monkeypatch.setattr(publish, "_clone", lambda *_: False)
    with pytest.raises(InputError) as erro:
        NotasEscritas(vault, max_bytes=1000).criar("", "Ideia", b"um\n")
    assert erro.value.code == "VAULT_FS_UNSUPPORTED"
