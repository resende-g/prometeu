"""Ingestão automática pelo servidor de verdade: rotas, processo filho e nota no vault."""

import sys
import time
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import requisitar, servidor_web  # noqa: E402
from tests.support.docx import paragraph, write_docx  # noqa: E402

ROTA = "/api/entrada-automatica"


def _docx(pasta: Path, texto: str) -> bytes:
    return write_docx(pasta / "origem.docx", paragraph(texto)).read_bytes()


def _esperar(servidor: Any, pronto: Any, prazo_s: float = 60.0) -> dict[str, Any]:
    fim = time.monotonic() + prazo_s
    while time.monotonic() < fim:
        estado: dict[str, Any] = requisitar(servidor, "GET", ROTA).json()
        if pronto(estado):
            return estado
        time.sleep(0.1)
    raise AssertionError("a entrada automática não terminou no prazo")


def test_ligar_soltar_um_arquivo_vira_nota(tmp_path: Path) -> None:
    with servidor_web(tmp_path, intervalo_entrada_s=0.1) as servidor:
        inicial = requisitar(servidor, "GET", ROTA)
        assert inicial.status == 200 and inicial.json()["ligada"] is False
        ligada = requisitar(servidor, "POST", f"{ROTA}/ligar")
        assert ligada.status == 200 and ligada.json()["ligada"] is True
        entrada = servidor.vault / "prometeu" / "_entrada"
        dados = _docx(tmp_path, "Cláusula única do contrato.")
        (entrada / "contrato.docx").write_bytes(dados)
        (entrada / "ruim.pdf").write_bytes(b"%PDF-1.7 quebrado")
        estado = _esperar(servidor, lambda e: e["convertidas"] and e["total_falhas"])
        nota = servidor.vault / estado["recentes"][0]["nota"]
        assert "Cláusula única" in nota.read_text("utf-8")
        assert (entrada / "contrato.docx").read_bytes() == dados
        assert estado["falhas"][0]["nome"] == "ruim.pdf"
        assert requisitar(servidor, "POST", f"{ROTA}/desligar").json()["ligada"] is False


def test_o_upload_com_a_entrada_ligada_e_lido_uma_vez_so(tmp_path: Path) -> None:
    lidos: list[str] = []

    def ingestor(vault: Path, nome: str) -> dict[str, Any]:
        lidos.append(nome)
        time.sleep(0.3)
        return {"status": "ingested", "codigo": None, "nota": None}

    with servidor_web(tmp_path, ingestor=ingestor, intervalo_entrada_s=0.05) as servidor:
        requisitar(servidor, "POST", f"{ROTA}/ligar")
        envio = requisitar(
            servidor,
            "POST",
            "/api/upload",
            cabecalhos={
                "Content-Type": "application/octet-stream",
                "X-Prometeu-Nome": "enviado.docx",
            },
            corpo=_docx(tmp_path, "Texto."),
        )
        assert envio.status == 202
        (servidor.vault / "prometeu" / "_entrada" / "solto.pdf").write_bytes(b"%PDF-")
        _esperar(servidor, lambda e: e["convertidas"] == 1)
        time.sleep(0.3)
    assert lidos == ["enviado.docx", "solto.pdf"]


@pytest.mark.parametrize(
    ("metodo", "caminho", "permitido"),
    [
        ("POST", ROTA, "GET, HEAD"),
        ("GET", f"{ROTA}/ligar", "POST"),
        ("GET", f"{ROTA}/desligar", "POST"),
        ("GET", f"{ROTA}/tentar", "POST"),
    ],
)
def test_metodo_errado_e_405(tmp_path: Path, metodo: str, caminho: str, permitido: str) -> None:
    with servidor_web(tmp_path) as servidor:
        resposta = requisitar(servidor, metodo, caminho)
        assert resposta.status == 405
        assert resposta.cabecalhos["allow"] == permitido
        assert requisitar(servidor, "GET", ROTA).json()["ligada"] is False
