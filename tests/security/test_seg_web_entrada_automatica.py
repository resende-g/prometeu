"""Segurança da ingestão automática: só liga por clique na página, e nunca segue links."""

from pathlib import Path

import pytest
from seg_apoio import requisitar, servidor_web

ROTA = "/api/entrada-automatica"


def test_so_liga_com_token_e_da_propria_origem(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        assert requisitar(servidor, "POST", f"{ROTA}/ligar", token=False).status in (401, 403)
        de_fora = requisitar(
            servidor, "POST", f"{ROTA}/ligar", cabecalhos={"Origin": "http://evil.example"}
        )
        assert de_fora.status == 403
        assert requisitar(servidor, "GET", ROTA).json()["ligada"] is False
        assert not (servidor.vault / ".prometeu" / "entrada-automatica.json").exists()


@pytest.mark.parametrize("alvo", ["prometeu/_entrada", ".prometeu"])
def test_pasta_que_e_link_e_recusada_sem_escrever_fora(tmp_path: Path, alvo: str) -> None:
    fora = tmp_path / "fora"
    fora.mkdir()

    def preparar(vault: Path) -> None:
        caminho = vault / alvo
        caminho.parent.mkdir(exist_ok=True)
        if caminho.is_dir():
            caminho.rename(tmp_path / "antiga")
        try:
            caminho.symlink_to(fora, target_is_directory=True)
        except OSError:
            pytest.skip("sem permissão para criar links")

    with servidor_web(tmp_path, preparar=preparar) as servidor:
        resposta = requisitar(servidor, "POST", f"{ROTA}/ligar")
        assert resposta.status == 503
        assert str(tmp_path) not in resposta.corpo.decode("utf-8")
        assert requisitar(servidor, "GET", ROTA).json()["ligada"] is False
    assert list(fora.iterdir()) == []


def test_arquivo_de_estado_que_e_link_nao_e_lido(tmp_path: Path) -> None:
    fora = tmp_path / "fora.json"
    fora.write_text('{"ligada": true, "vistos": {}}', "utf-8")

    def preparar(vault: Path) -> None:
        (vault / ".prometeu").mkdir(exist_ok=True)
        try:
            (vault / ".prometeu" / "entrada-automatica.json").symlink_to(fora)
        except OSError:
            pytest.skip("sem permissão para criar links")

    with servidor_web(tmp_path, preparar=preparar) as servidor:
        assert requisitar(servidor, "GET", ROTA).json()["ligada"] is False
