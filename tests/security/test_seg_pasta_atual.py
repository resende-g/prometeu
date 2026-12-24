"""Os processos que o Prometeu inicia não carregam código da pasta em que são abertos."""

import subprocess
from pathlib import Path

import pytest

from prometeu.application.conectar_ia import comando_mcp
from prometeu.web.upload import LeitorEmSubprocesso

_RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture
def intruso(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Entra numa pasta com módulos de nome comum; devolve o arquivo que eles criam se rodarem."""
    pasta, marca = tmp_path / "projeto", tmp_path / "rodou"
    pasta.mkdir()
    for modulo in ("argparse", "json", "prometeu"):
        (pasta / f"{modulo}.py").write_text(f"open({str(marca)!r}, 'w').close()\n", "utf-8")
    monkeypatch.chdir(pasta)
    monkeypatch.setenv("PYTHONPATH", str(_RAIZ / "src"))
    return marca


def test_o_servidor_mcp_registrado_ignora_a_pasta_do_cliente(tmp_path: Path, intruso: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    fim = subprocess.run(
        comando_mcp(vault), input=b"", capture_output=True, timeout=60, check=False
    )
    assert not intruso.exists(), fim.stderr.decode(errors="replace")


def test_a_leitura_de_documentos_ignora_a_pasta_atual(tmp_path: Path, intruso: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "prometeu" / "_entrada").mkdir(parents=True)
    resultado = LeitorEmSubprocesso()(vault, "ausente.pdf")
    assert not intruso.exists()
    assert resultado["codigo"] == "INPUT_UNAVAILABLE"  # o filho rodou o código do Prometeu


def test_o_comando_do_windows_ignora_a_pasta_atual() -> None:
    texto = (_RAIZ / "apps" / "windows" / "prometeu.cmd").read_text("utf-8")
    comandos = [x for x in texto.splitlines() if "python.exe" in x]
    assert comandos == ['"%~dp0python\\python.exe" -P -m prometeu %*']
