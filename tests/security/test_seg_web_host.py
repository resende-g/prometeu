"""Testes de segurança T9: DNS rebinding.

Host exatamente 127.0.0.1:<porta> → senão 421.

Todos dependem do gate I (``prometeu.web``): import tardio, xfail estrito.
"""

from pathlib import Path

import pytest
from seg_apoio import requisitar, servidor_web


def _import_web_api():
    from prometeu.web.api import verificar_host, verificar_host_estatico

    return verificar_host, verificar_host_estatico


class TestWebHost:
    """Web (gate I): checagem de Host contra DNS rebinding."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 checagem Host exato 127.0.0.1:porta")
    def test_host_exato_127_0_0_1_porta_passa(self) -> None:
        verificar_host, _ = _import_web_api()
        # contrato: Host exato não lança e não devolve valor
        assert verificar_host("127.0.0.1:8080", 8080) is None

    @pytest.mark.xfail(strict=True, reason="gate I: I5 checagem Host exato 127.0.0.1:porta")
    def test_host_localhost_retorna_421(self) -> None:
        verificar_host, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_host("localhost:8080", 8080)
        assert caught.value.status == 421
        assert caught.value.codigo == "WEB_HOST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 checagem Host exato 127.0.0.1:porta")
    def test_host_outro_ip_retorna_421(self) -> None:
        verificar_host, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_host("192.168.1.1:8080", 8080)
        assert caught.value.status == 421
        assert caught.value.codigo == "WEB_HOST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 checagem Host exato 127.0.0.1:porta")
    def test_host_com_porta_errada_retorna_421(self) -> None:
        verificar_host, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_host("127.0.0.1:9999", 8080)
        assert caught.value.status == 421
        assert caught.value.codigo == "WEB_HOST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 checagem Host exato 127.0.0.1:porta")
    def test_host_sem_porta_retorna_421(self) -> None:
        verificar_host, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_host("127.0.0.1", 8080)
        assert caught.value.status == 421
        assert caught.value.codigo == "WEB_HOST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 checagem Host exato 127.0.0.1:porta")
    def test_host_com_dominio_retorna_421(self) -> None:
        verificar_host, _ = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_host("prometeu.local:8080", 8080)
        assert caught.value.status == 421
        assert caught.value.codigo == "WEB_HOST_INVALID"


class TestWebHostEstaticos:
    """Estáticos (/ e /assets/*) não exigem token, mas ainda checam Host."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 estáticos checam Host mas não token")
    def test_estaticos_sem_token_passa_se_host_correto(self) -> None:
        _, verificar_host_estatico = _import_web_api()
        # contrato: host correto não lança e não devolve valor (sem token)
        assert verificar_host_estatico("127.0.0.1:8080", 8080) is None

    @pytest.mark.xfail(strict=True, reason="gate I: I5 estáticos checam Host mas não token")
    def test_estaticos_host_errado_retorna_421(self) -> None:
        _, verificar_host_estatico = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_host_estatico("localhost:8080", 8080)
        assert caught.value.status == 421
        assert caught.value.codigo == "WEB_HOST_INVALID"


class TestWebHostEmHttp:
    """Host decidido pelo servidor real: 421 ``WEB_HOST_INVALID`` em toda rota (HTTP real)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 Host inválido vira 421 em HTTP")
    @pytest.mark.parametrize(
        "host",
        [
            "localhost:{porta}",
            "evil.example:{porta}",
            "0.0.0.0:{porta}",
            "[::1]:{porta}",
            "127.0.0.1",
            "127.0.0.1:1",
            "localhost",
            "",
        ],
        ids=[
            "localhost",
            "dominio",
            "zeros",
            "ipv6",
            "sem_porta",
            "porta_errada",
            "so_nome",
            "vazio",
        ],
    )
    @pytest.mark.parametrize("caminho", ["/", "/api/config"])
    def test_host_diferente_de_127_0_0_1_porta_e_421(
        self, tmp_path: Path, host: str, caminho: str
    ) -> None:
        with servidor_web(tmp_path) as servidor:
            invalido = host.format(porta=servidor.porta)
            resposta = requisitar(servidor, "GET", caminho, cabecalhos={"Host": invalido})
            certo = requisitar(servidor, "GET", caminho)

        assert resposta.status == 421
        assert resposta.json()["codigo"] == "WEB_HOST_INVALID"
        assert certo.status == 200  # o Host correto continua atendido
