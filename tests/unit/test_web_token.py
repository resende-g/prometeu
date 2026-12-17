"""Token do servidor web (I5): 32 bytes aleatórios, só em memória, comparação em tempo constante."""

import string

from prometeu.web.token import comparar_token, gerar_token


def test_token_tem_43_caracteres_base64url_e_nao_repete() -> None:
    tokens = {gerar_token() for _ in range(50)}
    assert len(tokens) == 50
    assert {len(t) for t in tokens} == {43}  # 32 bytes em base64url sem padding
    alfabeto = set(string.ascii_letters + string.digits + "-_")
    assert all(set(t) <= alfabeto for t in tokens)


def test_comparar_token_aceita_so_o_igual() -> None:
    esperado = gerar_token()
    assert comparar_token(esperado, esperado) is True
    assert comparar_token(esperado[:-1] + "x", esperado) is False
    assert comparar_token("", esperado) is False
    assert comparar_token(None, esperado) is False


def test_comparar_token_com_texto_nao_ascii_nao_levanta() -> None:
    assert comparar_token("t\xf6k\xe9n", "token-esperado") is False
    assert comparar_token("\ud800", "token-esperado") is False  # substituto solto
