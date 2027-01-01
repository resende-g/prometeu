"""Segurança do Markdown enviado: só grava em ``prometeu/notas/`` e nunca segue link."""

import os
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import requisitar, servidor_web

from prometeu.web.entrada_automatica import EntradaAutomatica
from prometeu.web.upload import IngestaoManager


def _enviar(servidor: Any, nome: str, dados: bytes = b"# Nota\n", **opcoes: Any) -> Any:
    cabecalhos = {
        "Content-Type": "application/octet-stream",
        "X-Prometeu-Nome": nome,
        **opcoes.pop("cabecalhos", {}),
    }
    return requisitar(servidor, "POST", "/api/upload", cabecalhos=cabecalhos, corpo=dados, **opcoes)


def _ligar(destino: Path, alvo: Path, *, pasta: bool = False) -> None:
    try:
        destino.symlink_to(alvo, target_is_directory=pasta)
    except OSError:
        pytest.skip("sem permissão para criar links")


def _arquivos(vault: Path) -> set[str]:
    return {p.relative_to(vault).as_posix() for p in vault.rglob("*.md")}


def test_exige_token_e_a_propria_origem(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        antes = _arquivos(servidor.vault)
        assert _enviar(servidor, "a.md", token=False).status in (401, 403)
        de_fora = _enviar(servidor, "a.md", cabecalhos={"Origin": "http://evil.example"})
        assert de_fora.status == 403
        assert _arquivos(servidor.vault) == antes


@pytest.mark.parametrize(
    "nome", ["../a.md", "a%2Fb.md", "..%5Ca.md", "%2Fetc%2Fa.md", "CON.md", "a%00.md", "a.md%3Ax"]
)
def test_nome_hostil_nao_grava_nada(tmp_path: Path, nome: str) -> None:
    with servidor_web(tmp_path) as servidor:
        antes = _arquivos(servidor.vault)
        assert _enviar(servidor, nome).status == 400
        assert _arquivos(servidor.vault) == antes
    assert not list(tmp_path.glob("*.md"))


def test_pasta_de_notas_que_e_link_e_recusada_sem_escrever_fora(tmp_path: Path) -> None:
    fora = tmp_path / "fora"
    fora.mkdir()

    def preparar(vault: Path) -> None:
        notas = vault / "prometeu" / "notas"
        notas.parent.mkdir(exist_ok=True)
        if notas.is_dir():
            notas.rename(tmp_path / "antiga")
        _ligar(notas, fora, pasta=True)

    with servidor_web(tmp_path, preparar=preparar) as servidor:
        resposta = _enviar(servidor, "a.md")
        assert resposta.status == 503
        assert str(tmp_path) not in resposta.corpo.decode("utf-8")
    assert list(fora.iterdir()) == []


def test_nota_que_e_link_nao_e_seguida_nem_trocada(tmp_path: Path) -> None:
    fora = tmp_path / "fora.md"
    fora.write_bytes(b"# Nota\n")

    def preparar(vault: Path) -> None:
        (vault / "prometeu" / "notas").mkdir(parents=True, exist_ok=True)
        _ligar(vault / "prometeu" / "notas" / "a.md", fora)

    with servidor_web(tmp_path, preparar=preparar) as servidor:
        envio = _enviar(servidor, "a.md")
        estado = requisitar(servidor, "GET", f"/api/ingestoes/{envio.json()['id']}").json()
        notas = servidor.vault / "prometeu" / "notas"
        # o conteúdo é igual ao do alvo, e mesmo assim o link não vale como "nota que já existe"
        assert estado == {"estado": "concluida", "nota": "prometeu/notas/a 2.md"}
        assert (notas / "a.md").is_symlink()
    assert fora.read_bytes() == b"# Nota\n"


def test_link_na_pasta_de_entrada_nao_vira_nota(tmp_path: Path) -> None:
    fora = tmp_path / "segredo.md"
    fora.write_bytes(b"# Segredo\n")
    vault = tmp_path / "vault"
    entrada = vault / "prometeu" / "_entrada"
    entrada.mkdir(parents=True)
    automatica = EntradaAutomatica(vault, IngestaoManager())
    automatica.ligar()
    _ligar(entrada / "link.md", fora)
    os.link(fora, entrada / ".oculto.md")
    for _ in range(3):
        automatica.passada()
    assert not (vault / "prometeu" / "notas").exists()


def test_link_trocado_depois_da_varredura_nao_e_lido(tmp_path: Path) -> None:
    from prometeu.application.notas_recebidas import receber_da_entrada
    from prometeu.document.contracts import InputError

    fora = tmp_path / "segredo.md"
    fora.write_bytes(b"# Segredo\n")
    entrada = tmp_path / "vault" / "prometeu" / "_entrada"
    entrada.mkdir(parents=True)
    _ligar(entrada / "a.md", fora)
    with pytest.raises(InputError):
        receber_da_entrada(tmp_path / "vault", "a.md")
    assert not (tmp_path / "vault" / "prometeu" / "notas").exists()
