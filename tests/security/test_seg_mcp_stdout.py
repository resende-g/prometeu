"""Testes de segurança T21: log no stdout corrompe o protocolo MCP.

Logs só em stderr; o teste do cliente real falha se o stdout tiver lixo.

Toda interação com subprocesso tem prazo (leitura por linha com ``timeout``) e o filho é
encerrado em ``finally`` (``terminate`` e, se preciso, ``kill``). Nada espera EOF de um
servidor vivo: o stdout só é lido até o fim depois de fechar o stdin do servidor.
"""

import ast
import asyncio
import logging
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import (
    conversar_mcp,
    encerrar,
    linhas_jsonrpc_restantes,
    semear_grafo,
    vault_sintetico,
)
from tests.support.pdf import TextLine, write_pdf

from prometeu.vault.layout import VaultLayout

_FERRAMENTAS = {
    "buscar",
    "ler_nota",
    "vizinhanca",
    "caminho",
    "listar_entidades",
    "listar_tags",
    "estatisticas",
}
_RAIZ_MCP = Path(__file__).resolve().parents[2] / "src" / "prometeu" / "mcp"


def _iniciar_servidor(vault: Path, stderr: Any, *argumentos: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-m", "prometeu", "mcp", "serve", "--vault", str(vault), *argumentos],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=stderr,
    )


class TestHarnessDoCliente:
    """O cliente de teste realmente acusa lixo no stdout (já vale hoje)."""

    _SERVIDOR_COM_LIXO = textwrap.dedent(
        """\
        import json, sys
        sys.stdin.readline()
        print("log acidental no stdout", flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}), flush=True)
        """
    )

    def test_cliente_falha_quando_o_servidor_imprime_lixo_no_stdout(self) -> None:
        proc = subprocess.Popen(
            [sys.executable, "-c", self._SERVIDOR_COM_LIXO],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            with pytest.raises(AssertionError, match="lixo no stdout"):
                conversar_mcp(proc, [], prazo_s=5.0)
        finally:
            encerrar(proc)

    def test_cliente_nao_trava_com_servidor_mudo(self) -> None:
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            with pytest.raises(AssertionError, match="não respondeu"):
                conversar_mcp(proc, [], prazo_s=0.3)
        finally:
            encerrar(proc)
        assert proc.poll() is not None  # o filho foi encerrado, não ficou órfão


class TestMcpStdoutLimpo:
    """MCP (gate H): stdout só carrega JSON-RPC."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 logs só no stderr")
    def test_servidor_mcp_stdout_so_jsonrpc_e_stderr_com_logs(self, tmp_path: Path) -> None:
        vault = vault_sintetico(tmp_path)
        arquivo_stderr = tmp_path / "stderr.log"
        with arquivo_stderr.open("wb") as stderr_do_filho:
            proc = _iniciar_servidor(vault, stderr_do_filho)
        try:
            respostas = conversar_mcp(proc, [])
            assert respostas[0]["result"]["serverInfo"]["name"]
            assert proc.stdin is not None
            proc.stdin.close()
            assert linhas_jsonrpc_restantes(proc) == []  # nada além das respostas lidas
        finally:
            encerrar(proc)
        assert arquivo_stderr.read_bytes().strip()  # o servidor loga, e só no stderr

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4 ferramentas não imprimem no stdout")
    def test_ferramentas_mcp_nao_imprimem_no_stdout(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        from prometeu.mcp.tools.leitura import buscar

        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_grafo(db, nos=10)
        consultas = ConsultasSQLite(db)

        buscar(consultas, consulta="Documento", limite=10)

        assert capfd.readouterr().out == ""

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir não imprime no stdout")
    def test_ingerir_nao_imprime_no_stdout(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        from prometeu.mcp.tools.ingestao import ingerir_arquivo

        vault = tmp_path / "vault"
        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        pdf = write_pdf(
            layout.entrada_path("teste.pdf"),
            [[TextLine("Capítulo 1", 72, 770, 20, bold=True), TextLine("Texto.", 72, 730)]],
            {"Title": "Obra"},
        )
        assert pdf.is_file()

        ingerir_arquivo("teste.pdf", vault)

        assert capfd.readouterr().out == ""


class TestMcpClienteReal:
    """Servidor MCP real em subprocesso, com prazo e encerramento garantido (gate H)."""

    @pytest.mark.xfail(strict=True, reason="gate H: H8 stdout limpo após initialize e tools/list")
    def test_stdout_limpo_apos_initialize_e_listar_ferramentas(self, tmp_path: Path) -> None:
        vault = vault_sintetico(tmp_path)
        arquivo_stderr = tmp_path / "stderr.log"
        with arquivo_stderr.open("wb") as stderr_do_filho:
            proc = _iniciar_servidor(vault, stderr_do_filho)
        try:
            respostas = conversar_mcp(
                proc,
                [
                    ("tools/list", {}),
                    ("tools/call", {"name": "estatisticas", "arguments": {}}),
                ],
            )
            ferramentas = respostas[1]["result"]["tools"]
            assert {f["name"] for f in ferramentas} == _FERRAMENTAS  # sem `ingerir` por padrão
            assert all(f["annotations"]["readOnlyHint"] is True for f in ferramentas)
            assert proc.stdin is not None
            proc.stdin.close()
            assert linhas_jsonrpc_restantes(proc) == []
            assert proc.returncode == 0
        finally:
            encerrar(proc)

    @pytest.mark.xfail(strict=True, reason="gate H: H7/H8 ingerir não suja o stdout")
    def test_ingerir_via_protocolo_mantem_stdout_limpo(self, tmp_path: Path) -> None:
        vault = vault_sintetico(tmp_path)
        write_pdf(
            VaultLayout(vault).entrada_path("teste.pdf"),
            [[TextLine("Capítulo 1", 72, 770, 20, bold=True), TextLine("Texto.", 72, 730)]],
            {"Title": "Obra"},
        )
        proc = _iniciar_servidor(vault, subprocess.DEVNULL, "--permitir-ingestao")
        try:
            respostas = conversar_mcp(
                proc,
                [("tools/call", {"name": "ingerir", "arguments": {"nome": "teste.pdf"}})],
                prazo_s=30.0,
            )
            assert respostas[1]["result"].get("isError") is not True
            assert proc.stdin is not None
            proc.stdin.close()
            assert linhas_jsonrpc_restantes(proc) == []
        finally:
            encerrar(proc)

    @pytest.mark.xfail(strict=True, reason="gate H: H8 cliente real do SDK (ClientSession)")
    def test_clientsession_do_sdk_nao_recebe_lixo_do_servidor(self, tmp_path: Path) -> None:
        pytest.importorskip("mcp")  # só o SDK externo; sem ele o teste é pulado
        import prometeu.mcp  # noqa: F401  (import tardio: hoje falha com ModuleNotFoundError)
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        vault = vault_sintetico(tmp_path)
        lixo: list[str] = []

        async def tratar(mensagem: object) -> None:
            if isinstance(mensagem, Exception):  # linha que não é JSON-RPC chega como erro
                lixo.append(repr(mensagem)[:80])

        async def sessao() -> tuple[set[str], bool]:
            parametros = StdioServerParameters(
                command=sys.executable,
                args=["-m", "prometeu", "mcp", "serve", "--vault", str(vault)],
            )
            async with stdio_client(parametros) as (leitura, escrita):
                async with ClientSession(leitura, escrita, message_handler=tratar) as cliente:
                    await asyncio.wait_for(cliente.initialize(), timeout=15)
                    listadas = await asyncio.wait_for(cliente.list_tools(), timeout=15)
                    chamada = await asyncio.wait_for(
                        cliente.call_tool("estatisticas", {}), timeout=15
                    )
                    return {f.name for f in listadas.tools}, bool(chamada.isError)

        nomes, erro = asyncio.run(asyncio.wait_for(sessao(), timeout=45))

        assert nomes == _FERRAMENTAS
        assert erro is False
        assert lixo == []


def _chamadas_print(arquivo: Path) -> list[int]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
    linhas = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "print":
            para_stderr = any(
                k.arg == "file" and ast.unparse(k.value) == "sys.stderr" for k in no.keywords
            )
            if not para_stderr:
                linhas.append(no.lineno)
    return linhas


class TestPrintAcidental:
    """Nenhum ``print()`` para o stdout no pacote ``prometeu.mcp`` (análise estática)."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 pacote prometeu.mcp sem print() no stdout")
    def test_nenhum_print_no_pacote_mcp(self) -> None:
        arquivos = sorted(_RAIZ_MCP.rglob("*.py"))
        assert arquivos, f"o pacote {_RAIZ_MCP} ainda não existe"
        achados = {a.name: _chamadas_print(a) for a in arquivos if _chamadas_print(a)}
        assert achados == {}

    def test_detector_de_print_acusa_print_e_aceita_stderr(self, tmp_path: Path) -> None:
        arquivo = tmp_path / "exemplo.py"
        arquivo.write_text(
            "import sys\nprint('a')\nprint('b', file=sys.stderr)\n", encoding="utf-8"
        )
        assert _chamadas_print(arquivo) == [2]


class TestLoggingConfig:
    """Configuração de logging do MCP (gate H)."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 logging configurado para stderr")
    def test_mcp_logging_handler_aponta_para_stderr(self) -> None:
        from prometeu.mcp.server import configurar_logging

        logger = configurar_logging()

        manipuladores = [h for h in logger.handlers if isinstance(h, logging.StreamHandler)]
        assert manipuladores, "o logger do MCP precisa de ao menos um handler de fluxo"
        assert all(h.stream is sys.stderr for h in manipuladores)
