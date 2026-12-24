"""Parar o servidor no meio de uma leitura encerra o processo filho e o worker dele.

Antes, a leitura continuava por até 150 s depois de fechar a janela e ainda gravava a nota.
"""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import requisitar  # noqa: E402
from tests.support.pdf import TextLine, write_pdf  # noqa: E402

from prometeu.vault.layout import VaultLayout  # noqa: E402
from prometeu.web.server import ServidorWeb  # noqa: E402

PAGINAS = 300  # leva bem mais que os 5 s do teste em qualquer máquina do CI
_FILHO = "prometeu.web.upload"
_WORKER = "prometeu.worker"


def _processos() -> dict[int, tuple[int, str]]:
    """``{pid: (pid do pai, linha de comando)}`` de todos os processos visíveis."""
    if sys.platform == "win32":
        comando = [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-CimInstance Win32_Process | "
            '% { "$($_.ProcessId) $($_.ParentProcessId) $($_.CommandLine)" }',
        ]
    else:
        comando = ["ps", "-axww", "-o", "pid=,ppid=,command="]
    saida = subprocess.run(comando, capture_output=True, check=True).stdout  # noqa: S603
    achados = {}
    for linha in saida.decode("utf-8", "replace").splitlines():
        campos = linha.split(maxsplit=2)
        if len(campos) == 3 and "<defunct>" not in campos[2]:
            achados[int(campos[0])] = (int(campos[1]), campos[2])
    return achados


def _da_leitura(marca: str) -> set[int]:
    """Descendentes deste teste com essa marca (outra suíte pode rodar na mesma máquina)."""
    processos = _processos()
    familia = {os.getpid()}
    while novos := {p for p, (pai, _) in processos.items() if pai in familia} - familia:
        familia |= novos
    return {pid for pid in familia & processos.keys() if f"-m {marca}" in processos[pid][1]}


def _esperar(condicao: Callable[[], Any], prazo_s: float = 30.0) -> Any:
    fim = time.monotonic() + prazo_s
    while time.monotonic() < fim:
        if valor := condicao():
            return valor
        time.sleep(0.1)
    raise AssertionError("não aconteceu no prazo")


def _notas(vault: Path) -> list[Path]:
    return sorted((vault / "prometeu" / "documentos").rglob("*.md"))


@pytest.fixture(scope="module")
def pdf_grande(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    linhas = [
        TextLine(f"Linha {i} com texto sintético para a leitura demorar.", 72, 780 - 16 * i)
        for i in range(44)
    ]
    destino = tmp_path_factory.mktemp("pdf") / "grande.pdf"
    write_pdf(destino, [linhas] * PAGINAS)
    return destino.read_bytes()


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    pasta = tmp_path / "vault"
    pasta.mkdir()
    VaultLayout(pasta).ensure()
    return pasta


@pytest.fixture
def servidor(vault: Path) -> Iterator[ServidorWeb]:
    web = ServidorWeb(vault=vault, intervalo_entrada_s=0.1)
    web.iniciar()
    try:
        yield web
    finally:
        web.parar()


def _enviar(servidor: ServidorWeb, dados: bytes) -> None:
    resposta = requisitar(
        servidor,
        "POST",
        "/api/upload",
        corpo=dados,
        cabecalhos={"Content-Type": "application/octet-stream", "X-Prometeu-Nome": "grande.pdf"},
    )
    assert resposta.status == 202


def _parar_e_conferir(servidor: ServidorWeb, antes: set[int]) -> None:
    """Para com a leitura em andamento: filho e worker somem em até 5 s, sem gravar nota."""
    filho = _esperar(lambda: _da_leitura(_FILHO) - antes)
    worker = _esperar(lambda: _da_leitura(_WORKER) - antes)
    inicio = time.monotonic()
    servidor.parar()
    _esperar(lambda: not (filho | worker) & _processos().keys(), 5)
    assert time.monotonic() - inicio < 10  # folga para a consulta de processos do Windows
    assert _notas(servidor.vault) == []


@pytest.fixture
def antes() -> set[int]:
    return _da_leitura(_FILHO) | _da_leitura(_WORKER)


def test_parar_encerra_a_leitura_em_andamento(
    servidor: ServidorWeb, pdf_grande: bytes, antes: set[int]
) -> None:
    _enviar(servidor, pdf_grande)
    _parar_e_conferir(servidor, antes)


def test_a_leitura_pela_pasta_de_entrada_tambem_para(
    servidor: ServidorWeb, pdf_grande: bytes, antes: set[int]
) -> None:
    requisitar(servidor, "POST", "/api/entrada-automatica/ligar")
    (servidor.vault / "prometeu" / "_entrada" / "grande.pdf").write_bytes(pdf_grande)
    _parar_e_conferir(servidor, antes)


@pytest.mark.parametrize("pelo_envio", [True, False], ids=["envio", "pasta"])
def test_o_documento_interrompido_continua_em_entrada_e_e_lido_ao_abrir_de_novo(
    servidor: ServidorWeb, pdf_grande: bytes, antes: set[int], pelo_envio: bool
) -> None:
    requisitar(servidor, "POST", "/api/entrada-automatica/ligar")
    arquivo = servidor.vault / "prometeu" / "_entrada" / "grande.pdf"
    if pelo_envio:
        _enviar(servidor, pdf_grande)
    else:
        arquivo.write_bytes(pdf_grande)
    _parar_e_conferir(servidor, antes)
    assert arquivo.read_bytes() == pdf_grande

    lidos: list[str] = []

    def ingestor(_vault: Path, nome: str) -> dict[str, Any]:
        lidos.append(nome)
        return {"status": "ingested", "codigo": None, "nota": None}

    outro = ServidorWeb(vault=servidor.vault, ingestor=ingestor, intervalo_entrada_s=0.1)
    outro.iniciar()
    try:
        _esperar(lambda: lidos, 10)
        time.sleep(0.5)
        assert lidos == ["grande.pdf"]
    finally:
        outro.parar()


def test_nao_encerra_processo_alheio(
    servidor: ServidorWeb, pdf_grande: bytes, antes: set[int]
) -> None:
    # A linha de comando parece a da leitura: quem encerrasse pelo nome levaria este junto.
    alheio = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", "import time; time.sleep(60)", "-m", _FILHO, "de-outro"]
    )
    try:
        _enviar(servidor, pdf_grande)
        _esperar(lambda: len(_da_leitura(_FILHO) - antes) >= 2)
        _esperar(lambda: _da_leitura(_WORKER) - antes)
        servidor.parar()
        assert alheio.poll() is None
    finally:
        alheio.kill()
        alheio.wait()


def test_depois_de_parar_nenhuma_leitura_comeca(vault: Path, antes: set[int]) -> None:
    web = ServidorWeb(vault=vault)
    web.iniciar()
    web.parar()
    (vault / "prometeu" / "_entrada" / "a.pdf").write_bytes(b"%PDF-1.7 quebrado")
    web.upload._executar("tarde", "a.pdf")
    assert _da_leitura(_FILHO) - antes == set()
