"""Atualizar agora: só no aplicativo, só com token e POST, só do GitHub e nada vindo do pedido."""

import urllib.request
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import requisitar, servidor_web

from prometeu.application import atualizacoes, atualizar
from prometeu.application.atualizacoes import AtualizacaoIndisponivel, Resultado

_ROTA = "/api/atualizacoes/instalar"
_NOVA = Resultado("0.3.3", "0.4.0", True, "https://github.com/x", None, instalador=True)


def _registrado(tmp_path: Path, feitos: list[Any]) -> atualizar.Atualizador:
    def baixar(versao: str, pasta: Path, **_: Any) -> Path:
        feitos.append(("baixou", versao))
        return pasta / "x.exe"

    return atualizar.Atualizador(
        lambda: feitos.append("fechou"),
        pasta=tmp_path,
        consultar=lambda: _NOVA,
        baixar=baixar,
        abrir=lambda arquivo: feitos.append(("abriu", arquivo.name)),
        pausa_s=0.0,
    )


def test_fora_do_aplicativo_instalado_a_rota_recusa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(atualizacoes, "procurar", lambda: _NOVA)
    with servidor_web(tmp_path) as servidor:
        assert servidor.atualizador is None
        assert (
            requisitar(servidor, "POST", "/api/atualizacoes", corpo=b"").json()["pode_instalar"]
            is False
        )
        for metodo in ("GET", "POST"):
            resposta = requisitar(servidor, metodo, _ROTA, corpo=b"")
            assert resposta.status == 409
            assert resposta.json()["codigo"] == "UPDATE_NOT_SUPPORTED"


def test_sem_token_de_outra_origem_ou_por_get_nada_acontece(tmp_path: Path) -> None:
    feitos: list[Any] = []
    with servidor_web(tmp_path, atualizador=_registrado(tmp_path, feitos)) as servidor:
        assert requisitar(servidor, "POST", _ROTA, corpo=b"", token=False).status in (401, 403)
        assert (
            requisitar(
                servidor, "POST", _ROTA, corpo=b"", cabecalhos={"Origin": "http://mal.example"}
            ).status
            == 403
        )
        assert requisitar(servidor, "GET", _ROTA).json() == {"estado": "parado"}
        assert requisitar(servidor, "DELETE", _ROTA).status == 405
        servidor.atualizador.esperar(1)
    assert feitos == []


def test_o_pedido_nao_escolhe_versao_nem_endereco(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    feitos: list[Any] = []
    monkeypatch.setattr(atualizacoes, "procurar", lambda: _NOVA)
    with servidor_web(tmp_path, atualizador=_registrado(tmp_path, feitos)) as servidor:
        assert requisitar(servidor, "POST", "/api/atualizacoes", corpo=b"").json()["pode_instalar"]
        resposta = requisitar(
            servidor,
            "POST",
            _ROTA + "?versao=9.9.9&url=https://mal.example/x.exe",
            corpo=b'{"versao":"9.9.9"}',
        )
        assert resposta.status == 200
        servidor.atualizador.esperar(5)
        # Reservada para fechar: nenhum documento novo começa a ser lido.
        assert servidor.upload.ingestoes._ativa is not None
    assert feitos == [("baixou", "0.4.0"), ("abriu", "x.exe"), "fechou"]


@pytest.mark.parametrize(
    "destino, aceito",
    [
        ("https://release-assets.githubusercontent.com/a?b=c", True),
        ("https://objects.githubusercontent.com/a", True),
        ("http://github.com/a", False),
        ("https://github.com.mal.example/a", False),
        ("https://malgithubusercontent.com/a", False),
        ("https://github.com@mal.example/a", False),
        ("file:///c:/x.exe", False),
    ],
)
def test_o_download_so_segue_para_o_github(destino: str, aceito: bool) -> None:
    pedido = urllib.request.Request("https://github.com/resende-g/prometeu")
    seguir = atualizar._SoGitHub().redirect_request
    if aceito:
        assert seguir(pedido, None, 302, "", {}, destino) is not None
    else:
        with pytest.raises(AtualizacaoIndisponivel, match="fora do GitHub"):
            seguir(pedido, None, 302, "", {}, destino)
