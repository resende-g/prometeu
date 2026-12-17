"""Servidor web local (I5): bind, token, cabeçalhos de segurança e estáticos por tabela fixa."""

import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import requisitar, servidor_web  # noqa: E402

from prometeu.web.server import construir_url_inicial  # noqa: E402


def test_bind_127_0_0_1_token(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        assert servidor.host == "127.0.0.1"
        assert servidor.porta > 0
        assert len(servidor.token) == 43
        sem_token = requisitar(servidor, "GET", "/api/config", token=False)
        com_token = requisitar(servidor, "GET", "/api/config")
        estatico = requisitar(servidor, "GET", "/", token=False)
        # a porta aberta é só a de loopback: o endereço de escuta não é curinga
        assert servidor.endereco_escuta() == ("127.0.0.1", servidor.porta)

    assert sem_token.status == 401
    assert sem_token.json()["codigo"] == "WEB_TOKEN_INVALID"
    assert com_token.status == 200
    assert estatico.status == 200


def test_csp_estrita(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        resposta = requisitar(servidor, "GET", "/", token=False)

    csp = resposta.cabecalhos["content-security-policy"]
    for diretiva in (
        "default-src 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
        "form-action 'none'",
    ):
        assert diretiva in csp.split("; ")
    assert "unsafe" not in csp
    assert "*" not in csp


def test_url_inicial_leva_o_token_no_fragmento() -> None:
    assert construir_url_inicial("127.0.0.1", 8080, "abc") == "http://127.0.0.1:8080/#t=abc"


def test_porta_ocupada_nao_e_compartilhada(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        outro = socket.socket()
        try:
            try:
                outro.bind(("127.0.0.1", servidor.porta))
            except OSError:
                recusado = True
            else:
                recusado = False
        finally:
            outro.close()
    assert recusado


def test_parar_libera_a_porta(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        porta = servidor.porta
    with socket.socket() as teste:
        teste.bind(("127.0.0.1", porta))
