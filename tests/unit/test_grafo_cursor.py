"""Cursor opaco das consultas do grafo (G12; arquitetura 3.4, ameaça T20).

Os casos de adulteração por campo estão em ``tests/security/test_seg_cursor.py``; aqui ficam o
formato, o vínculo com a consulta (``hash_consulta``) e a regra de que nenhuma mensagem de erro
repete o texto do cursor.
"""

import base64
import json

import pytest

from prometeu.document.contracts import InputError
from prometeu.graph.cursor import (
    codificar_cursor,
    decodificar_cursor,
    hash_consulta,
)
from prometeu.graph.limites import MAX_CURSOR_BYTES

_HASH = "a" * 64


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode("ascii").rstrip("=")


def _json(dados: object) -> str:
    return _b64(json.dumps(dados, separators=(",", ":")).encode("utf-8"))


def _codigo(cursor: str, consulta: str = _HASH, geracao: int = 3) -> str:
    with pytest.raises(InputError) as caught:
        decodificar_cursor(cursor, consulta, geracao_atual=geracao)
    return caught.value.code


def test_ida_e_volta_preserva_os_campos() -> None:
    cursor = codificar_cursor(consulta_sha256=_HASH, geracao=3, chave="12:doc-0000002a")

    dados = decodificar_cursor(cursor, _HASH, geracao_atual=3)

    assert dados == {"v": 1, "consulta": _HASH, "geracao": 3, "chave": "12:doc-0000002a"}


def test_codificacao_e_deterministica_e_nao_deixa_o_json_a_vista() -> None:
    um = codificar_cursor(consulta_sha256=_HASH, geracao=3, chave="x")
    dois = codificar_cursor(consulta_sha256=_HASH, geracao=3, chave="x")

    assert um == dois
    assert "consulta" not in um  # base64: o JSON não aparece em texto claro
    assert "=" not in um


def test_chave_com_unicode_e_aceita_na_ida_e_volta() -> None:
    cursor = codificar_cursor(consulta_sha256=_HASH, geracao=0, chave="ação-é")

    assert decodificar_cursor(cursor, _HASH, geracao_atual=0)["chave"] == "ação-é"


def test_codificar_recusa_cursor_acima_do_teto() -> None:
    with pytest.raises(ValueError, match="teto"):
        codificar_cursor(consulta_sha256=_HASH, geracao=1, chave="é" * 300)  # 2 bytes cada


def test_codificar_recusa_geracao_negativa_ou_bool() -> None:
    with pytest.raises(ValueError, match="geração"):
        codificar_cursor(consulta_sha256=_HASH, geracao=-1, chave="x")
    with pytest.raises(ValueError, match="geração"):
        codificar_cursor(consulta_sha256=_HASH, geracao=True, chave="x")


def test_teto_vale_sobre_os_caracteres_do_cursor_no_limite_exato() -> None:
    cursor = codificar_cursor(consulta_sha256=_HASH, geracao=1, chave="x" * 250)
    assert len(cursor) <= MAX_CURSOR_BYTES

    # um cursor de exatamente 512 caracteres vale; 513 não (mesmo sendo base64 válido)
    assert _codigo("A" * 513) == "QUERY_CURSOR_INVALID"


@pytest.mark.parametrize(
    "cursor",
    ["abc=", "ab+/", "ab cd", "ab\ncd", "é", "a" * 3 + "$"],
    ids=["padding", "alfabeto_comum", "espaco", "quebra", "nao_ascii", "cifrao"],
)
def test_alfabeto_fora_de_base64url_sem_padding_e_invalido(cursor: str) -> None:
    assert _codigo(cursor) == "QUERY_CURSOR_INVALID"


def test_base64_com_bits_sobrando_nao_canonico_e_invalido() -> None:
    # o último caractere carrega bits que o decodificador descarta quando o tamanho não é
    # múltiplo de 4: dois textos diferentes não podem decodificar para o mesmo cursor
    valido = next(
        c
        for n in range(1, 8)
        if len(c := codificar_cursor(consulta_sha256=_HASH, geracao=1, chave="x" * n)) % 4
    )
    preenchimento = "=" * (-len(valido) % 4)
    alfabeto = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    alterados = [
        valido[:-1] + c
        for c in alfabeto
        if c != valido[-1]
        and base64.urlsafe_b64decode(valido[:-1] + c + preenchimento)
        == base64.urlsafe_b64decode(valido + preenchimento)
    ]
    assert alterados  # o caso existe: há caracteres finais equivalentes para o decodificador
    for alterado in alterados:
        assert _codigo(alterado) == "QUERY_CURSOR_INVALID"


@pytest.mark.parametrize(
    "dados",
    [
        {"v": 1, "consulta": _HASH, "geracao": 3, "chave": "x", "extra": 1},
        {"v": 1, "consulta": _HASH, "geracao": 3},
        {"v": 0, "consulta": _HASH, "geracao": 3, "chave": "x"},
        {"v": True, "consulta": _HASH, "geracao": 3, "chave": "x"},
        {"v": 1, "consulta": 5, "geracao": 3, "chave": "x"},
        {"v": 1, "consulta": "", "geracao": 3, "chave": "x"},
        {"v": 1, "consulta": "a b", "geracao": 3, "chave": "x"},
        {"v": 1, "consulta": _HASH, "geracao": -1, "chave": "x"},
        {"v": 1, "consulta": _HASH, "geracao": 1.0, "chave": "x"},
        {"v": 1, "consulta": _HASH, "geracao": 3, "chave": "a\x00b"},
        {"v": 1, "consulta": _HASH, "geracao": 3, "chave": "a\u200bb"},
        {"v": 1, "consulta": _HASH, "geracao": 3, "chave": None},
    ],
    ids=[
        "campo_extra",
        "faltam_campos",
        "versao_0",
        "versao_bool",
        "consulta_numero",
        "consulta_vazia",
        "consulta_com_espaco",
        "geracao_negativa",
        "geracao_float",
        "chave_com_nul",
        "chave_com_formato_invisivel",
        "chave_nula",
    ],
)
def test_campos_invalidos_sao_QUERY_CURSOR_INVALID(dados: object) -> None:
    assert _codigo(_json(dados)) == "QUERY_CURSOR_INVALID"


@pytest.mark.parametrize(
    "bruto",
    [b'{"v":NaN}', b'{"v":1,"v":1}', b"[]", b'"texto"', b"1", b"null", b"{", b"\xff\xfe"],
    ids=["nan", "chave_repetida", "lista", "texto", "numero", "nulo", "truncado", "nao_utf8"],
)
def test_json_ilegivel_ou_nao_objeto_e_invalido(bruto: bytes) -> None:
    assert _codigo(_b64(bruto)) == "QUERY_CURSOR_INVALID"


def test_consulta_diferente_e_invalida_mesmo_com_geracao_antiga() -> None:
    cursor = codificar_cursor(consulta_sha256=_HASH, geracao=1, chave="x")

    assert _codigo(cursor, consulta="b" * 64, geracao=9) == "QUERY_CURSOR_INVALID"


@pytest.mark.parametrize("atual", [0, 2, 99])
def test_geracao_diferente_da_atual_e_obsoleta(atual: int) -> None:
    cursor = codificar_cursor(consulta_sha256=_HASH, geracao=1, chave="x")

    assert _codigo(cursor, geracao=atual) == "QUERY_CURSOR_STALE"


def test_mensagens_de_erro_nao_ecoam_o_cursor() -> None:
    segredo = "SEGREDO_DO_CURSOR_QUE_NAO_PODE_VAZAR"
    for cursor in (segredo, _b64(segredo.encode()), _json({"v": 1, "consulta": segredo})):
        with pytest.raises(InputError) as caught:
            decodificar_cursor(cursor, _HASH, geracao_atual=1)
        assert segredo not in str(caught.value)


def test_hash_consulta_e_estavel_e_sensivel_a_cada_parametro() -> None:
    base = hash_consulta("buscar", consulta="a", tipos=["norma"], tag=None)

    assert base == hash_consulta("buscar", tag=None, tipos=["norma"], consulta="a")
    assert len(base) == 64
    assert set(base) <= set("0123456789abcdef")
    assert base != hash_consulta("buscar", consulta="b", tipos=["norma"], tag=None)
    assert base != hash_consulta("buscar", consulta="a", tipos=["julgado"], tag=None)
    assert base != hash_consulta("buscar", consulta="a", tipos=["norma"], tag="x")
    assert base != hash_consulta("vizinhanca", consulta="a", tipos=["norma"], tag=None)


def test_hash_consulta_nao_confunde_fronteiras_entre_parametros() -> None:
    um = hash_consulta("buscar", consulta="ab", tag="c")
    dois = hash_consulta("buscar", consulta="a", tag="bc")

    assert um != dois
