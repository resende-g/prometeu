"""Ambiente do worker: variáveis do interpretador herdadas não entram."""

from __future__ import annotations

import os
from collections.abc import Iterable

# Mudam o que o interpretador carrega ou executa antes do código do worker.
_STRIPPED = frozenset(
    {"PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "PYTHONINSPECT", "PYTHONPATH"}
)


def worker_environment(pythonpath: Iterable[str] = ()) -> dict[str, str]:
    """Cópia de ``os.environ`` sem as variáveis do interpretador.

    ``PYTHONPATH`` herdado nunca passa; só as entradas explícitas de ``pythonpath``.
    """
    environment = {k: v for k, v in os.environ.items() if k.upper() not in _STRIPPED}
    entries = [entry for entry in pythonpath if entry]
    if entries:
        environment["PYTHONPATH"] = os.pathsep.join(entries)
    return environment
