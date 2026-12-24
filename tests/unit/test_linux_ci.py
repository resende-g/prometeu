"""O workflow que monta o ``.deb`` e o instala nas distribuições prometidas (PRO-9)."""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
WORKFLOW = RAIZ / ".github" / "workflows" / "app-linux.yml"


def _job(nome: str) -> str:
    texto = WORKFLOW.read_text("utf-8")
    achado = re.search(rf"^  {nome}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", texto, re.M | re.S)
    assert achado, f"o app-linux.yml precisa do job {nome!r}"
    return achado[1]


def test_instala_nas_tres_distribuicoes_com_imagem_fixada() -> None:
    job = _job("instalar")
    assert "needs: montar" in job
    assert "apps/linux/testar_pacote.sh" in job
    imagens = re.findall(r"imagem: (\S+)", job)
    nomes = [re.fullmatch(r"([a-z]+:[\d.]+)@sha256:[0-9a-f]{64}", imagem) for imagem in imagens]
    assert all(nomes), imagens
    assert [n[1] for n in nomes if n] == ["ubuntu:22.04", "ubuntu:24.04", "debian:12"]
    montar = (RAIZ / "apps" / "linux" / "montar.sh").read_text("utf-8")
    assert f'IMAGEM="{imagens[0]}"' in montar  # uma só imagem do 22.04 no projeto


def test_so_le_o_repositorio_e_pode_ser_chamado_pela_release() -> None:
    texto = WORKFLOW.read_text("utf-8")
    assert re.search(r"^permissions:\n  contents: read\njobs:", texto, re.M)
    assert "write" not in texto
    assert "secrets." not in texto
    for gatilho in ("workflow_dispatch:", "workflow_call:", "push:"):
        assert re.search(rf"^  {gatilho}$", texto, re.M), gatilho


def test_o_artefato_e_o_deb_que_o_montar_gera() -> None:
    job = _job("montar")
    assert "run: ./apps/linux/montar.sh" in job
    assert "name: Prometeu-Linux" in job
    assert "path: build/linux/prometeu_*_amd64.deb" in job
    assert "if-no-files-found: error" in job
    assert "--name Prometeu-Linux" in _job("instalar")
