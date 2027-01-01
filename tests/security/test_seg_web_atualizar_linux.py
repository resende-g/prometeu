"""No pacote ``.deb``, o Prometeu diz como atualizar e não baixa, não instala nem pede senha."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import requisitar, servidor_web

from prometeu.application import atualizacoes, atualizar
from prometeu.application.atualizacoes import Resultado

_PYTHON_DO_PACOTE = str(Path("/opt/prometeu/python/bin/python3"))
_NOVA = Resultado("0.4.0", "0.4.1", True, "https://github.com/x", None, instalador=True, deb=True)


def _procurar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, achado: Resultado) -> Any:
    monkeypatch.setattr(atualizacoes, "procurar", lambda: achado)
    with servidor_web(tmp_path) as servidor:
        return requisitar(servidor, "POST", "/api/atualizacoes", corpo=b"").json()


def test_no_deb_a_resposta_diz_como_atualizar_e_nada_e_baixado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    feitos: list[Any] = []
    monkeypatch.setattr(sys, "executable", _PYTHON_DO_PACOTE)
    monkeypatch.setattr(atualizar, "baixar_instalador", lambda *a, **_: feitos.append(a))
    monkeypatch.setattr(atualizar, "_abrir_padrao", lambda *a, **_: feitos.append(a))
    monkeypatch.setattr(subprocess.Popen, "__init__", lambda _self, *a, **_: feitos.append(a))
    resposta = _procurar(tmp_path, monkeypatch, _NOVA)
    assert resposta["pacote"] == {
        "arquivo": "prometeu_0.4.1_amd64.deb",
        "comando": "sudo apt install ./prometeu_0.4.1_amd64.deb",
    }
    assert resposta["pode_instalar"] is False
    assert feitos == []


def test_no_deb_a_rota_de_instalar_recusa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "executable", _PYTHON_DO_PACOTE)
    assert atualizar.Atualizador.da_instalacao(fechar=lambda: None) is None
    with servidor_web(tmp_path) as servidor:
        for metodo in ("GET", "POST"):
            resposta = requisitar(servidor, metodo, "/api/atualizacoes/instalar", corpo=b"")
            assert (resposta.status, resposta.json()["codigo"]) == (409, "UPDATE_NOT_SUPPORTED")


@pytest.mark.parametrize(
    "executavel, achado",
    [
        ("/usr/bin/python3", _NOVA),  # pelo código-fonte ou pelo pip: o .deb não serve
        (_PYTHON_DO_PACOTE, Resultado("0.4.1", "0.4.1", False, "https://github.com/x", None)),
        (_PYTHON_DO_PACOTE, Resultado("0.4.0", "0.4.1", True, "https://github.com/x", None)),
    ],
    ids=["outro-python", "sem-versao-nova", "release-sem-o-deb"],
)
def test_so_mostra_o_comando_quando_ele_serve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, executavel: str, achado: Resultado
) -> None:
    monkeypatch.setattr(sys, "executable", str(Path(executavel)))
    assert _procurar(tmp_path, monkeypatch, achado)["pacote"] is None
