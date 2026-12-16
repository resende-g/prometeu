"""Ferramenta MCP `ingerir`: só um nome simples em `_entrada/`, via `IngestPipeline` (H7)."""

import json
from pathlib import Path

import pytest

from prometeu.document.contracts import InputError
from prometeu.document.ingest import FileOutcome, IngestRequest, IngestResult, IngestStatus
from prometeu.mcp.ferramentas import chamar_ferramenta, listar_ferramentas
from prometeu.mcp.tools.ingestao import ingerir_arquivo
from prometeu.vault.layout import VaultLayout


class _PipelineFalso:
    def __init__(self, resultado: IngestResult) -> None:
        self.resultado = resultado
        self.pedidos: list[IngestRequest] = []

    def run(self, request: IngestRequest) -> IngestResult:
        self.pedidos.append(request)
        return self.resultado


def _vault_com_entrada(tmp_path: Path, nome: str = "a.pdf") -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    VaultLayout(vault).ensure()
    VaultLayout(vault).entrada_path(nome).write_bytes(b"%PDF-1.4\n%%EOF\n")
    return vault


@pytest.mark.parametrize(
    "nome", ["../a.pdf", "sub/a.pdf", "sub\\a.pdf", "..", ".", "", "a\x00.pdf", "/etc/passwd"]
)
def test_validar_nome_recusa_barra_pontos(tmp_path: Path, nome: str) -> None:
    with pytest.raises(InputError) as erro:
        ingerir_arquivo(nome, tmp_path / "vault")
    assert erro.value.code == "MCP_INGEST_NAME_INVALID"


def test_recusa_arquivo_fora_de_entrada(tmp_path: Path) -> None:
    vault = _vault_com_entrada(tmp_path)
    (vault / "fora.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    with pytest.raises(InputError) as erro:
        ingerir_arquivo("fora.pdf", vault)
    assert erro.value.code == "MCP_INGEST_NAME_INVALID"


def test_reaproveita_ingest_pipeline_com_o_arquivo_de_entrada(tmp_path: Path) -> None:
    vault = _vault_com_entrada(tmp_path)
    resultado = IngestResult(
        (FileOutcome("a.pdf", IngestStatus.INGESTED, Path("prometeu/notas/a.md")),),
        single_file=True,
    )
    pipeline = _PipelineFalso(resultado)
    corpo = ingerir_arquivo("a.pdf", vault, pipeline=pipeline)
    assert len(pipeline.pedidos) == 1
    assert pipeline.pedidos[0].inputs == (VaultLayout(vault).entrada_path("a.pdf"),)
    assert pipeline.pedidos[0].vault == vault
    assert corpo["status"] == "ingested"
    assert corpo["nota"] == "prometeu/notas/a.md"


def test_chamar_ferramenta_ingerir_desligado() -> None:
    resposta = chamar_ferramenta(None, "ingerir", {"nome": "a.pdf"})  # type: ignore[arg-type]
    assert resposta.isError is True
    assert json.loads(resposta.conteudo)["codigo"] == "MCP_INGEST_DISABLED"


def test_chamar_ferramenta_ingerir_nome_invalido(tmp_path: Path) -> None:
    resposta = chamar_ferramenta(
        None,  # type: ignore[arg-type]
        "ingerir",
        {"nome": "../a.pdf"},
        vault=tmp_path,
        permitir_ingestao=True,
    )
    assert resposta.isError is True
    assert json.loads(resposta.conteudo)["codigo"] == "MCP_INGEST_NAME_INVALID"


def test_listar_ferramentas_ingerir_so_com_flag() -> None:
    sem = {f.name for f in listar_ferramentas(permitir_ingestao=False)}
    com = {f.name: f for f in listar_ferramentas(permitir_ingestao=True)}
    assert "ingerir" not in sem
    assert com["ingerir"].readOnlyHint is False
    assert all(f.readOnlyHint for n, f in com.items() if n != "ingerir")
