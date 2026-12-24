"""Pacote ``.deb`` do Linux: fontes fixadas, nada roda como administrador, comando isolado."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

LINUX = Path(__file__).resolve().parents[2] / "apps" / "linux"
PYTHON_DO_PACOTE = "/opt/prometeu/python/bin/python3"


def _montar() -> str:
    """``montar.sh`` sem comentários e com as linhas continuadas juntas."""
    texto = (LINUX / "montar.sh").read_text("utf-8").replace("\\\n", " ")
    return "\n".join(x for x in texto.splitlines() if not x.lstrip().startswith("#"))


def _variavel(nome: str) -> str:
    achado = re.search(rf'^{nome}="([^"]+)"$', _montar(), re.MULTILINE)
    assert achado, f"{nome} não está em montar.sh"
    return achado[1]


def _controle() -> dict[str, str]:
    texto = re.sub(r"\n[ \t]+", " ", (LINUX / "debian" / "control").read_text("utf-8"))
    return {
        campo: valor.strip()
        for campo, _, valor in (linha.partition(":") for linha in texto.splitlines() if linha)
    }


def test_python_vem_de_fonte_fixada_com_sha256() -> None:
    assert re.fullmatch(r"3\.13\.\d+", _variavel("PYTHON_VERSAO"))
    assert re.fullmatch(r"\d{8}", _variavel("PYTHON_EDICAO"))
    assert re.fullmatch(r"[0-9a-f]{64}", _variavel("PYTHON_SHA256"))
    assert _variavel("PYTHON_URL").startswith(
        "https://github.com/astral-sh/python-build-standalone/releases/download/"
    )
    assert re.search(r'echo "\$PYTHON_SHA256  \S+" \| sha256sum --check', _montar())


def test_a_imagem_de_montagem_e_fixada_por_digest() -> None:
    assert re.fullmatch(r"ubuntu:22\.04@sha256:[0-9a-f]{64}", _variavel("IMAGEM"))


def test_o_pip_so_instala_o_que_tem_hash_ou_foi_montado_ali() -> None:
    linhas = [x for x in _montar().splitlines() if re.search(r"-m pip (install|wheel)\b", x)]
    assert linhas
    for linha in linhas:
        assert "--require-hashes" in linha or "--no-index" in linha, linha
        if " wheel " in linha:
            assert "--no-build-isolation" in linha, linha


def test_as_licencas_guardadas_sao_da_mesma_edicao_do_python() -> None:
    primeira = (LINUX / "licencas-do-python.txt").read_text("utf-8").splitlines()[0]
    assert f"{_variavel('PYTHON_VERSAO')}+{_variavel('PYTHON_EDICAO')}" in primeira


def test_control_pede_webkitgtk_4_1_e_certificados() -> None:
    controle = _controle()
    assert (controle["Package"], controle["Architecture"]) == ("prometeu", "amd64")
    pedidos = {re.split(r"[ (]", x.strip())[0] for x in controle["Depends"].split(",")}
    assert {"gir1.2-webkit2-4.1", "gir1.2-gtk-3.0", "ca-certificates"} <= pedidos


def test_o_pacote_nao_tem_scripts_que_rodam_como_administrador() -> None:
    assert {p.name for p in (LINUX / "debian").iterdir()} == {"control", "copyright"}
    assert not re.search(r"\b(preinst|postinst|prerm|postrm|triggers)\b", _montar())


@pytest.mark.skipif(sys.platform == "win32", reason="o comando é um script de sh")
def test_o_comando_ignora_pythonpath_e_a_pasta_atual(tmp_path: Path) -> None:
    comando = (LINUX / "prometeu").read_text("utf-8")
    assert comando.count(PYTHON_DO_PACOTE) == 1
    copia = tmp_path / "comando"
    copia.write_text(comando.replace(PYTHON_DO_PACOTE, sys.executable), "utf-8")
    for pasta in ("atual", "caminho"):
        (tmp_path / pasta).mkdir()
        for modulo in ("prometeu", "argparse"):
            (tmp_path / pasta / f"{modulo}.py").write_text("print('INTRUSO')\n", "utf-8")
    fim = subprocess.run(
        ["sh", str(copia), "--help"],
        cwd=tmp_path / "atual",
        env=os.environ | {"PYTHONPATH": str(tmp_path / "caminho")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert "INTRUSO" not in fim.stdout + fim.stderr
