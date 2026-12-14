"""Testes de segurança T18: índice SQLite trocado por terceiro.

trusted_schema=OFF, quick_check, conferência do esquema; leitores em query_only.
"""

import sqlite3
from pathlib import Path

import pytest


class TestIndiceHostil:
    """Índice SQLite hostil (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G9 trusted_schema=OFF + quick_check")
    def test_abrir_indice_com_trusted_schema_off(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)

        # deve abrir com trusted_schema=OFF
        consultas = ConsultasSQLite(db)
        # verifica que a conexão tem o pragma
        cursor = consultas._conexao.execute("PRAGMA trusted_schema")
        assert cursor.fetchone()[0] == 0

    @pytest.mark.xfail(strict=True, reason="gate G: G9 quick_check ao abrir para escrita")
    def test_indice_com_gatilho_recusado_quick_check(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        from prometeu.document.contracts import GraphIndexError

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
                CREATE TABLE nos (id TEXT PRIMARY KEY);
                CREATE TRIGGER trigger_malicioso AFTER INSERT ON nos BEGIN
                    SELECT raise(ABORT, 'injetado');
                END;
            """)

        with pytest.raises(GraphIndexError) as caught:
            ConsultasSQLite(db)
        assert caught.value.code in ("INDEX_CORRUPT", "INDEX_LOCKED")

    @pytest.mark.xfail(strict=True, reason="gate G: G9 conferência do esquema esperado")
    def test_indice_com_esquema_divergente_recusado(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        from prometeu.document.contracts import GraphIndexError

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
                CREATE TABLE tabela_extra (x INT);  -- não faz parte do esquema
            """)

        with pytest.raises(GraphIndexError) as caught:
            ConsultasSQLite(db)
        assert caught.value.code == "INDEX_CORRUPT"

    @pytest.mark.xfail(strict=True, reason="gate G: G9 leitores em query_only")
    def test_consultas_abrem_banco_mode_ro_query_only(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)

        consultas = ConsultasSQLite(db)
        # conexão deve ser read-only
        cursor = consultas._conexao.execute("PRAGMA query_only")
        assert cursor.fetchone()[0] == 1

        # tentativa de escrita deve falhar
        with pytest.raises(sqlite3.OperationalError):
            consultas._conexao.execute("INSERT INTO meta VALUES ('x', 'y')")

    @pytest.mark.xfail(strict=True, reason="gate G: G9 uri=True file:...?mode=ro")
    def test_consultas_usam_uri_mode_ro(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)

        # ConsultasSQLite deve abrir com uri=True
        consultas = ConsultasSQLite(db)
        # a conexão interna usa URI
        assert "mode=ro" in consultas._conexao_uri or consultas._modo_leitura_apenas


class TestIndiceHostilFTS5:
    """Checagem de FTS5 na inicialização (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G9 checagem FTS5 INDEX_FTS5_MISSING")
    def test_fts5_ausente_lanca_INDEX_FTS5_MISSING(self, tmp_path: Path) -> None:
        # simula FTS5 ausente (mock sqlite3)
        import prometeu.graph.store as store_module
        from prometeu.graph.store import verificar_fts5_disponivel

        from prometeu.document.contracts import GraphIndexError

        original_connect = store_module.sqlite3.connect

        def mock_connect(*args, **kwargs):
            conn = original_connect(*args, **kwargs)
            original_execute = conn.execute

            def mock_execute(sql, *a, **kw):
                if "CREATE VIRTUAL TABLE" in sql and "fts5" in sql.lower():
                    raise sqlite3.OperationalError("no such module: fts5")
                return original_execute(sql, *a, **kw)

            conn.execute = mock_execute
            return conn

        store_module.sqlite3.connect = mock_connect
        try:
            with pytest.raises(GraphIndexError) as caught:
                verificar_fts5_disponivel()
            assert caught.value.code == "INDEX_FTS5_MISSING"
        finally:
            store_module.sqlite3.connect = original_connect


class TestIndiceHostilReconstrucao:
    """Reconstrução por esquema divergente (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 reconstrução INDEX_SCHEMA_REBUILT")
    def test_mudanca_versao_esquema_forca_reconstrucao(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        from prometeu.vault.layout import VaultLayout

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: A\n---\n# A\n"
        )

        # indexa primeira vez
        indexar_vault(vault)

        # manipula versão do esquema no banco
        db = vault / ".prometeu" / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE meta SET valor = '999' WHERE chave = 'esquema_versao'")

        # reindexa - deve reconstruir
        avisos2 = indexar_vault(vault)
        codigos = [a.codigo for a in avisos2]
        assert "INDEX_SCHEMA_REBUILT" in codigos


class TestIndiceHostilBackup:
    """Backup do índice antes de reconstrução (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 backup antes de reconstrução")
    def test_reconstrucao_cria_backup_antes_de_trocar(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        from prometeu.vault.layout import VaultLayout

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: A\n---\n# A\n"
        )

        indexar_vault(vault)
        db = vault / ".prometeu" / "indice.sqlite"

        # força reconstrução manipulando versão
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE meta SET valor = '999' WHERE chave = 'esquema_versao'")

        indexar_vault(vault)

        # backup deve existir
        backup_dir = vault / ".prometeu" / "backup"
        backups = list(backup_dir.glob("indice.*.sqlite"))
        assert len(backups) >= 1
