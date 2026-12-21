"""Subcomando ``prometeu assuntos sugerir``: rascunho de áreas a partir do próprio vault.

Só lê o índice. O rascunho vai para a saída; com ``--escrever``, também para
``.prometeu/assuntos.sugeridos.toml``. O ``assuntos.toml`` em uso nunca é tocado.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from prometeu.application.sugerir_assuntos import sugerir_do_vault
from prometeu.document.contracts import PrometeuError

Escape = Callable[[str], str]


def registrar(subcomandos: Any) -> None:
    parser = subcomandos.add_parser("assuntos", help="Áreas de assunto usadas para organizar.")
    acoes = parser.add_subparsers(dest="assuntos_command", required=True)
    sugerir = acoes.add_parser(
        "sugerir",
        help="Propor áreas a partir das tags, pastas e normas do vault (só lê o índice).",
    )
    sugerir.add_argument("--vault", type=Path, required=True, help="Pasta do vault (já indexado)")
    sugerir.add_argument(
        "--escrever",
        action="store_true",
        help="grava também em .prometeu/assuntos.sugeridos.toml (nunca no assuntos.toml)",
    )


def executar(args: argparse.Namespace, escape: Escape) -> int:
    try:
        texto, destino = sugerir_do_vault(args.vault, escrever=args.escrever)
    except PrometeuError as erro:
        print(escape(f"erro: {erro.code}: {erro}"), file=sys.stderr)
        if erro.code == "INDEX_MISSING":
            print("Rode antes: prometeu index --vault <vault>", file=sys.stderr)
        return erro.exit_code
    for linha in texto.splitlines():  # escape por linha: o \n é controle e seria escapado
        print(escape(linha))
    if destino is not None:
        print(escape(f"# Rascunho gravado em {destino}"), file=sys.stderr)
        print("# Revise e renomeie para assuntos.toml para usar.", file=sys.stderr)
    return 0
