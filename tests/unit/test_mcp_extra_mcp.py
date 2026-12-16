import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_requirements_mcp_lock_existe() -> None:
    lock_path = RAIZ / "requirements-mcp.lock"
    assert lock_path.is_file(), "o extra [mcp] precisa de um lock travado por hash"

    lock = lock_path.read_text(encoding="utf-8")
    assert "uv pip compile pyproject.toml --extra mcp" in lock
    assert "--generate-hashes" in lock

    with (RAIZ / "pyproject.toml").open("rb") as arquivo:
        pyproject = tomllib.load(arquivo)
    extras = pyproject["project"]["optional-dependencies"]
    assert len(extras["mcp"]) == 1
    dependencia = extras["mcp"][0]
    assert re.fullmatch(r"mcp==[^<>=!~;\s]+", dependencia)

    entrada_mcp = re.search(r"(?m)^mcp==([^ \\\r\n]+)", lock)
    assert entrada_mcp is not None
    assert dependencia == f"mcp=={entrada_mcp.group(1)}"

    inicios = [
        indice
        for indice, linha in enumerate(lock.splitlines())
        if re.match(r"^[A-Za-z0-9_.-]+==", linha)
    ]
    assert inicios
    linhas = lock.splitlines()
    for posicao, inicio in enumerate(inicios):
        fim = inicios[posicao + 1] if posicao + 1 < len(inicios) else len(linhas)
        assert "--hash=sha256:" in "\n".join(linhas[inicio:fim]), linhas[inicio]

    linha_pywin32 = next((linha for linha in linhas if linha.startswith("pywin32==")), "")
    assert "sys_platform == 'win32'" in linha_pywin32

    codigo = """
import builtins
importar_original = builtins.__import__
def importar_sem_mcp(nome, *args, **kwargs):
    if nome == "mcp" or nome.startswith("mcp."):
        raise ModuleNotFoundError("SDK mcp indisponível neste teste")
    return importar_original(nome, *args, **kwargs)
builtins.__import__ = importar_sem_mcp
import prometeu
assert prometeu.__name__ == "prometeu"
"""
    ambiente = os.environ.copy()
    ambiente["PYTHONPATH"] = str(RAIZ / "src")
    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=RAIZ,
        env=ambiente,
        capture_output=True,
        text=True,
        check=False,
    )
    assert resultado.returncode == 0, resultado.stderr
