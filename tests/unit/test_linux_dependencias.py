"""Dependências do aplicativo do Linux: travadas por versão e hash, separadas das de montagem."""

import re
import tomllib
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
APLICATIVO = RAIZ / "apps" / "linux" / "requirements-app.lock"
MONTAGEM = RAIZ / "apps" / "linux" / "requirements-montagem.lock"
WINDOWS = RAIZ / "apps" / "windows" / "requirements-app.lock"

Pacotes = dict[str, tuple[str, list[str]]]


def _ler(arquivo: Path) -> Pacotes:
    """``{nome: (versão, hashes)}``; uma linha fora do formato travado é erro."""
    texto = arquivo.read_text("utf-8").replace("\\\n", " ")
    pacotes: Pacotes = {}
    for linha in texto.splitlines():
        if not linha.strip() or linha.startswith("#"):
            continue
        achado = re.fullmatch(r"([a-z0-9-]+)==([\w.]+)((?:\s+--hash=sha256:[0-9a-f]{64})+)", linha)
        assert achado, f"{arquivo.name}: linha sem versão exata ou sem hash: {linha}"
        pacotes[achado[1]] = (achado[2], achado[3].split())
    return pacotes


@pytest.mark.parametrize("arquivo", [APLICATIVO, MONTAGEM], ids=lambda a: a.stem)
def test_todo_pacote_do_lock_tem_versao_e_hash(arquivo: Path) -> None:
    assert _ler(arquivo)


def test_pywebview_e_o_mesmo_nos_dois_sistemas() -> None:
    linux, windows = _ler(APLICATIVO), _ler(WINDOWS)
    for nome in ("pywebview", "bottle", "proxy-tools"):
        assert linux[nome] == windows[nome]


def test_ferramentas_de_montagem_nao_entram_no_lock_do_aplicativo() -> None:
    aplicativo = _ler(APLICATIVO).keys()
    assert aplicativo == {"pywebview", "bottle", "proxy-tools", "pygobject", "pycairo"}
    assert not aplicativo & _ler(MONTAGEM).keys()


def test_as_ferramentas_usam_as_versoes_que_o_projeto_ja_fixa() -> None:
    montagem = _ler(MONTAGEM)
    projeto = tomllib.loads((RAIZ / "pyproject.toml").read_text("utf-8"))
    assert projeto["build-system"]["requires"] == [f"setuptools=={montagem['setuptools'][0]}"]
    desenvolvimento = (RAIZ / "requirements-dev.lock").read_text("utf-8")
    assert f"\npackaging=={montagem['packaging'][0]} " in desenvolvimento


def test_pywebview_fora_do_pyproject() -> None:
    projeto = tomllib.loads((RAIZ / "pyproject.toml").read_text("utf-8"))["project"]
    listas = [projeto["dependencies"], *projeto["optional-dependencies"].values()]
    nomes = {re.split(r"[=<>\[; ]", item)[0].lower() for lista in listas for item in lista}
    assert not nomes & {"pywebview", "pygobject", "pycairo", "pythonnet"}
