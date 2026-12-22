"""Workflow ``release``: notas tiradas do CHANGELOG e publicação só à mão, pela main."""

import importlib.util
from pathlib import Path

import pytest

import prometeu

_RAIZ = Path(__file__).resolve().parents[2]
_SCRIPT = _RAIZ / ".github" / "scripts" / "notas_da_versao.py"
_spec = importlib.util.spec_from_file_location("notas_da_versao", _SCRIPT)
assert _spec is not None and _spec.loader is not None
notas_da_versao = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notas_da_versao)

_CHANGELOG = """# Changelog

## [0.3.10] — 2027-01-02
Outra.

## [0.3.1] — 2026-12-21 — Título

### Adicionado
- Uma coisa.

## [0.3.0] — 2026-12-17
- Antiga.
"""


def test_notas_sao_so_a_secao_da_versao() -> None:
    assert notas_da_versao.notas(_CHANGELOG, "0.3.1") == "### Adicionado\n- Uma coisa."
    assert notas_da_versao.notas(_CHANGELOG, "0.3.0") == "- Antiga."


@pytest.mark.parametrize("changelog", [_CHANGELOG, "## [9.9.9]\n\n## [0.3.0]\n- a\n"])
def test_versao_sem_notas_nao_e_publicada(changelog: str) -> None:
    with pytest.raises(SystemExit, match="9.9.9"):
        notas_da_versao.notas(changelog, "9.9.9")


def test_a_versao_atual_tem_notas() -> None:
    assert notas_da_versao.versao() == prometeu.__version__
    assert notas_da_versao.notas(
        (_RAIZ / "CHANGELOG.md").read_text(encoding="utf-8"), prometeu.__version__
    )


def test_release_so_a_mao_e_so_a_publicacao_escreve() -> None:
    texto = (_RAIZ / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "\non:\n  workflow_dispatch:\npermissions:\n  contents: read\n" in texto
    assert "github.ref != 'refs/heads/main'" in texto
    antes, publicar = texto.split("\n  publicar:\n")
    assert "contents: write" not in antes and "contents: write" in publicar
