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
