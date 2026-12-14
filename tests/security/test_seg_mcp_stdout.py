"""Testes de segurança T21: log no stdout corrompe o protocolo MCP.

Logs só em stderr; teste do cliente real falha se stdout tiver lixo.
"""

import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

import pytest


class TestMcpStdoutLimpo:
    """MCP (gate H): stdout deve ficar limpo para o protocolo JSON-RPC."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 logs só no stderr")
    def test_servidor_mcp_stdout_vazio_apos_inicializacao(self, tmp_path: Path) -> None:
        from prometeu.mcp.server import ServidorMCP

        stdout_capture = StringIO()
        stderr_capture = StringIO()

        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            servidor = ServidorMCP(vault=tmp_path / "vault")
            servidor.inicializar()

        stdout_content = stdout_capture.getvalue()
        stderr_content = stderr_capture.getvalue()

        # stdout deve estar vazio (ou só JSON-RPC válido)
        assert stdout_content == "", f"stdout não vazio: {stdout_content!r}"
        # stderr pode ter logs de inicialização
        assert "iniciado" in stderr_content.lower() or "servidor" in stderr_content.lower()

    @pytest.mark.xfail(strict=True, reason="gate H: H3/H4 ferramentas não imprimem no stdout")
    def test_ferramentas_mcp_nao_imprimem_no_stdout(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.store import criar_esquema
        from prometeu.mcp.tools.leitura import buscar

        db = tmp_path / "indice.sqlite"
        criar_esquema(db)
        consultas = ConsultasSQLite(db)

        stdout_capture = StringIO()
        stderr_capture = StringIO()

        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            buscar(consultas, consulta="teste", limite=10)

        stdout_content = stdout_capture.getvalue()
        assert stdout_content == "", f"ferramenta imprimiu no stdout: {stdout_content!r}"

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir não imprime no stdout")
    def test_ingerir_nao_imprime_no_stdout(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import ingerir_arquivo

        vault = tmp_path / "vault"
        vault.mkdir()
        from prometeu.vault.layout import VaultLayout

        layout = VaultLayout(vault)
        layout.ensure()

        # cria arquivo em _entrada/
        entrada = layout.entrada_path("teste.pdf")
        entrada.parent.mkdir(parents=True, exist_ok=True)
        entrada.write_bytes(b"%PDF-1.4\n%%EOF\n")

        stdout_capture = StringIO()
        stderr_capture = StringIO()

        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            try:
                ingerir_arquivo("teste.pdf", vault)
            except Exception:
                pass  # pode falhar por PDF inválido, mas não deve imprimir no stdout

        stdout_content = stdout_capture.getvalue()
        assert stdout_content == "", f"ingerir imprimiu no stdout: {stdout_content!r}"


class TestMcpClienteReal:
    """Teste com cliente real do SDK MCP (gate H)."""

    @pytest.mark.xfail(strict=True, reason="gate H: H8 teste com cliente real SDK")
    def test_cliente_real_falha_se_stdout_tem_lixo(self, tmp_path: Path) -> None:
        # Este teste roda o servidor MCP como subprocesso e conecta um cliente real
        # Se houver qualquer saída no stdout que não seja JSON-RPC válido, o cliente falha
        import json
        import subprocess

        # inicia servidor MCP
        proc = subprocess.Popen(
            [sys.executable, "-m", "prometeu.mcp", "serve", "--vault", str(tmp_path / "vault")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        try:
            # envia initialize
            request = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1.0"},
                },
            }
            proc.stdin.write(json.dumps(request) + "\n")
            proc.stdin.flush()

            # lê resposta
            response_line = proc.stdout.readline()
            response = json.loads(response_line)

            # resposta deve ser JSON-RPC válido
            assert "jsonrpc" in response
            assert response["jsonrpc"] == "2.0"
            assert "result" in response or "error" in response

            # stdout não deve ter lixo extra
            remaining = proc.stdout.read()
            assert remaining == "", f"stdout tem lixo após resposta: {remaining!r}"

        finally:
            proc.terminate()
            proc.wait(timeout=2)

    @pytest.mark.xfail(strict=True, reason="gate H: H8 ferramentas listadas via cliente real")
    def test_cliente_real_lista_ferramentas_sem_lixo_stdout(self, tmp_path: Path) -> None:
        import json
        import subprocess

        proc = subprocess.Popen(
            [sys.executable, "-m", "prometeu.mcp", "serve", "--vault", str(tmp_path / "vault")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        try:
            # initialize
            req1 = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1.0"},
                },
            }
            proc.stdin.write(json.dumps(req1) + "\n")
            proc.stdin.flush()
            proc.stdout.readline()  # descarta resposta

            # tools/list
            req2 = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
            proc.stdin.write(json.dumps(req2) + "\n")
            proc.stdin.flush()
            response_line = proc.stdout.readline()
            response = json.loads(response_line)

            assert "result" in response
            assert "tools" in response["result"]
            tools = response["result"]["tools"]
            assert (
                len(tools) >= 7
            )  # buscar, ler_nota, vizinhanca, caminho, listar_entidades, listar_tags, estatisticas

            # stdout limpo
            remaining = proc.stdout.read()
            assert remaining == ""

        finally:
            proc.terminate()
            proc.wait(timeout=2)


class TestPrintAcidental:
    """Detecção de print() acidental no código MCP."""

    def test_nenhum_print_no_modulo_mcp_server(self) -> None:
        import ast
        from pathlib import Path

        mcp_server = Path("src/prometeu/mcp/server.py")
        if mcp_server.exists():
            with open(mcp_server, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=str(mcp_server))

            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Name) and func.id == "print":
                        raise AssertionError(f"print() encontrado em {mcp_server}:{node.lineno}")
                    if isinstance(func, ast.Attribute) and func.attr == "print":
                        raise AssertionError(f"print() encontrado em {mcp_server}:{node.lineno}")

    def test_nenhum_print_no_modulo_mcp_tools(self) -> None:
        import ast
        from pathlib import Path

        for tool_file in Path("src/prometeu/mcp/tools").glob("*.py"):
            with open(tool_file, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=str(tool_file))

            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Name) and func.id == "print":
                        raise AssertionError(f"print() encontrado em {tool_file}:{node.lineno}")
                    if isinstance(func, ast.Attribute) and func.attr == "print":
                        raise AssertionError(f"print() encontrado em {tool_file}:{node.lineno}")


class TestLoggingConfig:
    """Configuração de logging do MCP (gate H)."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 logging configurado para stderr")
    def test_mcp_logging_handler_aponta_para_stderr(self) -> None:
        from prometeu.mcp.server import configurar_logging

        logger = configurar_logging()
        for handler in logger.handlers:
            if hasattr(handler, "stream"):
                assert handler.stream is sys.stderr or handler.stream.name == "<stderr>"
