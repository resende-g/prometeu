"""O worker não pode carregar módulos plantados no cwd ou em ``PYTHONPATH``."""

import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from prometeu.document.contracts import ConversionLimits, WorkerRequest

ROOT = Path(__file__).resolve().parents[2]


def _supervisor():
    if sys.platform == "win32":
        from prometeu.supervision.windows import WindowsSupervisor

        return WindowsSupervisor(extra_pythonpath=(str(ROOT),))
    from prometeu.supervision.posix import PosixSupervisor

    return PosixSupervisor(extra_pythonpath=(str(ROOT),))


@pytest.mark.parametrize("planted", ["json", "subprocess"])
def test_worker_does_not_import_modules_planted_in_cwd_or_pythonpath(
    tmp_path, monkeypatch, planted
):
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    marker = tmp_path / "marker"
    (shadow / f"{planted}.py").write_text(
        f"open({str(marker)!r}, 'w').write('importado')\n", encoding="utf-8"
    )
    monkeypatch.chdir(shadow)
    monkeypatch.setenv("PYTHONPATH", str(shadow))
    limits = ConversionLimits(timeout_seconds=30)
    request = WorkerRequest(
        module="tests.support.hostile_worker",
        body={"mode": "noop", "limits": asdict(limits)},
        error_prefix="TEST",
    )
    response = _supervisor().run(request, limits)
    assert response.body["ok"] is True
    assert not marker.exists()


@pytest.mark.parametrize("name", ["PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "PYTHONINSPECT"])
def test_worker_environment_drops_interpreter_variables(monkeypatch, name):
    from prometeu.supervision._environment import worker_environment

    monkeypatch.setenv(name, "x")
    monkeypatch.setenv("PYTHONPATH", "y")
    environment = worker_environment()
    assert name not in environment and "PYTHONPATH" not in environment
    assert worker_environment(("a", "b"))["PYTHONPATH"].split(
        ";" if sys.platform == "win32" else ":"
    ) == [
        "a",
        "b",
    ]
