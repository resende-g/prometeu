"""Processos filhos sem janela de terminal.

O aplicativo do Windows roda em ``pythonw.exe``, que não tem console. Um programa de console
aberto por ele (``claude.cmd``, ``codex.cmd``, ``python.exe``) ganharia um console novo, e o
Windows mostraria uma janela preta por chamada. ``SEM_JANELA`` cria esse console escondido, e os
processos que o filho abrir o herdam. Fora do Windows vale zero e não muda nada.
"""

import subprocess
from typing import Final

__all__ = ["SEM_JANELA"]

SEM_JANELA: Final[int] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
