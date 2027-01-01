"""A documentação do Linux não pode divergir do pacote, do workflow nem da interface."""

import re
from pathlib import Path

import pytest

import prometeu
from prometeu.application.atualizacoes import nome_do_deb

RAIZ = Path(__file__).resolve().parents[2]
ARQUIVO = nome_do_deb("<versão>")
README_DO_LINUX = "apps/linux/README.md"


def _ler(caminho: str) -> str:
    return (RAIZ / caminho).read_text("utf-8")


def test_o_readme_do_linux_cita_o_arquivo_que_o_montar_gera() -> None:
    gerado = re.search(r'deb="/saida/(\S+)"', _ler("apps/linux/montar.sh"))
    assert gerado is not None
    assert gerado[1].replace("${versao}", "<versão>") == ARQUIVO
    for documento in ("README.md", README_DO_LINUX):
        assert ARQUIVO in _ler(documento), documento


@pytest.mark.parametrize("documento", ["README.md", README_DO_LINUX])
def test_o_comando_de_instalar_e_o_que_a_interface_mostra(documento: str) -> None:
    na_interface = re.search(r'"comando": f"(.+?) \./', _ler("src/prometeu/web/integracoes.py"))
    assert na_interface is not None
    assert f"{na_interface[1]} ./{ARQUIVO}" in _ler(documento)


@pytest.mark.parametrize("documento", ["README.md", README_DO_LINUX, "site/index.html"])
def test_os_sistemas_prometidos_sao_os_que_o_ci_testa(documento: str) -> None:
    testados = re.findall(r"- sistema: (.+)", _ler(".github/workflows/app-linux.yml"))
    assert len(testados) == 3
    texto = " ".join(_ler(documento).split())
    for sistema in testados:
        assert sistema in texto, sistema


def test_a_pagina_de_seguranca_descreve_o_pacote_do_linux() -> None:
    texto = " ".join(
        _ler("SECURITY.md").split("## Pacote do Linux", 1)[1].split("\n## ")[0].split()
    )
    for assunto in ("assinatura", "SHA256SUMS.txt", "/opt/prometeu", "WebKitGTK"):
        assert assunto in texto, assunto


def test_toda_fonte_da_interface_esta_no_copyright_do_pacote() -> None:
    pasta = RAIZ / "web" / "frontend" / "public" / "fontes"
    copyright_ = _ler("apps/linux/debian/copyright")
    fontes = {f.stem.removesuffix("-400").removesuffix("-600") for f in pasta.glob("*.woff2")}
    assert fontes
    for fonte in fontes:
        aviso = (pasta / f"OFL-{fonte}.txt").read_text("utf-8").splitlines()[0]
        autores = aviso.removeprefix("Copyright ").split(" (")[0]
        assert autores in copyright_, fonte
    assert "License: OFL-1.1" in copyright_


def test_a_versao_tem_notas_para_a_release() -> None:
    assert f"## [{prometeu.__version__}]" in _ler("CHANGELOG.md")
