"""Cursor opaco das consultas paginadas do grafo (arquitetura 3.4; ameaça T20).

``base64url(JSON canônico)`` sem preenchimento, de no máximo ``MAX_CURSOR_BYTES`` (512)
caracteres, com os campos ``{v, consulta, geracao, chave}``:

- ``v``: versão do formato (hoje 1);
- ``consulta``: SHA-256 dos parâmetros normalizados da consulta (sem ``limite`` nem ``cursor``);
  um cursor só serve para a consulta que o emitiu;
- ``geracao``: ``meta.geracao`` quando o cursor nasceu; se o índice mudou, o cursor é
  obsoleto (``QUERY_CURSOR_STALE``) e o cliente refaz a consulta;
- ``chave``: a última chave de ordenação entregue (paginação por chave, nunca ``OFFSET``).

Não há HMAC: o cursor não dá acesso a nada além da própria consulta e é validado campo a
campo. Nenhuma mensagem de erro repete o texto do cursor recebido.
"""

import base64
import binascii
import hashlib
import json
import re
import unicodedata
from typing import Any, Final

from prometeu.document.contracts import InputError
from prometeu.graph.limites import MAX_CURSOR_BYTES

VERSAO_CURSOR: Final = 1
_CAMPOS: Final = frozenset({"v", "consulta", "geracao", "chave"})
_ALFABETO: Final = re.compile(r"[A-Za-z0-9_-]+")
_CONSULTA: Final = re.compile(r"[A-Za-z0-9]{1,128}")
_MAX_CHAVE: Final = 300
_MENSAGEM_INVALIDO: Final = "O cursor de paginação é inválido; refaça a consulta sem cursor."
_MENSAGEM_OUTRA_CONSULTA: Final = (
    "O cursor pertence a outra consulta; use o cursor devolvido pela mesma consulta."
)
_MENSAGEM_OBSOLETO: Final = "O índice mudou desde que o cursor foi emitido; refaça a consulta."


def _invalido() -> InputError:
    return InputError("QUERY_CURSOR_INVALID", _MENSAGEM_INVALIDO)


def hash_consulta(tipo: str, /, **parametros: Any) -> str:
    """SHA-256 (hex) dos parâmetros normalizados de uma consulta, vinculando o cursor a ela.

    ``tipo`` é o nome da consulta (``buscar``...). Os valores devem ser serializáveis em JSON
    (listas já ordenadas, ``None``, texto, inteiros); a ordem dos nomes não importa.
    """
    canonico = json.dumps(
        {"consulta": tipo, "parametros": parametros},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _chave_valida(chave: str) -> bool:
    return len(chave) <= _MAX_CHAVE and not any(
        unicodedata.category(caractere).startswith("C") for caractere in chave
    )


def _geracao_valida(geracao: object) -> bool:
    return isinstance(geracao, int) and not isinstance(geracao, bool) and geracao >= 0


def codificar_cursor(*, consulta_sha256: str, geracao: int, chave: str) -> str:
    """Monta o cursor. Recusa (``ValueError``: é bug de quem chama) campos fora do formato."""
    if not _CONSULTA.fullmatch(consulta_sha256):
        raise ValueError("O hash da consulta do cursor é inválido.")
    if not _geracao_valida(geracao):
        raise ValueError("A geração do cursor deve ser um inteiro não negativo.")
    if not _chave_valida(chave):
        raise ValueError("A chave do cursor é inválida.")
    dados = {"v": VERSAO_CURSOR, "consulta": consulta_sha256, "geracao": geracao, "chave": chave}
    bruto = json.dumps(dados, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    cursor = base64.urlsafe_b64encode(bruto.encode("utf-8")).decode("ascii").rstrip("=")
    if len(cursor) > MAX_CURSOR_BYTES:
        raise ValueError("O cursor passa do teto de bytes.")
    return cursor


def _sem_chaves_repetidas(pares: list[tuple[str, Any]]) -> dict[str, Any]:
    objeto = dict(pares)
    if len(objeto) != len(pares):
        raise ValueError("chave repetida")
    return objeto


def _recusar_constante(_: str) -> Any:
    raise ValueError("constante JSON não permitida")


def _decodificar_json(cursor: str) -> dict[str, Any]:
    if (
        not isinstance(cursor, str)
        or not cursor
        or len(cursor) > MAX_CURSOR_BYTES
        or not _ALFABETO.fullmatch(cursor)
    ):
        raise _invalido()
    preenchimento = "=" * (-len(cursor) % 4)
    try:
        bruto = base64.urlsafe_b64decode(cursor + preenchimento)
        # dois textos diferentes não podem decodificar para o mesmo cursor (bits sobrando)
        if base64.urlsafe_b64encode(bruto).decode("ascii").rstrip("=") != cursor:
            raise _invalido()
        dados = json.loads(
            bruto.decode("utf-8"),
            object_pairs_hook=_sem_chaves_repetidas,
            parse_constant=_recusar_constante,
        )
    except (binascii.Error, ValueError, RecursionError):  # UnicodeDecodeError é ValueError
        raise _invalido() from None
    if not isinstance(dados, dict):
        raise _invalido()
    return dados


def decodificar_cursor(cursor: str, consulta_sha256: str, *, geracao_atual: int) -> dict[str, Any]:
    """Valida o cursor campo a campo e devolve ``{v, consulta, geracao, chave}``.

    - formato, tamanho, campos ou tipos errados → ``QUERY_CURSOR_INVALID``;
    - cursor de outra consulta → ``QUERY_CURSOR_INVALID``;
    - geração diferente da atual → ``QUERY_CURSOR_STALE`` (só depois de a consulta bater).
    """
    dados = _decodificar_json(cursor)
    versao, consulta, geracao, chave = (dados.get(c) for c in ("v", "consulta", "geracao", "chave"))
    if (
        set(dados) != _CAMPOS
        or isinstance(versao, bool)
        or versao != VERSAO_CURSOR
        or not isinstance(consulta, str)
        or not _CONSULTA.fullmatch(consulta)
        or not _geracao_valida(geracao)
        or not isinstance(chave, str)
        or not _chave_valida(chave)
    ):
        raise _invalido()
    if consulta != consulta_sha256:
        raise InputError("QUERY_CURSOR_INVALID", _MENSAGEM_OUTRA_CONSULTA)
    if geracao != geracao_atual:
        raise InputError("QUERY_CURSOR_STALE", _MENSAGEM_OBSOLETO)
    return dados
