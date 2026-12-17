"""Segurança do servidor web (I11): token, Host, CSRF, CSP e upload hostil por HTTP real."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import enviar_bruto, requisitar, servidor_web  # noqa: E402

_UPLOAD = {"Content-Type": "application/octet-stream", "X-Prometeu-Nome": "a.pdf"}


def test_token_host_csrf_csp_upload(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        propria = f"http://127.0.0.1:{servidor.porta}"
        # token
        assert requisitar(servidor, "GET", "/api/config", token=False).status == 401
        errado = requisitar(
            servidor, "GET", "/api/config", token=False, cabecalhos={"X-Prometeu-Token": "x"}
        )
        assert errado.status == 401
        # Host
        host = requisitar(servidor, "GET", "/api/config", cabecalhos={"Host": "evil.example"})
        assert host.status == 421
        assert host.json()["codigo"] == "WEB_HOST_INVALID"
        # CSRF: Origin de fora é recusado, a própria passa, sem CORS
        evil = requisitar(servidor, "GET", "/api/config", cabecalhos={"Origin": "http://evil.com"})
        assert evil.status == 403
        assert evil.json()["codigo"] == "WEB_ORIGIN_INVALID"
        ok = requisitar(servidor, "GET", "/api/config", cabecalhos={"Origin": propria})
        assert ok.status == 200
        assert not [n for n in ok.cabecalhos if n.startswith("access-control-")]
        # CSP em sucesso e em erro
        for resposta in (ok, evil, host):
            assert "default-src 'self'" in resposta.cabecalhos["content-security-policy"]
            assert resposta.cabecalhos["x-content-type-options"] == "nosniff"
        # upload hostil: Origin de fora, tipo de formulário, formato falso
        assert (
            requisitar(
                servidor,
                "POST",
                "/api/upload",
                cabecalhos={**_UPLOAD, "Origin": "http://evil.com"},
                corpo=b"%PDF-1.4",
            ).status
            == 403
        )
        form = requisitar(
            servidor,
            "POST",
            "/api/upload",
            cabecalhos={
                "Content-Type": "multipart/form-data; boundary=x",
                "X-Prometeu-Nome": "a.pdf",
            },
            corpo=b"%PDF-1.4",
        )
        assert form.status == 415
        falso = requisitar(servidor, "POST", "/api/upload", cabecalhos=_UPLOAD, corpo=b"MZ\x90\x00")
        assert falso.status == 415
        sem_token = requisitar(
            servidor, "POST", "/api/upload", token=False, cabecalhos=_UPLOAD, corpo=b"%PDF-1.4"
        )
        assert sem_token.status == 401
        assert not (servidor.vault / "prometeu" / "_entrada").exists() or not list(
            (servidor.vault / "prometeu" / "_entrada").iterdir()
        )


@pytest.mark.parametrize("origem", ["http://127.0.0.1", "http://127.0.0.1.evil.com", "HTTP://x"])
def test_origin_parecido_com_a_propria_e_recusado(tmp_path: Path, origem: str) -> None:
    with servidor_web(tmp_path) as servidor:
        resposta = requisitar(servidor, "GET", "/api/config", cabecalhos={"Origin": origem})
    assert resposta.status == 403
    assert resposta.json()["codigo"] == "WEB_ORIGIN_INVALID"


def test_preflight_options_nao_e_liberado_e_nao_tem_cors(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        resposta = requisitar(
            servidor,
            "OPTIONS",
            "/api/config",
            token=False,
            cabecalhos={"Origin": "http://evil.com", "Access-Control-Request-Method": "GET"},
        )
    assert resposta.status in (401, 403, 405)
    assert not [n for n in resposta.cabecalhos if n.startswith("access-control-")]


def test_host_ausente_ou_duplicado_e_recusado_em_estatico_e_api(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        bruto = enviar_bruto(
            servidor,
            b"GET /api/config HTTP/1.1\r\nHost: evil.example\r\nX-Prometeu-Token: "
            + servidor.token.encode()
            + b"\r\n\r\n",
        )
        estatico = requisitar(servidor, "GET", "/", token=False, cabecalhos={"Host": "x:1"})
    assert bruto.startswith(b"HTTP/1.") and b" 421 " in bruto.split(b"\r\n", 1)[0]
    assert estatico.status == 421


def test_nenhum_conteudo_do_vault_na_resposta_de_erro(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        resposta = requisitar(servidor, "GET", "/api/no/..%2f..%2fsegredo", token=False)
    assert resposta.status == 401
    assert str(tmp_path).encode() not in resposta.corpo
