"""Acetes pelo servidor de verdade: conectar, receber uma coleta e ver as notas no vault."""

import json
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import requisitar, servidor_web  # noqa: E402
from tests.support.acetes_falso import (  # noqa: E402
    CHAVE,
    PainelFalso,
    jsonl,
    painel_falso,
    registro,
)

ROTA = "/api/acetes"


@pytest.fixture
def painel(tmp_path: Path) -> Iterator[PainelFalso]:
    with painel_falso(tmp_path / "acetes") as aberto:
        aberto.coletas[1] = ("julgados", jsonl(registro(1), registro(2)))
        aberto.coletas[2] = ("leis", jsonl(registro(2), registro(3)))
        yield aberto


def _agir(servidor: Any, acao: str, esperado: int = 200) -> dict[str, Any]:
    resposta = requisitar(servidor, "POST", f"{ROTA}/{acao}")
    assert resposta.status == esperado, resposta.corpo
    return resposta.json()  # type: ignore[no-any-return]


def _esperar(servidor: Any, pronto: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    fim = time.monotonic() + 30
    while time.monotonic() < fim:
        estado: dict[str, Any] = requisitar(servidor, "GET", ROTA).json()
        if pronto(estado):
            return estado
        time.sleep(0.05)
    raise AssertionError(f"não terminou no prazo: {estado}")


def _terminar(servidor: Any) -> dict[str, Any]:
    estado = _esperar(servidor, lambda e: e["recebendo"] is None and e["ultimo"] is not None)
    return estado["ultimo"]  # type: ignore[no-any-return]


def _notas(servidor: Any) -> list[str]:
    raiz = servidor.vault / "prometeu" / "notas" / "Acetes"
    return sorted(p.relative_to(raiz).as_posix() for p in raiz.rglob("*.md"))


def test_conectar_receber_e_receber_de_novo(tmp_path: Path, painel: PainelFalso) -> None:
    with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
        assert requisitar(servidor, "GET", ROTA).json()["conectado"] is False
        assert painel.pedidos == []  # sem o clique, ninguém fala com o Acetes
        conectado = _agir(servidor, "conectar")
        assert conectado["conectado"] is True and conectado["versao"] == "0.0.11"
        assert [(c["id"], c["rota"], c["registros"]) for c in conectado["coletas"]] == [
            (2, "leis", 2),
            (1, "julgados", 2),
        ]
        _agir(servidor, "receber/1")
        ultimo = _terminar(servidor)
        assert (ultimo["criadas"], ultimo["nome"], ultimo["problema"]) == (2, "julgados", None)
        assert _notas(servidor) == ["julgados/Processo 1.md", "julgados/Processo 2.md"]

        _agir(servidor, "receber/todas")
        ultimo = _terminar(servidor)
        assert (ultimo["criadas"], ultimo["existentes"], ultimo["ha_mais"]) == (1, 3, False)
        assert "leis/Processo 3.md" in _notas(servidor)
        coletas = requisitar(servidor, "GET", ROTA).json()["coletas"]
        assert [c["recebida"]["registros"] for c in coletas] == [2, 2]
        # Sem quem observe o vault, o próprio recebimento atualiza o índice.
        achadas = requisitar(servidor, "GET", f"/api/buscar?q={quote('Processo 3')}").json()
        assert "Processo 3" in json.dumps(achadas, ensure_ascii=False)


def test_a_conexao_vale_para_a_proxima_vez_e_desconectar_guarda_as_notas(
    tmp_path: Path, painel: PainelFalso
) -> None:
    with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
        _agir(servidor, "conectar")
        gravado = (servidor.vault / ".prometeu" / "acetes.json").read_text("ascii")
        assert CHAVE not in gravado and str(painel.porta) not in gravado
        _agir(servidor, "receber/1")
        _terminar(servidor)
        vault = servidor.vault
    from prometeu.web.server import ServidorWeb

    outro = ServidorWeb(vault=vault, pasta_do_acetes=painel.casa)
    outro.iniciar()
    try:
        assert requisitar(outro, "GET", ROTA).json()["conectado"] is True
        desconectado = _agir(outro, "desconectar")
        assert (desconectado["conectado"], desconectado["coletas"]) == (False, [])
        antes = len(painel.pedidos)
        requisitar(outro, "GET", ROTA)
        assert len(painel.pedidos) == antes
        assert len(_notas(outro)) == 2
        assert _agir(outro, "receber/1", 409)["codigo"] == "ACETES_NOT_CONNECTED"
    finally:
        outro.parar()


def test_acetes_fechado(tmp_path: Path, painel: PainelFalso) -> None:
    with servidor_web(tmp_path, pasta_do_acetes=tmp_path / "nada") as servidor:
        recusa = _agir(servidor, "conectar", 409)
        assert recusa["codigo"] == "ACETES_CLOSED" and "Abra o Acetes" in recusa["mensagem"]
        assert requisitar(servidor, "GET", ROTA).json()["conectado"] is False
    (tmp_path / "b").mkdir()
    with servidor_web(tmp_path / "b", pasta_do_acetes=painel.casa) as servidor:
        _agir(servidor, "conectar")
        (painel.casa / "painel.txt").unlink()
        estado = requisitar(servidor, "GET", ROTA).json()
        assert estado["conectado"] is True and "Abra o Acetes" in estado["problema"]
        assert _agir(servidor, "receber/1", 409)["codigo"] == "ACETES_CLOSED"


def test_queda_no_meio_guarda_o_que_veio_e_nao_marca_como_recebida(
    tmp_path: Path, painel: PainelFalso
) -> None:
    painel.coletas = {1: ("leis", jsonl(*map(registro, range(40))))}
    painel.cortar_em = 5000
    with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
        _agir(servidor, "conectar")
        _agir(servidor, "receber/1")
        ultimo = _terminar(servidor)
        assert "Abra o Acetes" in ultimo["problema"] and 0 < ultimo["criadas"] < 40
        assert requisitar(servidor, "GET", ROTA).json()["coletas"][0]["recebida"] is None
        painel.cortar_em = None
        _agir(servidor, "receber/1")
        assert _terminar(servidor)["problema"] is None
        assert len(_notas(servidor)) == 40


def test_um_por_vez_e_parar(tmp_path: Path, painel: PainelFalso) -> None:
    painel.demora_s = 5.0
    with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
        _agir(servidor, "conectar")
        andando = _agir(servidor, "receber/1")["recebendo"]
        assert (andando["nome"], andando["total"], andando["vezes"]) == ("julgados", 2, 1)
        assert _agir(servidor, "receber/2", 429)["codigo"] == "WEB_BUSY"
        _agir(servidor, "parar")
        ultimo = _terminar(servidor)
        assert (ultimo["interrompido"], ultimo["criadas"]) == (True, 0)


def test_fechar_o_servidor_no_meio_nao_espera_o_acetes(tmp_path: Path, painel: PainelFalso) -> None:
    painel.demora_s = 5.0
    with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
        _agir(servidor, "conectar")
        _agir(servidor, "receber/1")
        inicio = time.monotonic()
    assert time.monotonic() - inicio < 4


def test_arquivo_exportado_a_mao_vira_nota_sem_conexao(tmp_path: Path) -> None:
    cabecalhos = {
        "Content-Type": "application/octet-stream",
        "X-Prometeu-Nome": quote("coleta de leis.jsonl"),
    }
    with servidor_web(tmp_path, pasta_do_acetes=tmp_path / "nada") as servidor:
        corpo = jsonl(registro(1), "lixo", registro(2))
        envio = requisitar(servidor, "POST", f"{ROTA}/arquivo", cabecalhos=cabecalhos, corpo=corpo)
        assert envio.status == 200
        ultimo = _terminar(servidor)
        assert (ultimo["criadas"], ultimo["invalidos"]) == (2, 1)
        assert _notas(servidor) == ["coleta de leis/Processo 1.md", "coleta de leis/Processo 2.md"]
        recusa = requisitar(
            servidor, "POST", f"{ROTA}/arquivo", cabecalhos=cabecalhos, corpo=b"%PDF-1.7"
        )
        assert recusa.status == 415 and "JSON Lines" in recusa.json()["mensagem"]


@pytest.mark.parametrize("acao", ["receber/", "receber/0", "receber/../1", "receber/1x", "outra"])
def test_acao_desconhecida(tmp_path: Path, painel: PainelFalso, acao: str) -> None:
    with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
        _agir(servidor, "conectar")
        assert _agir(servidor, acao, 404)["codigo"] == "WEB_NOT_FOUND"
        assert _agir(servidor, "receber/99", 404)["codigo"] == "ACETES_ERROR"


def test_metodo_errado(tmp_path: Path) -> None:
    with servidor_web(tmp_path, pasta_do_acetes=tmp_path / "nada") as servidor:
        for metodo, caminho, permitido in (
            ("POST", ROTA, "GET, HEAD"),
            ("GET", f"{ROTA}/conectar", "POST"),
        ):
            resposta = requisitar(servidor, metodo, caminho)
            assert (resposta.status, resposta.cabecalhos["allow"]) == (405, permitido)


@pytest.mark.parametrize(
    "gravado", ["", "{", "[]", '{"conectado": 1}', '{"conectado": "true"}', "[" * 100_000]
)
def test_escolha_ilegivel_vale_como_desconectado(
    tmp_path: Path, painel: PainelFalso, gravado: str
) -> None:
    def preparar(vault: Path) -> None:
        (vault / ".prometeu").mkdir(exist_ok=True)
        (vault / ".prometeu" / "acetes.json").write_text(gravado, "ascii")

    with servidor_web(tmp_path, preparar=preparar, pasta_do_acetes=painel.casa) as servidor:
        assert requisitar(servidor, "GET", ROTA).json()["conectado"] is False
        assert painel.pedidos == []
