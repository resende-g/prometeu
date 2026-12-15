"""Peças comuns das regras de extração (ids de trecho, evidência, teto de ocorrências).

Puro: sem E/S, sem rede e sem estado. Nada daqui lê ou devolve texto de documento em
mensagem; os avisos têm texto fixo, só o nome da regra e contagens.
"""

import unicodedata
from collections.abc import Mapping, Sequence
from typing import TypeVar

import prometeu
from prometeu.document.contracts import Diagnostic, Severity
from prometeu.graph.modelo import Evidencia, NotaLida

LIMITE = "INDEX_LIMIT"
_SINTETICA = "b-"  # âncora sintética (P3): o id do trecho não leva "^"
_T = TypeVar("_T")


def id_do_trecho(id_nota: str, ancora: str) -> str:
    """``<doc>#^p-0001`` (âncora da nota) ou ``<doc>#b-0007`` (sintética), arquitetura 4.2."""
    if ancora.startswith(_SINTETICA):
        return f"{id_nota}#{ancora}"
    return f"{id_nota}#^{ancora}"


def ids_dos_trechos(nota: NotaLida) -> Mapping[str, str]:
    """Âncora local → id do nó trecho."""
    return {trecho.ancora: id_do_trecho(nota.id, trecho.ancora) for trecho in nota.trechos}


def ordem_dos_trechos(nota: NotaLida) -> Mapping[str, int]:
    """Âncora local → posição do trecho na nota (a ordem do texto)."""
    return {trecho.ancora: posicao for posicao, trecho in enumerate(nota.trechos)}


def evidencia(
    nota: NotaLida, trecho: str, inicio: int, fim: int, regra: str, regra_versao: int
) -> Evidencia:
    return Evidencia(
        arquivo=nota.caminho,
        trecho=trecho,
        inicio=inicio,
        fim=fim,
        regra=regra,
        regra_versao=regra_versao,
        prometeu_versao=prometeu.__version__,
    )


def cortar(texto: str, maximo: int) -> str:
    """Corta em ``maximo`` caracteres, com reticência (o mesmo critério do parser)."""
    return texto if len(texto) <= maximo else texto[: maximo - 1] + "…"


def primeira_linha(texto: str) -> str:
    """Primeira linha não vazia, com tabulação trocada por espaço (título de nó trecho)."""
    return texto.lstrip().partition("\n")[0].replace("\t", " ").strip()


def nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def limitar(
    regra: str, itens: Sequence[_T], maximo: int
) -> tuple[tuple[_T, ...], tuple[Diagnostic, ...]]:
    """Mantém as primeiras ``maximo`` ocorrências; o corte vira ``INDEX_LIMIT`` (aviso).

    Extração parcial é sempre declarada: a mensagem é fixa (nome da regra e contagens),
    nunca texto de nota.
    """
    if len(itens) <= maximo:
        return tuple(itens), ()
    mensagem = f"A regra {regra} achou {len(itens)} ocorrências; mantidas as primeiras {maximo}."
    aviso = Diagnostic(LIMITE, mensagem, Severity.WARNING, count=len(itens) - maximo)
    return tuple(itens[:maximo]), (aviso,)
