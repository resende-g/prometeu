"""Testes de segurança T8: acesso ao servidor web por outro processo ou usuário local.

Bind só 127.0.0.1; token de 32 bytes no fragmento da URL inicial (#t=), guardado em memória,
enviado em ``X-Prometeu-Token``, ``hmac.compare_digest``.

Todos dependem do gate I (``prometeu.web``): o import é tardio, dentro do teste ou do helper,
para que hoje falhem com ``ModuleNotFoundError`` (xfail estrito) e passem a falhar como XPASS
se o módulo surgir sem o teste ser promovido. As rotas são exercitadas por HTTP real.
"""

import ast
import string
from pathlib import Path

import pytest
from seg_apoio import requisitar, servidor_web

_RAIZ_WEB = Path(__file__).resolve().parents[2] / "src" / "prometeu" / "web"
_ROTAS_DA_API = [
    ("GET", "/api/config"),
    ("GET", "/api/grafo"),
    ("GET", "/api/no/doc-11111111"),
    ("GET", "/api/buscar?q=x"),
    ("GET", "/api/estatisticas"),
    ("GET", "/api/anexo/doc-11111111/figura.png"),
    ("GET", "/api/ingestoes/x"),
    ("POST", "/api/upload"),
]


def _import_web_server():
    from prometeu.web.server import ServidorWeb, construir_url_inicial, gerar_token

    return ServidorWeb, gerar_token, construir_url_inicial


def _import_web_api():
    from prometeu.web.api import verificar_token

    return verificar_token


class TestWebToken:
    """Web (gate I): autenticação por token."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 servidor bind 127.0.0.1 com token")
    def test_servidor_bind_apenas_loopback(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            assert servidor.host == "127.0.0.1"
            assert servidor.porta > 0
            assert requisitar(servidor, "GET", "/", token=False).status == 200

    @pytest.mark.xfail(strict=True, reason="gate I: I5 token 32 bytes no fragmento URL")
    def test_token_gerado_32_bytes_aleatorios(self) -> None:
        _, gerar_token, _ = _import_web_server()
        tokens = {gerar_token() for _ in range(50)}
        assert len(tokens) == 50  # aleatório
        assert {len(t) for t in tokens} == {43}  # 32 bytes = 43 chars base64url sem padding
        alfabeto = set(string.ascii_letters + string.digits + "-_")
        assert all(set(t) <= alfabeto for t in tokens)

    @pytest.mark.xfail(strict=True, reason="gate I: I5 token no fragmento #t= não vai a logs")
    def test_token_no_fragmento_url_inicial(self) -> None:
        _, _, construir_url_inicial = _import_web_server()
        url = construir_url_inicial("127.0.0.1", 8080, "token123")
        # fragmento: o navegador não o envia ao servidor nem a logs
        assert url == "http://127.0.0.1:8080/#t=token123"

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


class TestWebTokenEmHttp:
    """Toda rota ``/api/*`` exige o token; os estáticos não (HTTP real)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 toda rota /api exige o token")
    @pytest.mark.parametrize(("metodo", "caminho"), _ROTAS_DA_API)
    def test_api_sem_token_ou_com_token_errado_e_401(
        self, tmp_path: Path, metodo: str, caminho: str
    ) -> None:
        with servidor_web(tmp_path, indexar=True) as servidor:
            sem_token = requisitar(servidor, metodo, caminho, token=False, corpo=b"")
            errado = requisitar(
                servidor,
                metodo,
                caminho,
                token=False,
                corpo=b"",
                cabecalhos={"X-Prometeu-Token": servidor.token[:-1] + "x"},
            )
            vazio = requisitar(
                servidor,
                metodo,
                caminho,
                token=False,
                corpo=b"",
                cabecalhos={"X-Prometeu-Token": ""},
            )
            nao_ascii = requisitar(
                servidor,
                metodo,
                caminho,
                token=False,
                corpo=b"",
                cabecalhos={"X-Prometeu-Token": "t\xf6k\xe9n"},
            )

        for resposta in (sem_token, errado, vazio, nao_ascii):
            assert resposta.status == 401  # nunca 500 por token com bytes estranhos
            assert resposta.json()["codigo"] == "WEB_TOKEN_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I5 estáticos não exigem token")
    def test_estaticos_nao_exigem_token_e_nao_contem_o_token(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            raiz = requisitar(servidor, "GET", "/", token=False)
            config = requisitar(servidor, "GET", "/api/config")
            token = servidor.token

        assert raiz.status == 200
        assert config.status == 200
        assert token.encode() not in raiz.corpo  # o token só chega ao front pelo fragmento
        assert token.encode() not in config.corpo

    @pytest.mark.xfail(strict=True, reason="gate I: I5 token guardado em memória")
    def test_token_nao_e_gravado_em_arquivo_algum(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path, indexar=True) as servidor:
            requisitar(servidor, "GET", "/api/config")
            requisitar(servidor, "GET", "/api/buscar?q=documento")
            requisitar(servidor, "GET", "/api/estatisticas")
            token = servidor.token
        assert len(token) >= 43

        varridos = 0
        for arquivo in tmp_path.rglob("*"):  # inclui o vault, .prometeu/ e qualquer temporário
            if arquivo.is_file():
                varridos += 1
                assert token.encode() not in arquivo.read_bytes(), arquivo.name
        assert varridos > 0  # a varredura de fato leu o vault sintético

    @pytest.mark.xfail(strict=True, reason="gate I: I5 token comparado com hmac.compare_digest")
    def test_o_pacote_web_compara_o_token_com_compare_digest(self) -> None:
        arquivos = sorted(_RAIZ_WEB.rglob("*.py"))
        assert arquivos, f"o pacote {_RAIZ_WEB} ainda não existe"
        chamadas = {
            ast.unparse(no.func)
            for arquivo in arquivos
            for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8")))
            if isinstance(no, ast.Call)
        }
        assert "hmac.compare_digest" in chamadas
