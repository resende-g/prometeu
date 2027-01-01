"""Motor do aplicativo de celular, pela mesma porta que o Swift usa: ``chamar(nome, json)``."""

import ctypes
import json
import shutil
import socket
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from prometeu import movel
from prometeu.document.contracts import PrometeuError
from prometeu.graph.indexer import caminho_do_indice


@pytest.fixture(autouse=True)
def _motor_novo(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    motor = movel.Motor()
    monkeypatch.setattr(movel, "_motor", motor)
    yield
    motor.parar()


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    raiz = tmp_path / "Notas do Gabriel"
    raiz.mkdir()
    (raiz / "a.md").write_text("# Alfa\n\nVer [[b]] e a Lei 13.709/2018.\n", "utf-8")
    (raiz / "b.md").write_text("# Beta\n\nTexto.\n", "utf-8")
    return raiz


def chamar(nome: str, **argumento: Any) -> dict[str, Any]:
    resposta = json.loads(movel.chamar(nome, json.dumps(argumento)))
    assert isinstance(resposta, dict)
    return resposta


def abrir(vault: Path, indices: Path, **mais: Any) -> str:
    resposta = chamar("abrir", vault=str(vault), indices=str(indices), **mais)
    assert resposta["ok"], resposta
    return str(resposta["url"])


def pedir(url: str, rota: str, corpo: bytes | None = None) -> tuple[int, Any]:
    base, token = url.split("/#t=")
    pedido = urllib.request.Request(
        base + rota,
        data=corpo,
        headers={"X-Prometeu-Token": token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            return resposta.status, json.loads(resposta.read())
    except urllib.error.HTTPError as erro:
        return erro.code, json.loads(erro.read())


def test_abre_a_pasta_com_o_indice_fora_dela(vault: Path, tmp_path: Path) -> None:
    indices = tmp_path / "Caches" / "indice"
    url = abrir(vault, indices)
    status, config = pedir(url, "/api/config")
    assert (status, config["movel"], config["watch"]) == (200, True, True)
    assert config["pode_trocar_vault"] is False
    _, grafo = pedir(url, "/api/grafo")
    assert {"a", "b", "Lei 13.709/2018"} <= {n["titulo"] for n in grafo["nos"]}
    assert len(list(indices.glob("*/indice.sqlite"))) == 1
    assert not list(vault.rglob("indice.*"))


def test_escreve_nota_na_pasta(vault: Path, tmp_path: Path) -> None:
    url = abrir(vault, tmp_path / "indices")
    corpo = {"titulo": "Do iPhone", "pasta": "", "tags": [], "propriedades": [], "texto": "Olá."}
    status, resposta = pedir(url, "/api/editor", json.dumps(corpo).encode())
    assert status == 200, resposta
    assert "Olá." in (vault / "prometeu" / "notas" / "Do iPhone.md").read_text("utf-8")


@pytest.mark.parametrize(
    "rota",
    [
        "/api/upload",
        "/api/integracoes/skills",
        "/api/atualizacoes",
        "/api/atualizacoes/instalar",
        "/api/entrada-automatica/ligar",
        "/api/acetes/conectar",
    ],
)
def test_recusa_o_que_o_celular_nao_faz(vault: Path, tmp_path: Path, rota: str) -> None:
    status, resposta = pedir(abrir(vault, tmp_path / "indices"), rota, b"")
    assert (status, resposta["codigo"]) == (409, "MOBILE_NOT_SUPPORTED")


def test_retoma_na_mesma_porta_quando_o_sistema_fecha_o_socket(vault: Path, tmp_path: Path) -> None:
    url = abrir(vault, tmp_path / "indices")
    assert pedir(url, "/api/config")[0] == 200  # deixa uma conexão em TIME_WAIT
    assert chamar("retomar") == {"ok": True, "url": url, "recarregar": False}
    servidor = movel._motor._servidor
    assert servidor is not None and servidor._http is not None
    servidor._http.socket.close()
    resposta = chamar("retomar")
    assert resposta["ok"], resposta
    if sys.platform != "win32":
        assert resposta == {"ok": True, "url": url, "recarregar": False}
    assert pedir(resposta["url"], "/api/config")[0] == 200


def test_porta_ocupada_na_volta_pede_para_recarregar(vault: Path, tmp_path: Path) -> None:
    url = abrir(vault, tmp_path / "indices")
    servidor = movel._motor._servidor
    assert servidor is not None
    porta = servidor.porta
    servidor._desligar_escuta()
    with socket.create_server(("127.0.0.1", porta)):
        resposta = chamar("retomar")
        assert resposta["recarregar"] is True and resposta["url"] != url
        assert pedir(resposta["url"], "/api/config")[0] == 200


def test_a_porta_se_repete_e_outra_serve_se_estiver_ocupada(vault: Path, tmp_path: Path) -> None:
    porta = f"127.0.0.1:{movel._PORTA_PREFERIDA}/"
    primeira = abrir(vault, tmp_path / "indices")
    chamar("parar")
    with (
        socket.create_server(("127.0.0.1", 0)) as ocupada,
        pytest.MonkeyPatch.context() as troca,
    ):
        tomada = ocupada.getsockname()[1]
        troca.setattr(movel, "_PORTA_PREFERIDA", tomada)
        segunda = abrir(vault, tmp_path / "indices")
    assert porta in primeira
    assert f":{tomada}/" not in segunda
    assert pedir(segunda, "/api/config")[0] == 200


def test_indice_corrompido_e_refeito(vault: Path, tmp_path: Path) -> None:
    indices = tmp_path / "indices"
    abrir(vault, indices)
    chamar("parar")
    (indice,) = indices.glob("*/indice.sqlite")
    indice.write_bytes(b"isto nao e um banco" * 500)
    _, grafo = pedir(abrir(vault, indices), "/api/grafo")
    assert "a" in {n["titulo"] for n in grafo["nos"]}


def test_outra_pasta_nao_deixa_indice_antigo(vault: Path, tmp_path: Path) -> None:
    indices = tmp_path / "indices"
    abrir(vault, indices)
    outra = tmp_path / "Outra"
    shutil.copytree(vault, outra)
    abrir(outra, indices)
    assert len(list(indices.iterdir())) == 1
    chamar("parar")
    assert caminho_do_indice(outra) == outra / ".prometeu" / "indice.sqlite"


def test_pasta_que_sumiu_vira_resposta_com_codigo(tmp_path: Path) -> None:
    resposta = chamar("abrir", vault=str(tmp_path / "nada"), indices=str(tmp_path / "indices"))
    assert (resposta["ok"], resposta["codigo"]) == (False, "VAULT_NOT_FOUND")


def test_falha_inesperada_nao_vaza_o_texto_nem_escapa() -> None:
    resposta = json.loads(movel.chamar("abrir", '{"vault": 7, "indices": "segredo"}'))
    assert resposta["codigo"] == "MOBILE_FAILED"
    assert "segredo" not in resposta["mensagem"]
    assert json.loads(movel.chamar("nao_existe"))["ok"] is False


@pytest.mark.parametrize("escolhe", [True, False])
def test_mudar_de_pasta_espera_o_seletor_do_sistema(
    vault: Path, tmp_path: Path, escolhe: bool
) -> None:
    pediu = threading.Event()
    ponteiro = ctypes.CFUNCTYPE(None)(pediu.set)  # como o Swift: só o endereço atravessa
    endereco = ctypes.cast(ponteiro, ctypes.c_void_p).value
    indices = tmp_path / "indices"
    url = abrir(vault, indices, ao_pedir_pasta=endereco)
    assert pedir(url, "/api/config")[1]["pode_trocar_vault"] is True
    respostas: list[tuple[int, Any]] = []
    pedido = threading.Thread(target=lambda: respostas.append(pedir(url, "/api/vault/trocar", b"")))
    pedido.start()
    assert pediu.wait(10)
    assert not respostas
    if escolhe:
        outra = tmp_path / "Outra"
        shutil.copytree(vault, outra)
        nova = abrir(outra, indices, ao_pedir_pasta=endereco)
        assert pedir(nova, "/api/config")[1]["vault"] == str(outra)
    else:
        assert chamar("cancelar_troca")["ok"]
    pedido.join(10)
    assert respostas == [(200, {"trocou": escolhe})]


def test_erro_do_prometeu_tem_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    def falhar(_pedido: dict[str, Any]) -> dict[str, Any]:
        raise PrometeuError("INDEX_LOCKED", "ocupado")

    monkeypatch.setitem(movel._ACOES, "parar", falhar)
    assert chamar("parar") == {"ok": False, "codigo": "INDEX_LOCKED", "mensagem": "ocupado"}
