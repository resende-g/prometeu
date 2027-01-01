"""Segurança da ponte com o Acetes: quem pode pedir, com quem ela fala e o que ela não conta."""

import logging
from pathlib import Path

import pytest
from seg_apoio import requisitar, servidor_web
from test_seg_sem_rede import sem_rede
from tests.support.acetes_falso import CHAVE, jsonl, painel_falso, registro

ROTA = "/api/acetes"
ACOES = ("conectar", "desconectar", "parar", "receber/1", "receber/todas", "arquivo")


@pytest.mark.parametrize("acao", ACOES)
def test_outro_site_e_quem_nao_tem_o_token_nao_agem(tmp_path: Path, acao: str) -> None:
    with painel_falso(tmp_path / "acetes") as painel:
        with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
            alheio = {"Origin": "http://evil.example"}
            de_fora = requisitar(servidor, "POST", f"{ROTA}/{acao}", cabecalhos=alheio)
            sem_token = requisitar(servidor, "POST", f"{ROTA}/{acao}", token=False)
            assert (de_fora.status, sem_token.status) == (403, 401)
            assert requisitar(servidor, "GET", ROTA, token=False).status == 401
        assert painel.pedidos == []
        assert not (tmp_path / "vault" / ".prometeu" / "acetes.json").exists()


def test_so_fala_com_127_0_0_1_e_a_chave_nao_sai(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    respostas = []
    with (
        painel_falso(tmp_path / "acetes") as painel,
        sem_rede(permitir_loopback=True) as tentativas,
    ):
        painel.coletas[1] = ("leis", jsonl(registro(1)))
        with servidor_web(tmp_path, pasta_do_acetes=painel.casa) as servidor:
            for metodo, rota in (
                ("POST", f"{ROTA}/conectar"),
                ("POST", f"{ROTA}/receber/1"),
                ("GET", ROTA),
            ):
                respostas.append(requisitar(servidor, metodo, rota))
            painel.publicar_endereco(chave="chave-que-ja-nao-vale-mais")
            respostas.append(requisitar(servidor, "GET", ROTA))
            vault = servidor.vault
        assert {cookie for _, cookie in painel.pedidos if CHAVE in (cookie or "")}
    assert tentativas == []
    saida = capfd.readouterr()
    escritos = [p.read_bytes() for p in vault.rglob("*") if p.is_file()]
    textos = [caplog.text.encode(), saida.out.encode(), saida.err.encode(), *escritos]
    for corpo in (*(r.corpo for r in respostas), *textos):
        assert CHAVE.encode() not in corpo and b"chave-que-ja-nao-vale-mais" not in corpo


def test_endereco_de_outra_maquina_nao_e_seguido(tmp_path: Path) -> None:
    casa = tmp_path / "acetes"
    casa.mkdir()
    (casa / "painel.txt").write_text(f"http://192.0.2.1:80/entrar?chave={CHAVE}", "ascii")
    with sem_rede(permitir_loopback=True) as tentativas:
        with servidor_web(tmp_path, pasta_do_acetes=casa) as servidor:
            assert requisitar(servidor, "POST", f"{ROTA}/conectar").status == 409
    assert tentativas == []
