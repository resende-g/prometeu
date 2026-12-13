"""Supervisão de processos worker; só depende de ``prometeu.document``."""

from __future__ import annotations

import sys

from prometeu.document.contracts import ExtractionError, Supervisor
from prometeu.supervision.posix import PosixSupervisor
from prometeu.supervision.windows import WindowsSupervisor

__all__ = ["PosixSupervisor", "WindowsSupervisor", "select_supervisor"]

_UNAVAILABLE = (
    "Nenhum mecanismo de supervisão disponível; a ingestão recusa em vez de rodar sem limites."
)


def select_supervisor() -> Supervisor:
    """Supervisor da plataforma; nunca degrada para execução sem limites."""
    try:
        if sys.platform == "win32":
            return WindowsSupervisor()
        if sys.platform.startswith("linux") or sys.platform == "darwin":
            return PosixSupervisor()
    except (OSError, AttributeError):
        pass
    raise ExtractionError("SUPERVISION_UNAVAILABLE", _UNAVAILABLE)
