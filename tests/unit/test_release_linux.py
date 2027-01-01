"""A release leva o instalador do Windows e o ``.deb``, com as duas somas no mesmo arquivo (PRO-10).

O workflow inteiro só roda quando o mantenedor publica. Aqui, os passos do job ``publicar`` rodam
como estão no ``release.yml``, com arquivos de mentira e um ``gh`` que só copia e anota.
"""

import contextlib
import hashlib
import io
import os
import re
import shlex
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from prometeu.application import atualizar
from prometeu.application.atualizacoes import SOMAS

RAIZ = Path(__file__).resolve().parents[2]
WORKFLOWS = RAIZ / ".github" / "workflows"
VERSAO = "0.4.0"
EXE = f"Prometeu-Setup-{VERSAO}.exe"
DEB = f"prometeu_{VERSAO}_amd64.deb"
ARTEFATOS = {"Prometeu-Setup-Windows": EXE, "Prometeu-Linux": DEB}

so_no_linux = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="o job publicar roda no Ubuntu"
)


def _job(nome: str) -> str:
    texto = (WORKFLOWS / "release.yml").read_text("utf-8")
    achado = re.search(rf"^  {nome}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", texto, re.M | re.S)
    assert achado, f"o release.yml precisa do job {nome!r}"
    return achado[1]


def _comandos(job: str) -> list[str]:
    """Os blocos ``run: |`` do job, na ordem."""
    return [
        textwrap.dedent(b) for b in re.findall(r"^        run: \|\n((?: {10}.*\n)+)", job, re.M)
    ]


@dataclass(frozen=True)
class _Publicacao:
    pasta: Path
    codigo: int
    saida: str

    @property
    def criadas(self) -> list[list[str]]:
        """Os argumentos de cada ``gh release create``."""
        registro = self.pasta / "gh.txt"
        linhas = registro.read_text("utf-8").splitlines() if registro.exists() else []
        return [shlex.split(x) for x in linhas if x.startswith("release create ")]


def _publicar(pasta: Path, *, faltando: str = "") -> _Publicacao:
    """Roda os passos de ``publicar`` em ordem e para no primeiro erro, como o GitHub."""
    bin_, artefatos, trabalho = pasta / "bin", pasta / "artefatos", pasta / "trabalho"
    trabalho.mkdir(parents=True)
    bin_.mkdir()
    for artefato, arquivo in ARTEFATOS.items():
        (artefatos / artefato).mkdir(parents=True)
        if artefato != faltando:
            (artefatos / artefato / arquivo).write_bytes(f"conteúdo de {arquivo}".encode() * 50)
    (trabalho / ".github").symlink_to(RAIZ / ".github")
    (bin_ / "python").write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n', "utf-8")
    (bin_ / "gh").write_text(
        textwrap.dedent(f"""\
            #!/bin/bash
            set -e
            printf '%q ' "$@" >> {shlex.quote(str(pasta / "gh.txt"))}
            echo >> {shlex.quote(str(pasta / "gh.txt"))}
            case "$1 $2" in
              "run download")
                [ "$3 $4 $6" = "4242 --name --dir" ]
                mkdir -p "$7"
                cp {shlex.quote(str(artefatos))}/"$5"/* "$7"/ ;;
              "release create") ;;
              *) exit 9 ;;
            esac
            """),
        "utf-8",
    )
    for comando in bin_.iterdir():
        comando.chmod(0o755)
    ambiente = {
        "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_RUN_ID": "4242",
        "GITHUB_SHA": "a" * 40,
        "VERSAO": VERSAO,
    }
    saida = ""
    for comando in _comandos(_job("publicar")):
        fim = subprocess.run(
            ["bash", "-e", "-c", comando],
            cwd=trabalho,
            env=ambiente,
            capture_output=True,
            text=True,
            check=False,
        )
        saida += fim.stdout + fim.stderr
        if fim.returncode:
            return _Publicacao(pasta, fim.returncode, saida)
    return _Publicacao(pasta, 0, saida)


def test_publicar_espera_os_dois_pacotes() -> None:
    linux = _job("pacote-linux")
    assert "uses: ./.github/workflows/app-linux.yml" in linux
    assert "needs: conferir" in linux
    assert "needs: [conferir, instalador, pacote-linux]" in _job("publicar")


def test_o_job_do_linux_da_as_permissoes_que_o_app_linux_pede() -> None:
    # faltando uma, o GitHub recusa o workflow antes de começar
    permissao = re.compile(r"^ +(\w+: (?:read|write))(?: #.*)?$", re.M)
    pedidas = set(permissao.findall((WORKFLOWS / "app-linux.yml").read_text("utf-8")))
    dadas = set(permissao.findall(_job("pacote-linux")))
    assert dadas == pedidas == {"contents: read", "actions: read"}


@so_no_linux
def test_o_mesmo_sha256sums_lista_os_dois_arquivos(tmp_path: Path) -> None:
    publicacao = _publicar(tmp_path)
    assert publicacao.codigo == 0, publicacao.saida
    pasta = tmp_path / "trabalho" / "saida"
    assert (pasta / SOMAS).read_text("utf-8").splitlines() == [
        f"{hashlib.sha256((pasta / nome).read_bytes()).hexdigest()}  {nome}" for nome in (EXE, DEB)
    ]


@so_no_linux
def test_a_release_recebe_os_dois_pacotes_e_as_somas(tmp_path: Path) -> None:
    publicacao = _publicar(tmp_path)
    assert publicacao.codigo == 0, publicacao.saida
    (criada,) = publicacao.criadas
    assert criada[2] == f"v{VERSAO}"
    assert criada[-3:] == [f"saida/{EXE}", f"saida/{DEB}", f"saida/{SOMAS}"]


@so_no_linux
@pytest.mark.parametrize("faltando", sorted(ARTEFATOS))
def test_sem_um_dos_pacotes_nada_e_publicado(tmp_path: Path, faltando: str) -> None:
    publicacao = _publicar(tmp_path, faltando=faltando)
    assert publicacao.codigo != 0
    assert publicacao.criadas == []


@so_no_linux
def test_o_atualizador_do_windows_acha_a_soma_dele_entre_duas(tmp_path: Path) -> None:
    """Quem está na 0.3.6 atualiza por este mesmo código e precisa aceitar a lista nova."""
    assert _publicar(tmp_path).codigo == 0
    publicados = tmp_path / "trabalho" / "saida"

    class Resposta(io.BytesIO):
        headers: dict[str, str] = {}

    @contextlib.contextmanager
    def abrir(url: str) -> Iterator[Any]:
        yield Resposta((publicados / url.rpartition("/")[2]).read_bytes())

    baixado = atualizar.baixar_instalador(VERSAO, tmp_path / "baixados", abrir=abrir)
    assert baixado.name == EXE
    assert baixado.read_bytes() == (publicados / EXE).read_bytes()
