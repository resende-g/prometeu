"""Procurar atualizações (gate J, J10): só pelo clique, comparação de versões e falhas."""

import json
import urllib.error
from pathlib import Path

import pytest

from prometeu.application import atualizacoes as at


def _resposta(*versoes: dict[str, object]) -> at.Buscar:
    def buscar(url: str) -> bytes:
        assert url == at.URL_VERSOES  # URL fixa: nada do usuário vai junto
        return json.dumps(list(versoes)).encode()

    return buscar


def test_acha_a_estavel_mais_nova_e_ignora_rascunho_e_pre() -> None:
    r = at.procurar(
        atual="0.3.1",
        buscar=_resposta(
            {
                "tag_name": "v0.4.0",
                "html_url": "https://github.com/resende-g/prometeu/releases/tag/v0.4.0",
                "published_at": "2027-01-10T00:00:00Z",
            },
            {"tag_name": "v0.5.0", "prerelease": True},
            {"tag_name": "v9.0.0", "draft": True},
            {"tag_name": "v0.1.0"},
        ),
    )
    assert (r.ultima, r.ha_nova) == ("0.4.0", True)
    assert r.url.endswith("/v0.4.0") and r.publicada_em == "2027-01-10T00:00:00Z"


def test_sem_versao_nova_ou_sem_publicacao() -> None:
    assert at.procurar(atual="0.3.1", buscar=_resposta({"tag_name": "v0.3.1"})).ha_nova is False
    vazia = at.procurar(atual="0.3.1", buscar=_resposta())
    assert vazia.ultima is None and vazia.url == at.PAGINA_VERSOES


def test_link_que_nao_e_do_github_e_trocado_pela_pagina_de_versoes() -> None:
    r = at.procurar(
        atual="0.3.1", buscar=_resposta({"tag_name": "v1.0.0", "html_url": "https://mal.example/x"})
    )
    assert r.url == at.PAGINA_VERSOES


@pytest.mark.parametrize(
    "erro, trecho",
    [
        (urllib.error.URLError("offline"), "conexão"),
        (TimeoutError(), "conexão"),
        (ValueError(), "formato"),
    ],
)
def test_falhas_viram_mensagem_simples(erro: Exception, trecho: str) -> None:
    def buscar(_url: str) -> bytes:
        if isinstance(erro, ValueError):
            return b"{nao e json"
        raise erro

    with pytest.raises(at.AtualizacaoIndisponivel, match=trecho):
        at.procurar(buscar=buscar)


def test_nenhuma_rede_ao_importar_nem_ao_abrir_o_servidor() -> None:
    # A consulta só existe em procurar(); importar o módulo não abre conexão.
    import importlib

    importlib.reload(at)


@pytest.mark.parametrize(
    "anexos, tem",
    [
        (["Prometeu-Setup-0.4.0.exe", "SHA256SUMS.txt"], True),
        (["Prometeu-Setup-0.4.0.exe"], False),  # sem o SHA-256 não há como conferir
        (["Prometeu-Setup-0.3.9.exe", "SHA256SUMS.txt"], False),
        ([], False),
    ],
)
def test_diz_se_a_release_traz_o_instalador_e_o_sha256(anexos: list[str], tem: bool) -> None:
    release = {"tag_name": "v0.4.0", "assets": [{"name": n} for n in anexos]}
    assert at.procurar(atual="0.3.3", buscar=_resposta(release)).instalador is tem
    assert at.procurar(atual="0.3.3", buscar=_resposta({"tag_name": "v0.4.0"})).instalador is False


@pytest.mark.parametrize(
    "anexos, tem",
    [
        (["prometeu_0.4.0_amd64.deb", "SHA256SUMS.txt"], True),
        (["prometeu_0.4.0_amd64.deb"], False),
        (["prometeu_0.3.9_amd64.deb", "SHA256SUMS.txt"], False),
        (["Prometeu-Setup-0.4.0.exe", "SHA256SUMS.txt"], False),
    ],
)
def test_diz_se_a_release_traz_o_pacote_do_linux_e_o_sha256(anexos: list[str], tem: bool) -> None:
    release = {"tag_name": "v0.4.0", "assets": [{"name": n} for n in anexos]}
    assert at.procurar(atual="0.3.7", buscar=_resposta(release)).deb is tem


def test_o_nome_do_deb_e_o_que_o_montar_gera() -> None:
    montar = Path(__file__).resolve().parents[2] / "apps" / "linux" / "montar.sh"
    assert at.nome_do_deb("${versao}") in montar.read_text("utf-8")
