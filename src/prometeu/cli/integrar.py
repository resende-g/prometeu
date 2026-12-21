"""Subcomando ``prometeu integrar``: mostra o que há na máquina e instala as skills.

Sem ``--instalar-skills`` só lê: lista Obsidian, Claude Code, Claude Desktop, Hermes, Codex e
``~/.agents``, com o comando ou trecho para ligar o MCP do Prometeu em cada um. Com a opção,
copia as skills empacotadas (Prometeu e Obsidian) para os agentes encontrados.
"""

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from prometeu.application.integracao import (
    detectar,
    instalar_skills,
    skills_empacotadas,
)

Escape = Callable[[str], str]


def registrar(subcomandos: Any) -> None:
    parser = subcomandos.add_parser(
        "integrar",
        help="Ver Obsidian, Claude, Hermes e Codex desta máquina e ligar o Prometeu a eles.",
    )
    parser.add_argument("--vault", type=Path, help="Pasta do vault (para os comandos de MCP)")
    parser.add_argument(
        "--instalar-skills",
        action="store_true",
        help="copia as skills do Prometeu e do Obsidian para os agentes encontrados",
    )


def executar(args: argparse.Namespace, escape: Escape) -> int:
    vault = None if args.vault is None else args.vault.expanduser().resolve()
    sistemas = detectar(vault=vault)
    print("Sistemas nesta máquina:")
    for s in sistemas:
        marca = "encontrado" if s.encontrado else "não encontrado"
        print(escape(f"- {s.nome}: {marca}" + (f" ({s.evidencia})" if s.evidencia else "")))
        if s.encontrado:
            print(escape(f"    MCP: {s.mcp}"))
    nomes = ", ".join(skills_empacotadas())
    if not args.instalar_skills:
        print(escape(f"Skills disponíveis: {nomes}."))
        print("Para instalá-las nos agentes encontrados: prometeu integrar --instalar-skills")
        return 0
    resultados = instalar_skills(sistemas)
    if not resultados:
        print("Nenhum agente com pasta de skills foi encontrado; nada foi instalado.")
        return 0
    for r in resultados:
        print(escape(f"{r.estado.upper()} {r.sistema}: {r.skill} -> {r.destino}"))
    mantidas = sum(r.estado == "mantida" for r in resultados)
    if mantidas:
        print(f"{mantidas} skill(s) mantida(s): já existiam e não foram instaladas pelo Prometeu.")
    return 0
