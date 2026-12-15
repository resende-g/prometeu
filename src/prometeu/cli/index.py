"""Subcomando ``prometeu index``: apresentação e argumentos; o trabalho é do ``graph``.

Reaproveita ``graph.indexer.indexar_vault`` (uma passada) e ``graph.watch.observar`` (o laço do
``--watch``, que pega e solta a trava do índice por passada). Nada aqui importa ``mcp`` nem
``web``. Toda linha impressa vem de código, caminho relativo e contagens (``Diagnostic`` do
indexador não carrega texto de documento) e passa pelo ``escape`` da CLI.

Saída: 0 com ou sem avisos (e no Ctrl+C do ``--watch``); a do erro, se o índice falhar
(``GraphIndexError``, 8) ou o vault não existir (``InputError``, 2, como o ``ingest``).
"""

import argparse
import math
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from prometeu.document.contracts import Diagnostic, PrometeuError
from prometeu.graph.indexer import Assinatura, ResultadoIndexacao, indexar_vault
from prometeu.graph.watch import (
    INTERVALO_MAXIMO_S,
    INTERVALO_MINIMO_S,
    INTERVALO_PADRAO_S,
    PassadaWatch,
    observar,
)

Escape = Callable[[str], str]

_MENSAGEM_INTERVALO = (
    f"o intervalo deve ser um número entre {INTERVALO_MINIMO_S:g} e "
    f"{INTERVALO_MAXIMO_S:g} segundos."
)


def _intervalo(texto: str) -> float:
    """Tipo do ``--intervalo``: número finito de 1 a 60 segundos; senão erro de argumento."""
    try:
        valor = float(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(_MENSAGEM_INTERVALO) from None
    if not (math.isfinite(valor) and INTERVALO_MINIMO_S <= valor <= INTERVALO_MAXIMO_S):
        raise argparse.ArgumentTypeError(_MENSAGEM_INTERVALO)
    return valor


class _AjudaEmPortugues(argparse.HelpFormatter):
    """Troca o ``usage:`` do argparse por ``uso:`` (o resto da ajuda já é nosso)."""

    def add_usage(
        self,
        usage: str | None,
        actions: Iterable[argparse.Action],
        groups: Iterable[argparse._MutuallyExclusiveGroup],  # noqa: SLF001
        prefix: str | None = None,
    ) -> None:
        super().add_usage(usage, actions, groups, "uso: " if prefix is None else prefix)


def registrar(subcomandos: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Acrescenta ``index`` ao parser principal (ajuda toda em português)."""
    index = subcomandos.add_parser(
        "index",
        add_help=False,
        formatter_class=_AjudaEmPortugues,
        help="Indexar o vault (grafo de sinapses), sem rede.",
        description=(
            "Indexa as notas do vault em .prometeu/indice.sqlite e gera as notas de "
            "entidade. Sem --watch faz uma passada e termina."
        ),
    )
    index._optionals.title = "opções"  # noqa: SLF001 (o argparse não expõe o título do grupo)
    index.add_argument(
        "-h", "--help", action="help", default=argparse.SUPPRESS, help="mostra esta ajuda e sai"
    )
    index.add_argument("--vault", type=Path, required=True, help="Pasta do vault (já existente)")
    index.add_argument(
        "--rebuild",
        action="store_true",
        help="refaz o índice do zero (também repara um índice corrompido)",
    )
    index.add_argument(
        "--watch",
        action="store_true",
        help="fica observando o vault e reindexa o que mudar; Ctrl+C para parar",
    )
    index.add_argument(
        "--intervalo",
        type=_intervalo,
        default=None,
        metavar="SEGUNDOS",
        help=(
            f"com --watch: segundos entre as varreduras, de {INTERVALO_MINIMO_S:g} a "
            f"{INTERVALO_MAXIMO_S:g} (padrão: {INTERVALO_PADRAO_S:g})"
        ),
    )


def validar(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Combinações de opções que o argparse sozinho não recusa."""
    if args.intervalo is not None and not args.watch:
        parser.error("--intervalo só vale com --watch.")


def _linha_aviso(aviso: Diagnostic, escape: Escape) -> str:
    repeticoes = f" (x{aviso.count})" if aviso.count > 1 else ""
    return escape(f"aviso: {aviso.code}: {aviso.message}{repeticoes}")


def _resumo(resultado: ResultadoIndexacao) -> str:
    return (
        f"{resultado.novos} novo(s), {resultado.alterados} alterado(s), "
        f"{resultado.removidos} removido(s), {resultado.inalterados} inalterado(s), "
        f"{resultado.adiados} adiado(s), {len(resultado.avisos)} aviso(s)."
    )


def _houve_trabalho(resultado: ResultadoIndexacao) -> bool:
    return bool(
        resultado.novos
        or resultado.alterados
        or resultado.removidos
        or resultado.adiados
        or resultado.avisos
        or resultado.reconstruido
    )


def _imprimir_erro(erro: PrometeuError, escape: Escape) -> int:
    print(escape(f"erro: {erro.code}: {erro}"), file=sys.stderr)
    return erro.exit_code


def _uma_passada(args: argparse.Namespace, escape: Escape) -> int:
    resultado = indexar_vault(args.vault, reconstruir=args.rebuild)
    for aviso in resultado.avisos:
        print(_linha_aviso(aviso, escape))
    print(f"Indexação concluída: {_resumo(resultado)}")
    return 0


def _mostrar_passada(passada: PassadaWatch, escape: Escape) -> None:
    resultado = passada.resultado
    if passada.bloqueada:
        print(
            escape(
                "aviso: INDEX_LOCKED: Outro processo está indexando este vault; "
                "tentando de novo na próxima passada."
            ),
            flush=True,
        )
        return
    if resultado is None or (passada.numero > 1 and not _houve_trabalho(resultado)):
        return  # vault parado: nada a dizer
    for aviso in resultado.avisos:
        print(_linha_aviso(aviso, escape))
    print(f"Passada {passada.numero}: {_resumo(resultado)}", flush=True)


def _observando(args: argparse.Namespace, escape: Escape) -> int:
    intervalo = INTERVALO_PADRAO_S if args.intervalo is None else args.intervalo
    pendente = {"reconstruir": bool(args.rebuild)}

    def indexar(vault: Path, /, *, somente: Mapping[str, Assinatura] | None = None) -> Any:
        # A reconstrução pedida vale uma vez só: depois do primeiro sucesso, só incrementais.
        resultado = indexar_vault(vault, reconstruir=pendente["reconstruir"], somente=somente)
        pendente["reconstruir"] = False
        return resultado

    print(
        f"Observando o vault a cada {intervalo:g} s (Ctrl+C para parar).",
        flush=True,
    )
    try:
        observar(
            args.vault,
            intervalo_s=intervalo,
            indexar=indexar,
            ao_passar=lambda passada: _mostrar_passada(passada, escape),
        )
    except KeyboardInterrupt:
        print(
            "Interrompido: o índice está consistente até o último arquivo gravado.",
            flush=True,
        )
    return 0


def executar(args: argparse.Namespace, escape: Escape) -> int:
    """Roda ``prometeu index``; devolve o código de saída."""
    try:
        return _observando(args, escape) if args.watch else _uma_passada(args, escape)
    except PrometeuError as erro:  # índice: GraphIndexError (8); vault inexistente: InputError (2)
        return _imprimir_erro(erro, escape)
