"""Markdown que chega pronto vira nota com os mesmos bytes, sem repetir nem sobrescrever."""

from pathlib import Path

import pytest

from prometeu.application.notas_recebidas import (
    e_markdown,
    receber_da_entrada,
    receber_markdown,
)
from prometeu.document.contracts import InputError
from prometeu.graph.limites import MAX_NOTA_BYTES

NOTA = b"---\ntags: [lgpd]\n---\n\n# Consentimento\r\n\nVer [[Lei 13.709]].\n"


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    (tmp_path / "prometeu" / "_entrada").mkdir(parents=True)
    return tmp_path


@pytest.mark.parametrize(
    ("nome", "sim"),
    [
        ("Nota.md", True),
        ("NOTA.MD", True),
        ("nota.markdown", True),
        ("nota.txt", False),
        ("nota.md.exe", False),
        ("md", False),
        (".md", False),
    ],
)
def test_markdown_e_reconhecido_pela_extensao(nome: str, sim: bool) -> None:
    assert e_markdown(nome) is sim


@pytest.mark.parametrize("dados", [NOTA, b"\xef\xbb\xbf# Com BOM\r\n", b""])
def test_os_bytes_entram_como_vieram(vault: Path, dados: bytes) -> None:
    caminho = receber_markdown(vault, "Consentimento.md", dados)
    assert caminho == "prometeu/notas/Consentimento.md"
    assert (vault / caminho).read_bytes() == dados


def test_a_outra_extensao_vira_md(vault: Path) -> None:
    assert receber_markdown(vault, "v1.2.markdown", NOTA) == "prometeu/notas/v1.2.md"


def test_repetido_nao_duplica_e_diferente_ganha_numero(vault: Path) -> None:
    assert receber_markdown(vault, "A.md", b"um\n") == "prometeu/notas/A.md"
    assert receber_markdown(vault, "A.md", b"um\n") == "prometeu/notas/A.md"
    assert receber_markdown(vault, "A.md", b"dois\n") == "prometeu/notas/A 2.md"
    assert receber_markdown(vault, "A.md", b"dois\n") == "prometeu/notas/A 2.md"
    pasta = vault / "prometeu" / "notas"
    assert {p.name: p.read_bytes() for p in pasta.iterdir()} == {
        "A.md": b"um\n",
        "A 2.md": b"dois\n",
    }


@pytest.mark.parametrize(
    ("dados", "codigo"),
    [
        ("# Ação".encode("cp1252"), "INPUT_FORMAT_UNKNOWN"),
        ("# Ação".encode("utf-16"), "INPUT_FORMAT_UNKNOWN"),
        (b"MZ\x00\x00", "INPUT_FORMAT_UNKNOWN"),
        (b"a" * (MAX_NOTA_BYTES + 1), "INPUT_TOO_LARGE"),
    ],
    ids=["cp1252", "utf16", "binario", "grande"],
)
def test_o_que_nao_e_texto_utf8_ou_passa_do_limite_nao_e_gravado(
    vault: Path, dados: bytes, codigo: str
) -> None:
    with pytest.raises(InputError) as erro:
        receber_markdown(vault, "A.md", dados)
    assert erro.value.code == codigo
    assert not (vault / "prometeu" / "notas").exists()


def test_da_pasta_de_entrada_o_original_fica(vault: Path) -> None:
    original = vault / "prometeu" / "_entrada" / "A.md"
    original.write_bytes(NOTA)
    caminho = receber_da_entrada(vault, "A.md")
    assert (vault / caminho).read_bytes() == original.read_bytes() == NOTA


def test_arquivo_grande_da_entrada_e_recusado_sem_gravar(vault: Path) -> None:
    original = vault / "prometeu" / "_entrada" / "A.md"
    original.write_bytes(b"a" * (MAX_NOTA_BYTES + 1))
    with pytest.raises(InputError) as erro:
        receber_da_entrada(vault, "A.md")
    assert erro.value.code == "INPUT_TOO_LARGE"
    assert not (vault / "prometeu" / "notas").exists()
