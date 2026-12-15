"""``index --watch``: laço da stdlib em volta do indexador (arquitetura, seção 5, ``--watch``).

Repete as passadas a cada ``intervalo_s`` (1 a 60 s, padrão 2 s). A trava do índice é pega e
solta **dentro de cada passada** (``indexar_vault``): entre uma passada e outra ela está livre
para um ``index`` manual, para o ``mcp serve`` e para a ingestão. Ocupada numa passada →
``PassadaWatch.bloqueada`` e o laço segue na próxima.

Um arquivo novo ou alterado só é processado quando ``(mtime_ns, tamanho)`` fica **igual em duas
varreduras seguidas** (outro programa pode estar escrevendo nele). A primeira passada é uma
indexação normal e completa. Se nada mudou desde uma passada que terminou sem adiados, as
varreduras (baratas: só ``stat``) bastam e o indexador nem é chamado.

A varredura, o indexador, o relógio (``dormir``) e a condição de parada são injetáveis: os
testes não dormem de verdade. ``KeyboardInterrupt`` (Ctrl+C) sobe para o chamador: a
transação por arquivo em curso é desfeita (``ROLLBACK``), e o índice fica no estado do último
arquivo gravado por inteiro.
"""

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from prometeu.document.contracts import GraphIndexError
from prometeu.graph.indexer import Assinatura, ResultadoIndexacao, indexar_vault, varrer_vault

INTERVALO_MINIMO_S: Final = 1.0
INTERVALO_PADRAO_S: Final = 2.0
INTERVALO_MAXIMO_S: Final = 60.0


class _Indexar(Protocol):
    def __call__(
        self, vault: Path, /, *, somente: Mapping[str, Assinatura] | None = None
    ) -> ResultadoIndexacao: ...


@dataclass(frozen=True, slots=True)
class PassadaWatch:
    """O que uma passada fez: ``resultado`` é ``None`` se nada rodou (vault parado ou trava)."""

    numero: int
    resultado: ResultadoIndexacao | None
    bloqueada: bool = False


def _varrer_padrao(vault: Path) -> Mapping[str, Assinatura]:
    return varrer_vault(vault).arquivos


def _validar_intervalo(intervalo_s: float) -> None:
    if not (math.isfinite(intervalo_s) and INTERVALO_MINIMO_S <= intervalo_s <= INTERVALO_MAXIMO_S):
        raise ValueError(
            f"O intervalo do --watch deve estar entre {INTERVALO_MINIMO_S:g} e "
            f"{INTERVALO_MAXIMO_S:g} segundos."
        )


def observar(
    vault: Path,
    *,
    intervalo_s: float = INTERVALO_PADRAO_S,
    varrer: Callable[[Path], Mapping[str, Assinatura]] = _varrer_padrao,
    indexar: _Indexar = indexar_vault,
    dormir: Callable[[float], None] = time.sleep,
    parar: Callable[[], bool] = lambda: False,
    max_passadas: int | None = None,
    ao_passar: Callable[[PassadaWatch], None] | None = None,
) -> int:
    """Roda o laço até ``parar()`` ou ``max_passadas``; devolve quantas passadas fez.

    Erros do índice que não sejam ``INDEX_LOCKED`` (corrompido, sem FTS5...) param o laço: o
    chamador decide (a CLI sai com 8).
    """
    _validar_intervalo(intervalo_s)
    anterior: Mapping[str, Assinatura] | None = None  # varredura da passada anterior
    completa: Mapping[str, Assinatura] | None = None  # varredura de uma passada sem adiados
    numero = 0
    while max_passadas is None or numero < max_passadas:
        if numero:
            dormir(intervalo_s)
        if parar():  # depois da pausa: um pedido feito durante ela vale na hora
            break
        atual = dict(varrer(vault))
        numero += 1
        resultado: ResultadoIndexacao | None = None
        bloqueada = False
        if completa is None or atual != completa:
            somente = (
                None
                if anterior is None
                else {c: a for c, a in atual.items() if anterior.get(c) == a}
            )
            try:
                resultado = indexar(vault, somente=somente)
            except GraphIndexError as erro:
                if erro.code != "INDEX_LOCKED":
                    raise
                bloqueada = True
            completa = atual if resultado is not None and resultado.adiados == 0 else None
        anterior = atual
        if ao_passar is not None:
            ao_passar(PassadaWatch(numero, resultado, bloqueada))
    return numero
