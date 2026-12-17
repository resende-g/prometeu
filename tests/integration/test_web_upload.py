"""Upload do app web (I7): POST /api/upload e GET /api/ingestoes/<id> por HTTP real."""

import sys
import time
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import enviar_bruto, requisitar, servidor_web  # noqa: E402
from tests.support.docx import paragraph, write_docx  # noqa: E402
from tests.support.pdf import TextLine, write_pdf  # noqa: E402

_MIB = 1024 * 1024
_CABECALHOS = {"Content-Type": "application/octet-stream", "X-Prometeu-Nome": "contrato.docx"}


def _docx(pasta: Path) -> bytes:
    caminho = write_docx(pasta / "origem.docx", paragraph("Cláusula única do contrato."))
    return caminho.read_bytes()


def _esperar(servidor: Any, id_: str, prazo_s: float = 60.0) -> dict[str, Any]:
    fim = time.monotonic() + prazo_s
    while time.monotonic() < fim:
        estado = requisitar(servidor, "GET", f"/api/ingestoes/{id_}").json()
        if estado["estado"] in ("concluida", "falhou"):
            return estado
        time.sleep(0.1)
    raise AssertionError("a ingestão não terminou no prazo")


def test_upload_deposita_entrada_ingestao(tmp_path: Path) -> None:
    dados = _docx(tmp_path)

    with servidor_web(tmp_path) as servidor:
        envio = requisitar(servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=dados)
        assert envio.status == 202
        assert set(envio.json()) == {"id"}
        estado = _esperar(servidor, envio.json()["id"])
        vault = servidor.vault

    assert estado["estado"] == "concluida"
    assert estado["nota"].startswith("prometeu/documentos/")
    assert (vault / "prometeu" / "_entrada" / "contrato.docx").read_bytes() == dados
    assert (vault / estado["nota"]).is_file()


def test_upload_50mib_formato_conteudo(tmp_path: Path) -> None:
    limite = 50 * _MIB
    pdf = write_pdf(tmp_path / "a.pdf", [[TextLine("Texto.", 72, 730)]], {"Title": "Obra"})
    cabecalhos = {"Content-Type": "application/octet-stream", "X-Prometeu-Nome": "x.pdf"}

    with servidor_web(tmp_path) as servidor:
        # o tamanho é decidido só pelo cabeçalho: 413 sem o servidor ler corpo
        cru = enviar_bruto(
            servidor,
            (
                "POST /api/upload HTTP/1.1\r\n"
                f"Host: {servidor.host}:{servidor.porta}\r\n"
                f"X-Prometeu-Token: {servidor.token}\r\n"
                "Content-Type: application/octet-stream\r\n"
                "X-Prometeu-Nome: x.pdf\r\n"
                f"Content-Length: {limite + 1}\r\n\r\n"
            ).encode(),
        )
        # formato vem do conteúdo: o nome diz .pdf, os bytes não
        texto = requisitar(
            servidor, "POST", "/api/upload", cabecalhos=cabecalhos, corpo=b"isto nao e um pdf"
        )
        verdadeiro = requisitar(
            servidor, "POST", "/api/upload", cabecalhos=cabecalhos, corpo=pdf.read_bytes()
        )

    assert cru.startswith(b"HTTP/1.1 413")
    assert texto.status == 415
    assert texto.json()["codigo"] == "WEB_REQUEST_INVALID"
    assert verdadeiro.status == 202


def test_segunda_ingestao_enquanto_a_primeira_roda_e_429(tmp_path: Path) -> None:
    dados = _docx(tmp_path)
    with servidor_web(tmp_path) as servidor:
        primeira = requisitar(servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=dados)
        segunda = requisitar(servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=dados)
        _esperar(servidor, primeira.json()["id"])
        terceira = requisitar(servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=dados)

    assert primeira.status == 202
    assert segunda.status == 429
    assert segunda.json()["codigo"] == "WEB_BUSY"
    assert terceira.status == 202  # liberou ao terminar


def test_mesmo_nome_nao_sobrescreve_o_arquivo_anterior(tmp_path: Path) -> None:
    dados = _docx(tmp_path)
    with servidor_web(tmp_path) as servidor:
        for _ in range(2):
            envio = requisitar(servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=dados)
            assert envio.status == 202
            _esperar(servidor, envio.json()["id"])
        entrada = servidor.vault / "prometeu" / "_entrada"
        nomes = sorted(p.name for p in entrada.iterdir())

    assert len(nomes) == 2
    assert "contrato.docx" in nomes


@pytest.mark.parametrize(
    "nome",
    [None, "", "../x.pdf", "a/b.pdf", "a\\b.pdf", "CON.pdf", "%2e%2e%2fx.pdf", "x" * 300 + ".pdf"],
    ids=[
        "ausente",
        "vazio",
        "traversal",
        "barra",
        "barra_invertida",
        "reservado",
        "codificado",
        "longo",
    ],
)
def test_nome_invalido_e_400(tmp_path: Path, nome: str | None) -> None:
    cabecalhos = {"Content-Type": "application/octet-stream"}
    if nome is not None:
        cabecalhos["X-Prometeu-Nome"] = nome
    with servidor_web(tmp_path) as servidor:
        resposta = requisitar(
            servidor, "POST", "/api/upload", cabecalhos=cabecalhos, corpo=b"%PDF-1.4"
        )
        entrada = servidor.vault / "prometeu" / "_entrada"
        depositados = list(entrada.iterdir()) if entrada.exists() else []

    assert resposta.status == 400
    assert resposta.json()["codigo"] == "WEB_REQUEST_INVALID"
    assert not depositados


def test_ingestao_inexistente_e_404_e_metodos_errados_sao_405(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        desconhecida = requisitar(servidor, "GET", "/api/ingestoes/nao-existe")
        sem_id = requisitar(servidor, "GET", "/api/ingestoes/")
        upload_get = requisitar(servidor, "GET", "/api/upload")
        ingestao_post = requisitar(servidor, "POST", "/api/ingestoes/x", corpo=b"")

    assert desconhecida.status == 404
    assert desconhecida.json()["codigo"] == "WEB_NOT_FOUND"
    assert sem_id.status == 404
    assert upload_get.status == 405
    assert upload_get.cabecalhos["allow"] == "POST"
    assert ingestao_post.status == 405


def test_falha_do_ingestor_vira_estado_falhou_com_codigo(tmp_path: Path) -> None:
    def ingestor(vault: Path, nome: str) -> dict[str, Any]:
        return {"status": "failed", "codigo": "ZIP_LIMIT", "nota": None}

    with servidor_web(tmp_path, ingestor=ingestor) as servidor:
        envio = requisitar(
            servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=_docx(tmp_path)
        )
        estado = _esperar(servidor, envio.json()["id"], prazo_s=10)

    assert estado == {"estado": "falhou", "codigo": "ZIP_LIMIT"}


def test_excecao_do_ingestor_nao_vaza_texto(tmp_path: Path) -> None:
    def ingestor(vault: Path, nome: str) -> dict[str, Any]:
        raise RuntimeError("SEGREDO-DO-DOCUMENTO")

    with servidor_web(tmp_path, ingestor=ingestor) as servidor:
        envio = requisitar(
            servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=_docx(tmp_path)
        )
        estado = _esperar(servidor, envio.json()["id"], prazo_s=10)

    assert estado == {"estado": "falhou", "codigo": "INGEST_FAILED"}
