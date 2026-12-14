"""Testes de segurança T8: acesso ao servidor web por outro processo ou usuário local.

Bind só 127.0.0.1; token de 32 bytes no fragmento da URL inicial (#t=), guardado em
memória, enviado em X-Prometeu-Token, compare_digest.

Todos dependem do gate I (``prometeu.web``): o import é tardio, dentro do helper, para que
hoje falhem com ``ModuleNotFoundError`` (xfail estrito) e passem a falhar como XPASS
se o módulo surgir sem o teste ser promovido.
"""

from pathlib import Path

import pytest


def _import_web_server():
    from prometeu.web.server import ServidorWeb, construir_url_inicial, gerar_token

    return ServidorWeb, gerar_token, construir_url_inicial


def _import_web_api():
    from prometeu.web.api import verificar_token

    return verificar_token


class TestWebToken:
    """Web (gate I): autenticação por token."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 servidor bind 127.0.0.1 com token")
    def test_servidor_bind_apenas_loopback(self) -> None:
        ServidorWeb, _, _ = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=Path("/tmp/vault"))
        # verifica que o socket está ligado a 127.0.0.1
        assert servidor.host == "127.0.0.1"
        assert servidor.porta > 0

    @pytest.mark.xfail(strict=True, reason="gate I: I5 token 32 bytes no fragmento URL")
    def test_token_gerado_32_bytes_aleatorios(self) -> None:
        _, gerar_token, _ = _import_web_server()
        token1 = gerar_token()
        token2 = gerar_token()
        assert len(token1) == 43  # 32 bytes = 43 chars base64url sem padding
        assert len(token2) == 43
        assert token1 != token2  # aleatório

    @pytest.mark.xfail(strict=True, reason="gate I: I5 token no fragmento #t= não vai a logs")
    def test_token_no_fragmento_url_inicial(self) -> None:
        _, _, construir_url_inicial = _import_web_server()
        url = construir_url_inicial("127.0.0.1", 8080, "token123")
        assert url.startswith("http://127.0.0.1:8080/#t=token123")
        # token no fragmento: não vai ao servidor, não vai a logs

    @pytest.mark.xfail(strict=True, reason="gate I: I5 compare_digest no header X-Prometeu-Token")
    def test_requisicao_sem_token_retorna_401(self) -> None:
        verificar_token = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_token(None, "token-esperado")
        assert caught.value.status == 401
        assert caught.value.codigo == "WEB_TOKEN_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 compare_digest no header X-Prometeu-Token")
    def test_requisicao_com_token_errado_retorna_401(self) -> None:
        verificar_token = _import_web_api()
        with pytest.raises(Exception) as caught:
            verificar_token("token-errado", "token-esperado")
        assert caught.value.status == 401
        assert caught.value.codigo == "WEB_TOKEN_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 compare_digest no header X-Prometeu-Token")
    def test_requisicao_com_token_correto_passa(self) -> None:
        verificar_token = _import_web_api()
        # contrato: token igual não lança e não devolve valor
        assert verificar_token("token-correto", "token-correto") is None

    @pytest.mark.xfail(strict=True, reason="gate I: I5 token guardado em memória")
    def test_token_nao_persistido_em_arquivo(self, tmp_path: Path) -> None:
        ServidorWeb, _, _ = _import_web_server()
        servidor = ServidorWeb(porta=0, vault=tmp_path / "vault")
        # token fica só em memória, não em arquivo
        assert not hasattr(servidor, "token_file")
        assert servidor.token is not None
