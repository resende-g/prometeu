"""No Windows o aplicativo roda sem console (``pythonw.exe``): todo programa de console que ele
inicia sem ``CREATE_NO_WINDOW`` abre uma janela de cmd na frente da pessoa."""

import ast
import subprocess
from pathlib import Path

import pytest

from prometeu.application import conectar_ia
from prometeu.application.processo import SEM_JANELA

RAIZ = Path(__file__).resolve().parents[2] / "src" / "prometeu"
_INICIAM = {"run", "Popen", "call", "check_call", "check_output"}


def _chamadas(arquivo: Path) -> list[ast.Call]:
    return [
        no
        for no in ast.walk(ast.parse(arquivo.read_text("utf-8")))
        if isinstance(no, ast.Call)
        and isinstance(no.func, ast.Attribute)
        and no.func.attr in _INICIAM
        and isinstance(no.func.value, ast.Name)
        and no.func.value.id == "subprocess"
    ]


def test_todo_processo_filho_decide_a_janela() -> None:
    total = 0
    for arquivo in sorted(RAIZ.rglob("*.py")):
        if arquivo.name == "posix.py":  # nunca roda no Windows
            continue
        for chamada in _chamadas(arquivo):
            total += 1
            opcoes = {k.arg for k in chamada.keywords}
            onde = f"{arquivo.relative_to(RAIZ)}:{chamada.lineno}"
            assert opcoes & {"creationflags", None}, f"{onde} abriria uma janela de cmd"
    assert total >= 3


def test_consulta_as_ias_sem_janela(monkeypatch: pytest.MonkeyPatch) -> None:
    vistas: list[object] = []

    def falso(comando: list[str], **opcoes: object) -> subprocess.CompletedProcess[bytes]:
        vistas.append(opcoes.get("creationflags"))
        return subprocess.CompletedProcess(comando, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", falso)
    conectar_ia._executar_padrao(["claude", "mcp", "get", "prometeu"])
    assert vistas == [SEM_JANELA]
    assert getattr(subprocess, "CREATE_NO_WINDOW", 0) == SEM_JANELA
