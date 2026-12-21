"""Subcomando ``prometeu organizar``: notas soltas em ``documentos/`` → pasta do assunto.

Sem ``--aplicar`` só mostra o plano. Cada linha vem do nome da nota e do assunto (nunca do
texto do documento) e passa pelo ``escape`` da CLI.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from prometeu.application.organizar import EstadoMovimento, organizar
from prometeu.document.contracts import PrometeuError

Escape = Callable[[str], str]


def registrar(subcomandos: Any) -> None:
    parser = subcomandos.add_parser(
        "organizar",
        help="Levar as notas de prometeu/documentos/ para subpastas por assunto.",
    )
    parser.add_argument("--vault", type=Path, required=True, help="Pasta do vault (já existente)")
    parser.add_argument(
        "--aplicar", action="store_true", help="move de fato; sem a opção, só mostra o plano"
    )


def executar(args: argparse.Namespace, escape: Escape) -> int:
    try:
        movimentos, aviso = organizar(args.vault, aplicar=args.aplicar)
    except PrometeuError as erro:
        print(escape(f"erro: {erro.code}: {erro}"), file=sys.stderr)
        return erro.exit_code
    if aviso is not None:
        print(escape(f"aviso: {aviso.code}: {aviso.message}"))
    if not movimentos:
        print(
            "Nada a organizar: nenhuma nota solta em prometeu/documentos/ tem assunto reconhecido."
        )
        return 0
    for m in movimentos:
        print(escape(f"{m.estado.upper()} {m.origem.as_posix()} -> {m.destino.as_posix()}"))
    if not args.aplicar:
        print(f"{len(movimentos)} nota(s) seriam movidas. Para mover: prometeu organizar --aplicar")
        print("Depois, `prometeu index` atualiza o índice com os caminhos novos.")
        return 0
    falhas = sum(m.estado is EstadoMovimento.FALHOU for m in movimentos)
    movidas = sum(m.estado is EstadoMovimento.MOVIDO for m in movimentos)
    print(
        f"{movidas} movida(s), {len(movimentos) - movidas - falhas} mantida(s), {falhas} falha(s)."
    )
    print("Rode `prometeu index` para o índice ver os caminhos novos.")
    return 1 if falhas else 0
