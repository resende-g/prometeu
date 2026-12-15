"""Testes de segurança T4: SQL injection no índice.

O store só usa parâmetros ligados (``?``); nomes de coluna/tipo vêm de listas fechadas.

Dois níveis:

1. **Estático (AST)**: todos os módulos de ``src/prometeu/graph/`` (inclusive
   ``consultas.py``). O primeiro argumento de ``execute``/``executemany`` tem de ser um literal
   de string ou um nome em MAIÚSCULAS de constante de módulo atribuída a um literal;
   ``executescript`` só aceita literal (ou constante, pela mesma regra). F-string,
   concatenação, ``.format``, ``%`` e variáveis comuns falham. O verificador é testado contra
   trechos bons e ruins (esses testes já valem hoje).
2. **Dinâmico**: índice com linhas-sentinela; o payload volta como literal (zero resultados ou
   só a linha que o contém), as tabelas mantêm as mesmas contagens e as consultas só emitem
   ``SELECT``/``WITH``/``PRAGMA``/transação (observado por ``set_trace_callback`` numa
   fábrica de ``sqlite3.connect``).
"""

import ast
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from seg_apoio import (
    chamar_ferramenta,
    contar_linhas,
    requisitar,
    semear_documentos,
    servidor_web,
)

from prometeu.document.contracts import InputError

_RAIZ_GRAFO = Path(__file__).resolve().parents[2] / "src" / "prometeu" / "graph"
_METODOS_SQL = {"execute", "executemany", "executescript"}

_PAYLOAD_OR = "' OR 1=1 --"
_PAYLOAD_DROP = "'); DROP TABLE nos;--"
_PAYLOADS = [_PAYLOAD_OR, _PAYLOAD_DROP]
_TITULOS = [
    "documento comum",
    "outro documento",
    f"literal x {_PAYLOAD_OR} y",
    f"literal {_PAYLOAD_DROP} fim",
]
_PERMITIDOS = ("SELECT", "WITH", "PRAGMA", "BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE")


# --- verificador estático -------------------------------------------------------------------


def _constantes_de_modulo(arvore: ast.Module) -> set[str]:
    nomes: set[str] = set()
    for no in arvore.body:
        alvos: list[ast.expr] = []
        valor: ast.expr | None = None
        if isinstance(no, ast.Assign):
            alvos, valor = list(no.targets), no.value
        elif isinstance(no, ast.AnnAssign) and no.value is not None:
            alvos, valor = [no.target], no.value
        if isinstance(valor, ast.Constant) and isinstance(valor.value, str):
            nomes.update(a.id for a in alvos if isinstance(a, ast.Name) and a.id.isupper())
    return nomes


def _sql_literal(no: ast.expr, constantes: set[str]) -> bool:
    if isinstance(no, ast.Constant):
        return isinstance(no.value, str)
    return isinstance(no, ast.Name) and no.id in constantes


def violacoes_sql(codigo: str, arquivo: str) -> list[str]:
    """Chamadas ``execute*`` cujo SQL não é literal (nem constante de módulo literal)."""
    arvore = ast.parse(codigo, filename=arquivo)
    constantes = _constantes_de_modulo(arvore)
    achados: list[str] = []
    for no in ast.walk(arvore):
        if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)):
            continue
        if no.func.attr not in _METODOS_SQL:
            continue
        primeiro = no.args[0] if no.args else None
        if primeiro is None or not _sql_literal(primeiro, constantes):
            texto = ast.unparse(primeiro) if primeiro is not None else "<sem argumento>"
            achados.append(f"{arquivo}:{no.lineno}: {no.func.attr}({texto[:60]})")
    return achados


class TestVerificadorEstatico:
    """O verificador acusa o que deve acusar (já vale hoje)."""

    @pytest.mark.parametrize(
        "trecho",
        [
            'conn.execute("SELECT 1")',
            'conn.execute("SELECT * FROM nos WHERE id = ?", (i,))',
            'cur.executemany("INSERT INTO nos (id) VALUES (?)", linhas)',
            'conn.execute("SELECT a "\n "FROM b")',
            'SQL_BUSCA = "SELECT 1"\nconn.execute(SQL_BUSCA)',
            '_SQL_X: str = "SELECT 1"\nconn.execute(_SQL_X)',
            'conn.executescript("CREATE TABLE a (x INT);")',
            'ESQUEMA = "CREATE TABLE a (x INT);"\nconn.executescript(ESQUEMA)',
        ],
    )
    def test_aceita_sql_literal_ou_constante_de_modulo(self, trecho: str) -> None:
        assert violacoes_sql(trecho, "bom.py") == []

    @pytest.mark.parametrize(
        "trecho",
        [
            'conn.execute(f"SELECT * FROM {tabela}")',
            'conn.execute("SELECT * FROM " + tabela)',
            'conn.execute("SELECT {}".format(x))',
            'conn.execute("SELECT %s" % x)',
            "conn.execute(sql)",
            "conn.execute(montar_sql(x))",
            "conn.execute(*args)",
            "conn.execute()",
            'sql = "SELECT 1"\nconn.execute(sql)',  # variável minúscula não é constante
            'SQL = "SELECT " + x\nconn.execute(SQL)',  # constante que não é literal
            'conn.executemany(f"INSERT INTO {t} VALUES (?)", linhas)',
            "conn.executescript(texto_do_esquema)",
            'conn.executescript(f"CREATE TABLE {t} (x INT)")',
            'self._conexao.cursor().execute("SELECT " + x)',
        ],
    )
    def test_acusa_sql_montado_ou_nao_literal(self, trecho: str) -> None:
        assert len(violacoes_sql(trecho, "ruim.py")) == 1


class TestSqlInjecaoAST:
    """Análise estática do pacote ``prometeu.graph`` inteiro (gate G)."""

    def test_todos_os_modulos_do_grafo_so_executam_sql_literal(self) -> None:
        arquivos = sorted(_RAIZ_GRAFO.rglob("*.py"))
        assert arquivos, f"o pacote {_RAIZ_GRAFO} ainda não existe"
        achados: list[str] = []
        for arquivo in arquivos:
            achados += violacoes_sql(arquivo.read_text(encoding="utf-8"), arquivo.name)
        assert achados == []

    def test_a_varredura_cobre_store_e_consultas(self) -> None:
        nomes = {a.name for a in _RAIZ_GRAFO.rglob("*.py")}
        assert {"store.py", "consultas.py", "indexer.py"} <= nomes


# --- dinâmico -------------------------------------------------------------------------------


def _instrumentar(monkeypatch: pytest.MonkeyPatch, db: Path) -> list[str]:
    """Registra os comandos das conexões que o leitor abre no arquivo ``db`` (trace callback).

    Só as conexões ao arquivo do índice são observadas: a conexão ``:memory:`` com que o store
    calcula a assinatura esperada do esquema (``CREATE TABLE`` em memória, uma vez por processo)
    não é o leitor consultando o índice e não toca o arquivo.
    """
    comandos: list[str] = []
    original = sqlite3.connect

    class ConexaoComTraco(sqlite3.Connection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            destino = str(args[0]) if args else str(kwargs.get("database", ""))
            if db.name in destino:
                self.set_trace_callback(comandos.append)

    def conectar(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        kwargs.setdefault("factory", ConexaoComTraco)
        return original(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", conectar)
    return comandos


def _so_leitura(comandos: list[str]) -> list[str]:
    """Comandos que não são leitura. O SQLite relata as sub-consultas internas das tabelas
    virtuais (FTS5) como comentário ``-- <SQL>``; o SQL após o prefixo segue a mesma regra."""
    return [
        c
        for c in comandos
        if not c.lstrip().removeprefix("--").lstrip().upper().startswith(_PERMITIDOS)
    ]


def _esquema(db: Path) -> list[tuple[str, str]]:
    conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return conexao.execute("SELECT type, name FROM sqlite_master ORDER BY 1, 2").fetchall()
    finally:
        conexao.close()


def _ids(pagina: Any) -> list[str]:
    return sorted(i.id for i in pagina.itens)


class TestSqlInjecaoDinamica:
    """Store/consultas (gate G): o payload é dado; nada é escrito nem executado."""

    @pytest.mark.parametrize("payload", _PAYLOADS, ids=["or_1_1", "drop_table"])
    def test_buscar_devolve_so_a_linha_que_contem_o_payload_literal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: str
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        ids = semear_documentos(db, _TITULOS)
        antes, esquema = contar_linhas(db), _esquema(db)
        comandos = _instrumentar(monkeypatch, db)
        consultas = ConsultasSQLite(db)

        resultado = consultas.buscar(payload, limite=50)

        alvo = ids[2] if payload == _PAYLOAD_OR else ids[3]
        assert _ids(resultado) == [alvo]  # o literal, e só ele (não "todas as linhas")
        assert contar_linhas(db) == antes
        assert _esquema(db) == esquema
        assert comandos  # a instrumentação viu a consulta
        assert _so_leitura(comandos) == []

    @pytest.mark.parametrize("payload", _PAYLOADS, ids=["or_1_1", "drop_table"])
    def test_ids_com_payload_sao_QUERY_INVALID_e_nada_muda(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: str
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        ids = semear_documentos(db, _TITULOS)
        antes, esquema = contar_linhas(db), _esquema(db)
        comandos = _instrumentar(monkeypatch, db)
        consultas = ConsultasSQLite(db)

        for chamada in (
            lambda: consultas.vizinhanca(payload, saltos=1, limite=10),
            lambda: consultas.ler_nota(payload),
            lambda: consultas.caminho(payload, ids[0], saltos_max=4),
            lambda: consultas.caminho(ids[0], payload, saltos_max=4),
            lambda: consultas.relacionados(payload, limite=10),
        ):
            with pytest.raises(InputError) as caught:
                chamada()
            assert caught.value.code == "QUERY_INVALID"

        assert contar_linhas(db) == antes
        assert _esquema(db) == esquema
        assert _so_leitura(comandos) == []

    @pytest.mark.parametrize("payload", _PAYLOADS, ids=["or_1_1", "drop_table"])
    def test_filtros_de_tag_e_prefixo_com_payload_nao_executam_sql(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: str
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.modelo import TipoNo

        db = tmp_path / "indice.sqlite"
        semear_documentos(db, _TITULOS)
        antes, esquema = contar_linhas(db), _esquema(db)
        comandos = _instrumentar(monkeypatch, db)
        consultas = ConsultasSQLite(db)

        for chamada in (
            lambda: consultas.buscar("documento", tag=payload, limite=10),
            lambda: consultas.listar_entidades(TipoNo("norma"), prefixo=payload, limite=10),
        ):
            try:  # o filtro é literal: nada casa (ou o formato é recusado), nunca "tudo"
                assert chamada().itens == ()
            except InputError as erro:
                assert erro.code == "QUERY_INVALID"

        assert contar_linhas(db) == antes
        assert _esquema(db) == esquema
        assert _so_leitura(comandos) == []


class TestSqlInjecaoMCPWeb:
    """MCP (gate H) e Web (gate I) passam o payload adiante como dado."""

    @pytest.mark.xfail(strict=True, reason="gate H: H3 buscar e ler_nota tratam payload como dado")
    @pytest.mark.parametrize("payload", _PAYLOADS, ids=["or_1_1", "drop_table"])
    def test_mcp_payload_e_dado(self, tmp_path: Path, payload: str) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        ids = semear_documentos(db, _TITULOS)
        antes = contar_linhas(db)
        consultas = ConsultasSQLite(db)

        erro, corpo = chamar_ferramenta(consultas, "buscar", {"consulta": payload})
        erro_id, corpo_id = chamar_ferramenta(consultas, "ler_nota", {"id": payload})

        alvo = ids[2] if payload == _PAYLOAD_OR else ids[3]
        assert erro is False
        assert [i["id"] for i in corpo["itens"]] == [alvo]
        assert erro_id is True
        assert corpo_id["codigo"] == "QUERY_INVALID"
        assert contar_linhas(db) == antes

    @pytest.mark.xfail(
        strict=True, reason="gate I: I6 /api/buscar e /api/no tratam payload como dado"
    )
    @pytest.mark.parametrize("payload", _PAYLOADS, ids=["or_1_1", "drop_table"])
    def test_web_payload_e_dado(self, tmp_path: Path, payload: str) -> None:
        bancos: list[Path] = []

        def semear(vault: Path) -> None:
            bancos.append(vault / ".prometeu" / "indice.sqlite")
            semear_documentos(bancos[0], _TITULOS)

        with servidor_web(tmp_path, preparar=semear) as servidor:
            antes = contar_linhas(bancos[0])
            busca = requisitar(servidor, "GET", f"/api/buscar?q={quote(payload, safe='')}")
            no = requisitar(servidor, "GET", f"/api/no/{quote(payload, safe='')}")
            depois = contar_linhas(bancos[0])

        alvo = "doc-00000002" if payload == _PAYLOAD_OR else "doc-00000003"
        assert busca.status == 200
        assert [i["id"] for i in busca.json()["itens"]] == [alvo]
        assert (no.status, no.json()["codigo"]) == (400, "QUERY_INVALID")
        assert depois == antes


class TestCodigoQueryNotFound:
    """``QUERY_NOT_FOUND``: id bem formado e sem nó (``InputError``; HTTP 404; MCP isError)."""

    def test_consultas_levantam_QUERY_NOT_FOUND(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_documentos(db, _TITULOS)
        consultas = ConsultasSQLite(db)

        for chamada in (
            lambda: consultas.ler_nota("doc-deadbeef"),
            lambda: consultas.vizinhanca("doc-deadbeef", saltos=1, limite=10),
        ):
            with pytest.raises(InputError) as caught:
                chamada()
            assert caught.value.code == "QUERY_NOT_FOUND"
            assert caught.value.exit_code == 2

    @pytest.mark.xfail(strict=True, reason="gate H: H3 QUERY_NOT_FOUND vira isError no MCP")
    def test_mcp_devolve_isError_QUERY_NOT_FOUND(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_documentos(db, _TITULOS)

        erro, corpo = chamar_ferramenta(ConsultasSQLite(db), "ler_nota", {"id": "doc-deadbeef"})

        assert erro is True
        assert corpo["codigo"] == "QUERY_NOT_FOUND"

    @pytest.mark.xfail(strict=True, reason="gate I: I6 QUERY_NOT_FOUND vira 404 na web")
    def test_web_devolve_404_QUERY_NOT_FOUND(self, tmp_path: Path) -> None:
        def semear(vault: Path) -> None:
            semear_documentos(vault / ".prometeu" / "indice.sqlite", _TITULOS)

        with servidor_web(tmp_path, preparar=semear) as servidor:
            resposta = requisitar(servidor, "GET", "/api/no/doc-deadbeef")

        assert (resposta.status, resposta.json()["codigo"]) == (404, "QUERY_NOT_FOUND")
