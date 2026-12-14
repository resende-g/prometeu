"""Testes de segurança T7: IA escrevendo no vault via MCP.

Só leitura (readOnlyHint), banco mode=ro + query_only; ingerir ausente sem a opção
e restrito a um nome em _entrada/.
"""

from pathlib import Path

import pytest

from prometeu.document.contracts import InputError


class TestMcpSomenteLeitura:
    """MCP (gate H): ferramentas são só leitura."""

    @pytest.mark.xfail(strict=True, reason="gate H: H6 todas ferramentas readOnlyHint=true")
    def test_todas_ferramentas_tem_readonly_hint_true(self) -> None:
        from prometeu.mcp.server import listar_ferramentas

        ferramentas = listar_ferramentas(permitir_ingestao=True)
        for f in ferramentas:
            if f.name != "ingerir":
                assert f.readOnlyHint is True, f"ferramenta {f.name} não é readOnlyHint"

    @pytest.mark.xfail(strict=True, reason="gate H: H2 banco aberto mode=ro + query_only")
    def test_consultas_abrem_banco_mode_ro_query_only(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        # cria esquema mínimo
        import sqlite3

        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)

        # ConsultasSQLite deve abrir com uri=True, mode=ro, query_only=ON
        consultas = ConsultasSQLite(db)
        # verifica que a conexão interna usa os pragmas corretos
        assert consultas._conexao is not None
        # não testa diretamente a conexão privada, mas o comportamento:
        # qualquer tentativa de escrita deve falhar
        import sqlite3

        with pytest.raises(sqlite3.OperationalError):
            consultas._conexao.execute("INSERT INTO meta VALUES ('x', 'y')")

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir só com --permitir-ingestao")
    def test_ingerir_ausente_sem_flag(self) -> None:
        from prometeu.mcp.server import listar_ferramentas

        ferramentas = listar_ferramentas(permitir_ingestao=False)
        nomes = {f.name for f in ferramentas}
        assert "ingerir" not in nomes

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir restrito a _entrada/")
    def test_ingerir_so_aceita_nome_em_entrada(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import ingerir_arquivo

        from prometeu.vault.layout import VaultLayout

        vault = tmp_path / "vault"
        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()

        # arquivo fora de _entrada/
        fora = vault / "fora.pdf"
        fora.write_bytes(b"%PDF-1.4\n%%EOF\n")

        with pytest.raises(InputError) as caught:
            ingerir_arquivo("fora.pdf", vault)
        assert caught.value.code == "MCP_INGEST_NAME_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir valida nome simples")
    def test_ingerir_recusa_nome_com_barra(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import ingerir_arquivo

        with pytest.raises(InputError) as caught:
            ingerir_arquivo("sub/arquivo.pdf", tmp_path / "vault")
        assert caught.value.code == "MCP_INGEST_NAME_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate H: H2 banco mode=ro impede escrita")
    def test_consultas_nao_podem_escrever_no_banco(self, tmp_path: Path) -> None:
        import sqlite3

        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE TABLE nos (id TEXT PRIMARY KEY, tipo TEXT, titulo TEXT);
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)

        consultas = ConsultasSQLite(db)
        # qualquer operação de escrita via métodos públicos deve falhar ou ser ignorada
        # (não há métodos de escrita públicos em ConsultasGrafo)
        assert not hasattr(consultas, "inserir")
        assert not hasattr(consultas, "atualizar")
        assert not hasattr(consultas, "deletar")


class TestMcpCodigosDeDisponibilidade:
    """``MCP_INGEST_DISABLED`` e ``MCP_UNAVAILABLE``: ``InputError`` (exit 2) com código estável."""

    @pytest.mark.xfail(strict=True, reason="gate H: H7 MCP_INGEST_DISABLED sem --permitir-ingestao")
    def test_chamar_ingerir_sem_a_opcao_e_isError_MCP_INGEST_DISABLED(self, tmp_path: Path) -> None:
        import json
        import subprocess
        import sys

        from seg_apoio import conversar_mcp, encerrar, vault_sintetico

        vault = vault_sintetico(tmp_path)
        proc = subprocess.Popen(
            [sys.executable, "-m", "prometeu", "mcp", "serve", "--vault", str(vault)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            respostas = conversar_mcp(
                proc,
                [
                    ("tools/list", {}),
                    ("tools/call", {"name": "ingerir", "arguments": {"nome": "a.pdf"}}),
                ],
            )
        finally:
            encerrar(proc)

        assert "ingerir" not in {f["name"] for f in respostas[1]["result"]["tools"]}
        resultado = respostas[2]["result"]
        assert resultado["isError"] is True
        assert json.loads(resultado["content"][0]["text"])["codigo"] == "MCP_INGEST_DISABLED"

    @pytest.mark.xfail(strict=True, reason="gate H: H2 MCP_UNAVAILABLE sem o extra [mcp]")
    def test_mcp_serve_sem_o_sdk_sai_com_2_e_MCP_UNAVAILABLE_no_stderr(
        self, tmp_path: Path
    ) -> None:
        import subprocess
        import sys
        import textwrap

        from seg_apoio import vault_sintetico

        script = textwrap.dedent(
            """\
            import sys
            sys.modules["mcp"] = None  # `import mcp` passa a falhar, como sem o extra
            from prometeu.cli import main
            raise SystemExit(main(["mcp", "serve", "--vault", sys.argv[1]]))
            """
        )
        vault = vault_sintetico(tmp_path)

        resultado = subprocess.run(
            [sys.executable, "-c", script, str(vault)],
            capture_output=True,
            text=True,
            timeout=30,
        )

        assert resultado.returncode == 2
        assert "MCP_UNAVAILABLE" in resultado.stderr
        assert resultado.stdout == ""  # o stdout é do protocolo: nada sai nele
