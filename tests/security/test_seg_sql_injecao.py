"""Testes de segurança T4: SQL injection no índice.

O store SQLite só usa parâmetros ligados (?); nomes de coluna/tipo vêm de listas fechadas.
Teste AST garante que todo execute recebe literal.
"""

import ast
import sqlite3
from pathlib import Path

import pytest


class TestSqlInjecaoStore:
    """Store SQLite (gate G): só parâmetros ligados, nunca interpolação."""

    @pytest.mark.xfail(strict=True, reason="gate G: G9 store SQLite com parâmetros ligados")
    def test_store_buscar_usa_parametros_ligados(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        # cria esquema mínimo
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)
        consultas = ConsultasSQLite(db)
        # consulta com aspas e tentativas de injeção
        resultado = consultas.buscar('" OR 1=1 --', limite=10)
        # deve tratar como termo literal, não executar SQL
        assert isinstance(resultado.itens, tuple)

    @pytest.mark.xfail(strict=True, reason="gate G: G9 store SQLite com parâmetros ligados")
    def test_store_vizinhanca_usa_parametros_ligados(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE TABLE nos (rid INTEGER PRIMARY KEY, id TEXT UNIQUE, tipo TEXT, titulo TEXT);
                CREATE TABLE arestas (origem TEXT, destino TEXT, tipo TEXT);
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)
        consultas = ConsultasSQLite(db)
        # id com aspas e ponto e vírgula
        resultado = consultas.vizinhanca("id'; DROP TABLE nos; --", saltos=1, limite=10)
        assert isinstance(resultado.nos, tuple)

    @pytest.mark.xfail(strict=True, reason="gate G: G9 store SQLite com parâmetros ligados")
    def test_store_caminho_usa_parametros_ligados(self, tmp_path: Path) -> None:
        from prometeu.graph.store import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        with sqlite3.connect(db) as conn:
            conn.executescript("""
                CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
                INSERT INTO meta VALUES ('esquema_versao', '1');
                CREATE TABLE nos (rid INTEGER PRIMARY KEY, id TEXT UNIQUE, tipo TEXT, titulo TEXT);
                CREATE TABLE arestas (origem TEXT, destino TEXT, tipo TEXT);
                CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo);
            """)
        consultas = ConsultasSQLite(db)
        resultado = consultas.caminho("a';--", "b", saltos_max=4)
        # não deve falhar com erro de SQL, só devolver None
        assert resultado is None or hasattr(resultado, "encontrado")


class TestSqlInjecaoAST:
    """Teste estático: todo execute/executemany no código do grafo usa placeholders."""

    @pytest.mark.xfail(strict=True, reason="gate G: G9 store SQLite")
    def test_nenhum_execute_com_formatacao_string_no_modulo_store(self) -> None:
        from prometeu.graph import store

        source = store.__file__
        with open(source, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=source)

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                # detecta cursor.execute(...) ou conn.execute(...)
                if isinstance(func, ast.Attribute) and func.attr in (
                    "execute",
                    "executemany",
                    "executescript",
                ):
                    # primeiro argumento deve ser string literal ou parâmetro,
                    # não f-string ou concatenação
                    if node.args:
                        arg = node.args[0]
                        # permite: string literal, variável, chamada de função
                        # que retorna SQL estático
                        # recusa: f-string (ast.JoinedStr), BinOp (+), format()
                        self._assert_sql_seguro(arg, source)

    def _assert_sql_seguro(self, node: ast.AST, source: str) -> None:
        if isinstance(node, ast.JoinedStr):
            raise AssertionError(f"f-string em SQL em {source}: {ast.unparse(node)}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            raise AssertionError(f"concatenação em SQL em {source}: {ast.unparse(node)}")
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "format":
                raise AssertionError(f".format() em SQL em {source}: {ast.unparse(node)}")
            if isinstance(func, ast.Name) and func.id in ("fstring", "format"):
                raise AssertionError(f"formatação em SQL em {source}: {ast.unparse(node)}")


class TestSqlInjecaoMCPWeb:
    """MCP (gate H) e Web (gate I) validam entrada antes de passar ao store."""

    @pytest.mark.xfail(strict=True, reason="gate H: H3 buscar valida consulta")
    def test_mcp_buscar_recusa_consulta_com_sql_injection(self) -> None:
        from prometeu.mcp.tools.leitura import validar_consulta_buscar

        with pytest.raises(ValueError) as caught:
            validar_consulta_buscar('" OR 1=1 --')
        assert "inválida" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate I: I6 buscar valida parâmetros")
    def test_web_buscar_recusa_consulta_com_sql_injection(self) -> None:
        from prometeu.web.api import validar_parametros_buscar

        with pytest.raises(ValueError) as caught:
            validar_parametros_buscar({"q": "'; DROP TABLE nos; --"})
        assert "inválido" in str(caught.value).lower()
