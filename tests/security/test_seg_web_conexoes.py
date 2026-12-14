"""Testes de segurança T23: esgotar o servidor web local.

Vetores: cabeçalhos lentos (slowloris), muitas conexões, ``Transfer-Encoding`` +
``Content-Length``, cabeçalho gigante. Mitigação (arquitetura): prazo de leitura desde o aceite
(10 s para cabeçalhos, 30 s para corpo), no máx. 100 linhas e 16 KiB de cabeçalho, no máx. 8
conexões simultâneas, ``Transfer-Encoding`` recusado (411/400) e enquadramento ambíguo
recusado (400).

Para os testes não esperarem 10 s, o construtor aceita prazos pequenos. Nomes a confirmar na
I5: ``ServidorWeb(porta=0, vault=..., prazo_cabecalho=0.5, prazo_corpo=0.5, max_conexoes=8)``
(os padrões são 10 s, 30 s e 8). Todos os testes usam HTTP real em socket cru e terminam em
poucos segundos; sempre fecham os sockets e confirmam que o servidor segue atendendo.
"""

import socket
import time
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import enviar_bruto, requisitar, servidor_web, status_de

_PRAZO = 0.5
_FOLGA_S = 2.0  # margem para o fechamento ser notado (agendamento, Windows)


def _abrir(servidor: Any) -> socket.socket:
    return socket.create_connection((servidor.host, servidor.porta), timeout=5)


def _cabecalho_inicial(servidor: Any, metodo: str = "GET", caminho: str = "/api/config") -> bytes:
    return (
        f"{metodo} {caminho} HTTP/1.1\r\nHost: {servidor.host}:{servidor.porta}\r\n"
        f"X-Prometeu-Token: {servidor.token}\r\n"
    ).encode()


def _esperar_fechamento(sock: socket.socket, limite_s: float, gotejar: bytes = b"") -> float:
    """Segundos até o servidor fechar a conexão (EOF/reset); ``gotejar`` é enviado aos poucos."""
    sock.settimeout(0.05)
    inicio = time.monotonic()
    while time.monotonic() - inicio < limite_s:
        if gotejar:
            try:
                sock.send(gotejar)
            except OSError:
                return time.monotonic() - inicio  # o servidor já fechou
        try:
            if sock.recv(4096) == b"":
                return time.monotonic() - inicio
        except TimeoutError:
            pass
        except OSError:
            return time.monotonic() - inicio
        time.sleep(0.05)
    pytest.fail(f"a conexão continuou aberta depois de {limite_s} s")


def _servidor_segue_atendendo(servidor: Any) -> None:
    assert requisitar(servidor, "GET", "/api/config", prazo_s=5).status == 200


class TestSlowloris:
    """Prazo de leitura desde o aceite: conexão lenta ou muda é fechada."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 prazo de cabeçalho contra slowloris")
    def test_cabecalhos_enviados_a_conta_gotas_fecham_no_prazo(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path, prazo_cabecalho=_PRAZO) as servidor:
            with _abrir(servidor) as sock:
                sock.sendall(_cabecalho_inicial(servidor))  # sem o CRLF final: nunca termina
                duracao = _esperar_fechamento(sock, _PRAZO + _FOLGA_S, gotejar=b"X")
            _servidor_segue_atendendo(servidor)

        assert duracao < _PRAZO + _FOLGA_S

    @pytest.mark.xfail(strict=True, reason="gate I: I5 prazo de cabeçalho contra conexão muda")
    def test_conexao_aberta_sem_enviar_nada_fecha_no_prazo(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path, prazo_cabecalho=_PRAZO) as servidor:
            with _abrir(servidor) as sock:
                duracao = _esperar_fechamento(sock, _PRAZO + _FOLGA_S)
            _servidor_segue_atendendo(servidor)

        assert duracao < _PRAZO + _FOLGA_S

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I7 prazo de corpo contra upload lento")
    def test_corpo_enviado_a_conta_gotas_fecha_no_prazo_do_corpo(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path, prazo_cabecalho=5.0, prazo_corpo=_PRAZO) as servidor:
            with _abrir(servidor) as sock:
                sock.sendall(
                    _cabecalho_inicial(servidor, "POST", "/api/upload")
                    + b"Content-Type: application/octet-stream\r\nX-Prometeu-Nome: a.pdf\r\n"
                    + b"Content-Length: 1000\r\n\r\n"
                )
                duracao = _esperar_fechamento(sock, _PRAZO + _FOLGA_S, gotejar=b"%")
            _servidor_segue_atendendo(servidor)

        assert duracao < _PRAZO + _FOLGA_S


class TestCabecalhoGrande:
    """Teto de linhas e de bytes de cabeçalho: 431 ou 400, nunca atendido nem travado."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 cabeçalho acima de 16 KiB é recusado")
    @pytest.mark.parametrize(
        "extras",
        [
            [f"X-Grande: {'a' * (17 * 1024)}"],
            [f"X-Enorme: {'a' * (1024 * 1024)}"],
            [f"X-Linha-{i}: {'b' * 512}" for i in range(40)],  # 20 KiB em 40 linhas
        ],
        ids=["uma_linha_17KiB", "uma_linha_1MiB", "40_linhas_20KiB"],
    )
    def test_cabecalho_acima_de_16_kib_e_431_ou_400(
        self, tmp_path: Path, extras: list[str]
    ) -> None:
        with servidor_web(tmp_path) as servidor:
            pedido = _cabecalho_inicial(servidor) + "\r\n".join([*extras, "", ""]).encode()
            resposta = enviar_bruto(servidor, pedido, prazo_s=3)
            _servidor_segue_atendendo(servidor)

        assert status_de(resposta) in (400, 431)

    @pytest.mark.xfail(strict=True, reason="gate I: I5 mais de 100 linhas de cabeçalho")
    def test_mais_de_100_linhas_de_cabecalho_e_431_ou_400(self, tmp_path: Path) -> None:
        extras = [f"X-N{i}: v" for i in range(150)]
        with servidor_web(tmp_path) as servidor:
            pedido = _cabecalho_inicial(servidor) + "\r\n".join([*extras, "", ""]).encode()
            resposta = enviar_bruto(servidor, pedido, prazo_s=3)
            _servidor_segue_atendendo(servidor)

        assert status_de(resposta) in (400, 431)

    @pytest.mark.xfail(strict=True, reason="gate I: I5 cabeçalho dentro do teto continua válido")
    def test_cabecalho_dentro_do_teto_e_atendido(self, tmp_path: Path) -> None:
        extras = [f"X-N{i}: {'v' * 60}" for i in range(50)]  # ~3,5 KiB em 50 linhas
        with servidor_web(tmp_path) as servidor:
            pedido = _cabecalho_inicial(servidor) + "\r\n".join([*extras, "", ""]).encode()
            resposta = enviar_bruto(servidor, pedido, prazo_s=3)

        assert status_de(resposta) == 200

    @pytest.mark.xfail(strict=True, reason="gate I: I5 linha de requisição gigante")
    def test_linha_de_requisicao_gigante_e_recusada(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            pedido = (
                f"GET /{'a' * 70_000} HTTP/1.1\r\nHost: {servidor.host}:{servidor.porta}\r\n\r\n"
            )
            resposta = enviar_bruto(servidor, pedido.encode(), prazo_s=3)
            _servidor_segue_atendendo(servidor)

        assert status_de(resposta) in (400, 414, 431)


class TestEnquadramentoAmbiguoEmGet:
    @pytest.mark.xfail(strict=True, reason="gate I: I5 Transfer-Encoding recusado em qualquer rota")
    @pytest.mark.parametrize(
        ("extras", "esperado"),
        [
            (["Transfer-Encoding: chunked"], (400, 411)),
            (["Transfer-Encoding: chunked", "Content-Length: 5"], (400,)),
            (["Content-Length: 5", "Content-Length: 7"], (400,)),
        ],
        ids=["TE", "TE+CL", "CL_duplicado"],
    )
    def test_get_com_transfer_encoding_ou_content_length_ambiguo(
        self, tmp_path: Path, extras: list[str], esperado: tuple[int, ...]
    ) -> None:
        with servidor_web(tmp_path) as servidor:
            pedido = _cabecalho_inicial(servidor) + "\r\n".join([*extras, "", ""]).encode()
            resposta = enviar_bruto(servidor, pedido + b"hello", prazo_s=3)
            _servidor_segue_atendendo(servidor)

        assert status_de(resposta) in esperado


class TestMuitasConexoes:
    """No máx. 8 conexões simultâneas; as ociosas expiram e a requisição válida é atendida."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 limite de 8 conexões simultâneas")
    def test_nona_requisicao_valida_e_atendida_depois_que_as_ociosas_expiram(
        self, tmp_path: Path
    ) -> None:
        ociosas: list[socket.socket] = []
        with servidor_web(tmp_path, prazo_cabecalho=_PRAZO, max_conexoes=8) as servidor:
            try:
                for _ in range(8):  # ocupam todas as vagas, cada uma com cabeçalho incompleto
                    sock = _abrir(servidor)
                    sock.sendall(_cabecalho_inicial(servidor))
                    ociosas.append(sock)
                inicio = time.monotonic()
                resposta = requisitar(servidor, "GET", "/api/config", prazo_s=10)
                espera = time.monotonic() - inicio
                fechadas = [_esperar_fechamento(s, _FOLGA_S) for s in ociosas]
            finally:
                for sock in ociosas:
                    sock.close()

        assert resposta.status == 200
        assert espera < _PRAZO + _FOLGA_S + 3  # esperou uma vaga, não ficou travada
        assert len(fechadas) == 8  # todas as ociosas foram fechadas pelo servidor

    @pytest.mark.xfail(strict=True, reason="gate I: I5 mais de 8 conexões não derrubam o servidor")
    def test_doze_conexoes_ociosas_expiram_e_o_servidor_volta_ao_normal(
        self, tmp_path: Path
    ) -> None:
        ociosas: list[socket.socket] = []
        with servidor_web(tmp_path, prazo_cabecalho=_PRAZO, max_conexoes=8) as servidor:
            try:
                ociosas = [_abrir(servidor) for _ in range(12)]  # acima do limite de 8
                time.sleep(_PRAZO + 1.0)  # todas expiram
                resposta = requisitar(servidor, "GET", "/api/config", prazo_s=5)
            finally:
                for sock in ociosas:
                    sock.close()

        assert resposta.status == 200
