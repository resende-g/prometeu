"""Testes de segurança T17: texto de documento em log.

Logs só com código, contagem, âncora; o texto canário do corpus não pode aparecer.

O canário ``CANARIO_PROMETEU_NAO_VAZA_2026_12_14`` entra num vault sintético (título e corpo
de uma nota de documento, corpo de uma nota do usuário, alvo de um wikilink quebrado e uma
nota que não é UTF-8) e é passado por indexador, consultas, MCP e web. Afirma-se a ausência
dele em stdout, stderr, registros de ``logging`` (nível DEBUG) e na tabela ``diagnosticos``.

No MCP, o stdout carrega o resultado das ferramentas (dado do vault, por desenho): ali só se
exige que a resposta de **erro** não repita o texto da requisição.
"""

import logging
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from io import StringIO
from pathlib import Path

import pytest
from seg_apoio import (
    CANARIO,
    conversar_mcp,
    encerrar,
    escrever_nota_usuario,
    linhas_jsonrpc_restantes,
    requisitar,
    servidor_web,
    vault_sintetico,
)
from tests.support.pdf import TextLine, write_pdf

from prometeu.application.ingest import IngestPipeline
from prometeu.document.contracts import InputError
from prometeu.document.ingest import IngestRequest, IngestResult, IngestStatus


@contextmanager
def _capturar_logs() -> Iterator[StringIO]:
    """Captura tudo que o logger ``prometeu`` (e filhos) emitir, em nível DEBUG."""
    fluxo = StringIO()
    handler = logging.StreamHandler(fluxo)
    logger = logging.getLogger("prometeu")
    nivel_anterior = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield fluxo
    finally:
        logger.removeHandler(handler)
        logger.setLevel(nivel_anterior)


def _pdf_com_canario(pasta: Path, canario: str) -> Path:
    return write_pdf(
        pasta / "doc.pdf",
        [[TextLine("Capítulo 1", 72, 770, 20, bold=True), TextLine(canario, 72, 730)]],
        {"Title": "Obra"},
    )


def _vault_hostil_com_canario(tmp_path: Path) -> Path:
    """Vault com o canário em dado válido e em situações que geram diagnósticos."""
    vault = vault_sintetico(tmp_path, canario=True)
    escrever_nota_usuario(vault, "Link quebrado.md", f"Veja [[Alvo inexistente {CANARIO}]].\n")
    (vault / "Nao utf8.md").write_bytes(b"\xff\xfe# " + CANARIO.encode() + b"\n")
    return vault


def _textos_dos_diagnosticos(db: Path) -> tuple[set[str], str]:
    """(códigos, texto concatenado de todas as colunas) da tabela ``diagnosticos``."""
    conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        linhas = conexao.execute(
            "SELECT codigo, severidade, ancora, contagem FROM diagnosticos"
        ).fetchall()
    finally:
        conexao.close()
    return {linha[0] for linha in linhas}, " ".join(str(c) for linha in linhas for c in linha)


class TestLogsSemTextoDocumento:
    """Logs nunca contêm texto de documento (já vale hoje)."""

    def test_ingestao_logs_nao_contem_texto_canario(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        canario = "CANARIO-SECRETO-UNICO-12345"
        pdf = _pdf_com_canario(tmp_path, canario)

        with _capturar_logs() as fluxo:
            resultado = IngestPipeline().run(IngestRequest((pdf,), vault))

        # o canário realmente passou pelo pipeline (senão o teste seria vazio)
        assert resultado.files[0].status is IngestStatus.INGESTED
        nota = vault / str(resultado.files[0].note)
        assert canario in nota.read_text(encoding="utf-8")
        # ...e não vazou para logs, saída padrão/erro nem para o resultado
        saida = capfd.readouterr()
        assert canario not in fluxo.getvalue()
        assert canario not in saida.out + saida.err
        assert canario not in repr(resultado)

    def test_erros_ingestao_logs_nao_contem_caminho_absoluto(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        pdf = entrada / "doc.pdf"
        pdf.write_bytes(b"nao e pdf")

        with _capturar_logs() as fluxo:
            resultado: IngestResult = IngestPipeline().run(IngestRequest((pdf,), vault))

        assert resultado.files[0].status is IngestStatus.FAILED
        logs = fluxo.getvalue()
        for texto in (logs, repr(resultado)):
            assert str(vault.absolute()) not in texto
            assert str(pdf.absolute()) not in texto

    def test_diagnosticos_nao_contem_texto_documento(self) -> None:
        from prometeu.conversion.safe_xml import parse_xml
        from prometeu.document.contracts import ExtractionError

        segredo = "SEGREDO-NO-XML"
        xml = f"<a>{segredo}</b>".encode()  # malformado: o parser recusa

        with _capturar_logs() as fluxo:
            with pytest.raises(ExtractionError) as caught:
                parse_xml(xml, max_bytes=1000)

        assert segredo not in fluxo.getvalue()
        assert segredo not in str(caught.value)


class TestLogsSegurosIndexadorEConsultas:
    """Indexador e consultas (gate G): o canário passa pelo código e não sai em log."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 indexador não loga texto de documento")
    def test_indexador_nao_vaza_canario(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
    ) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = _vault_hostil_com_canario(tmp_path)
        caplog.set_level(logging.DEBUG)

        avisos = indexar_vault(vault)

        db = vault / ".prometeu" / "indice.sqlite"
        codigos, texto_diagnosticos = _textos_dos_diagnosticos(db)
        assert {"LINK_TARGET_MISSING", "INDEX_NOTE_SKIPPED"} <= codigos  # o canário foi exercitado
        conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            titulo = conexao.execute("SELECT titulo FROM nos WHERE id = 'doc-11111111'").fetchone()
        finally:
            conexao.close()
        assert CANARIO in titulo[0]  # chegou ao índice como dado
        saida = capfd.readouterr()
        for texto in (caplog.text, saida.out, saida.err, texto_diagnosticos, repr(avisos)):
            assert CANARIO not in texto

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas não logam nem ecoam texto")
    def test_consultas_nao_vazam_canario_em_log_nem_em_erro(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.indexer import indexar_vault

        vault = _vault_hostil_com_canario(tmp_path)
        indexar_vault(vault)
        caplog.set_level(logging.DEBUG)
        consultas = ConsultasSQLite(vault / ".prometeu" / "indice.sqlite")

        encontrados = consultas.buscar(CANARIO, limite=10)
        assert encontrados.itens  # o canário é dado legítimo na resposta de sucesso
        consultas.ler_nota("doc-11111111")
        consultas.vizinhanca("doc-11111111", saltos=1)
        mensagens: list[str] = []
        for chamada in (
            lambda: consultas.ler_nota(f"doc-{CANARIO}"),  # id malformado
            lambda: consultas.vizinhanca(f"x'{CANARIO}", saltos=1),
            lambda: consultas.buscar("a", cursor=CANARIO),  # cursor ilegível
        ):
            with pytest.raises(InputError) as caught:
                chamada()
            mensagens.append(str(caught.value))

        saida = capfd.readouterr()
        for texto in (caplog.text, saida.out, saida.err, *mensagens):
            assert CANARIO not in texto


class TestLogsSegurosMCP:
    """MCP (gate H): logs só no stderr e sem texto de documento."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 MCP não loga texto de documento")
    def test_mcp_nao_vaza_canario_em_stderr_nem_em_resposta_de_erro(self, tmp_path: Path) -> None:
        vault = _vault_hostil_com_canario(tmp_path)
        arquivo_stderr = tmp_path / "stderr.log"  # arquivo, não pipe: sem risco de travar cheio
        with arquivo_stderr.open("wb") as stderr_do_filho:
            proc = subprocess.Popen(
                [sys.executable, "-m", "prometeu", "mcp", "serve", "--vault", str(vault)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr_do_filho,
            )
        try:
            respostas = conversar_mcp(
                proc,
                [
                    ("tools/call", {"name": "buscar", "arguments": {"consulta": CANARIO}}),
                    ("tools/call", {"name": "ler_nota", "arguments": {"id": f"doc-{CANARIO}"}}),
                    (
                        "tools/call",
                        {"name": "buscar", "arguments": {"consulta": "a", "cursor": CANARIO}},
                    ),
                ],
            )
            assert proc.stdin is not None
            proc.stdin.close()
            linhas_jsonrpc_restantes(proc)
        finally:
            encerrar(proc)
        stderr = arquivo_stderr.read_bytes()

        sucesso, erro_id, erro_cursor = respostas[1:]
        assert sucesso["result"].get("isError") is not True
        for erro in (erro_id, erro_cursor):
            assert erro["result"]["isError"] is True
            assert CANARIO not in str(erro)
        assert CANARIO.encode() not in stderr


class TestLogsSegurosWeb:
    """Web (gate I): erros HTTP e log de acesso sem texto de documento."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 erro HTTP só com código e mensagem fixa")
    def test_erro_http_e_log_nao_contem_canario(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
    ) -> None:
        caplog.set_level(logging.DEBUG)
        with servidor_web(tmp_path, indexar=True, canario=True) as servidor:
            respostas = [
                requisitar(servidor, "GET", f"/api/buscar?q={CANARIO}&cursor={CANARIO}"),
                requisitar(servidor, "GET", f"/api/no/doc-{CANARIO}"),
                requisitar(servidor, "GET", "/api/no/doc-deadbeef"),
                requisitar(servidor, "GET", f"/api/anexo/{CANARIO}/{CANARIO}.png"),
                requisitar(
                    servidor,
                    "GET",
                    "/api/config",
                    cabecalhos={"X-Prometeu-Token": CANARIO},
                    token=False,
                ),
                requisitar(
                    servidor,
                    "POST",
                    "/api/upload",
                    cabecalhos={
                        "Content-Type": "application/octet-stream",
                        "X-Prometeu-Nome": f"{CANARIO}.pdf",
                    },
                    corpo=f"{CANARIO} nao e um documento".encode(),
                ),
            ]
        for resposta in respostas:
            assert 400 <= resposta.status < 500
            corpo = resposta.json()
            assert set(corpo) == {"codigo", "mensagem"}  # sem pilha e sem eco
            assert CANARIO not in resposta.corpo.decode("utf-8")
        saida = capfd.readouterr()
        for texto in (caplog.text, saida.out, saida.err):
            assert CANARIO not in texto
