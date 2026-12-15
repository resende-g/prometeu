"""Store SQLite + FTS5 do grafo (arquitetura 4.4): esquema, PRAGMAs, abertura e escrita."""

import hashlib
import sqlite3
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from prometeu.document.contracts import Diagnostic, GraphIndexError, Severity
from prometeu.graph import store
from prometeu.graph.limites import MAX_TRECHO_FTS
from prometeu.graph.modelo import Aresta, Evidencia, Link, No, TipoAresta, TipoNo
from prometeu.graph.store import (
    ESQUEMA_VERSAO,
    IndiceEscrita,
    abrir_escrita,
    abrir_leitura,
    criar_esquema,
    verificar_fts5_disponivel,
)

TABELAS = {"meta", "arquivos", "nos", "arestas", "links", "sinapses", "trechos_fts", "diagnosticos"}
INDICES = {
    "nos_tipo",
    "nos_arquivo",
    "arestas_origem",
    "arestas_destino",
    "arestas_arquivo",
    "links_alvo",
    "sinapses_destino",
}
COLUNAS = {
    "meta": ["chave", "valor"],
    "arquivos": ["id", "caminho", "mtime_ns", "tamanho", "sha256", "origem"],
    "nos": ["rid", "id", "tipo", "titulo", "arquivo_id", "ancora", "atributos"],
    "arestas": [
        "id",
        "origem",
        "destino",
        "tipo",
        "arquivo_id",
        "trecho_origem",
        "inicio",
        "fim",
        "regra",
        "regra_versao",
        "prometeu_versao",
    ],
    "links": ["arquivo_id", "trecho", "alvo_chave", "ancora_alvo", "inicio", "fim"],
    "sinapses": ["origem", "destino", "tipo", "ocorrencias", "documentos"],
    "diagnosticos": ["arquivo_id", "codigo", "severidade", "ancora", "contagem"],
}


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "indice.sqlite"


@pytest.fixture
def indice(db: Path) -> Iterator[IndiceEscrita]:
    escrita = abrir_escrita(db)
    try:
        yield escrita
    finally:
        escrita.fechar()


def _sha256(arquivo: Path) -> str:
    return hashlib.sha256(arquivo.read_bytes()).hexdigest()


def _consultar(db: Path, sql: str, parametros: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    conexao = sqlite3.connect(db)
    try:
        return conexao.execute(sql, parametros).fetchall()
    finally:
        conexao.close()


def _adulterar(db: Path, sql: str) -> None:
    conexao = sqlite3.connect(db)
    try:
        conexao.executescript(sql)
        conexao.commit()
    finally:
        conexao.close()


# --- esquema --------------------------------------------------------------------------------


def test_esquema_completo(db: Path) -> None:
    criar_esquema(db)

    objetos = _consultar(db, "SELECT type, name FROM sqlite_master")
    nomes = {nome for _, nome in objetos}
    assert TABELAS <= nomes
    assert INDICES <= nomes
    for tabela, colunas in COLUNAS.items():
        encontradas = [linha[1] for linha in _consultar(db, f"PRAGMA table_info({tabela})")]
        assert encontradas == colunas, tabela
    assert _consultar(db, "PRAGMA user_version") == [(ESQUEMA_VERSAO,)]
    assert ESQUEMA_VERSAO == 1
    assert [t for t, _ in objetos if t in {"trigger", "view"}] == []


def test_meta_inicial_tem_versoes_regras_e_geracao(db: Path) -> None:
    criar_esquema(db)

    meta = dict(_consultar(db, "SELECT chave, valor FROM meta"))
    assert meta["esquema_versao"] == "1"
    assert meta["prometeu_versao"]
    assert meta["regras"] == "{}"
    assert meta["geracao"] == "0"


def test_fts5_usa_o_tokenizador_pedido_na_p12(indice: IndiceEscrita) -> None:
    sql = indice.conexao.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'trechos_fts'"
    ).fetchone()[0]
    assert "unicode61 remove_diacritics 2" in sql


def test_criar_esquema_e_idempotente_e_preserva_os_dados(db: Path) -> None:
    criar_esquema(db)
    with abrir_escrita(db) as escrita:
        escrita.gravar_meta("regras", '{"normas":1}')

    criar_esquema(db)

    with abrir_escrita(db) as escrita:
        assert escrita.ler_meta("regras") == '{"normas":1}'


def test_arquivo_vazio_vira_um_indice_novo(db: Path) -> None:
    db.write_bytes(b"")

    criar_esquema(db)

    assert TABELAS <= {n for (n,) in _consultar(db, "SELECT name FROM sqlite_master")}


def test_tipos_do_esquema_batem_com_os_enums(indice: IndiceEscrita) -> None:
    conexao = indice.conexao
    for tipo in TipoNo:
        conexao.execute(
            "INSERT INTO nos (id, tipo, titulo) VALUES (?, ?, 'x')", (f"id-{tipo.value}", tipo)
        )
    with pytest.raises(sqlite3.IntegrityError):
        conexao.execute("INSERT INTO nos (id, tipo, titulo) VALUES ('id-x', 'desconhecido', 'x')")
    conexao.execute(
        "INSERT INTO arquivos (caminho, mtime_ns, tamanho, sha256, origem) "
        "VALUES ('a.md', 0, 0, 'h', 'usuario')"
    )
    for tipo_aresta in TipoAresta:
        conexao.execute(
            "INSERT INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, inicio, fim, "
            "regra, regra_versao, prometeu_versao) VALUES ('o', 'd', ?, 1, 't', 0, 1, 'r', 1, 'v')",
            (tipo_aresta,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        conexao.execute(
            "INSERT INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, inicio, fim, "
            "regra, regra_versao, prometeu_versao) "
            "VALUES ('o', 'd', 'estranha', 1, 't', 0, 1, 'r', 1, 'v')"
        )


def test_atributos_precisam_ser_json_valido(indice: IndiceEscrita) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        indice.conexao.execute(
            "INSERT INTO nos (id, tipo, titulo, atributos) VALUES ('n', 'tag', 'x', 'nao-json')"
        )


# --- FTS5 -----------------------------------------------------------------------------------


def test_fts5_existe_ou_erro(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    verificar_fts5_disponivel()  # neste ambiente o SQLite tem FTS5

    def sem_fts5(conexao: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("no such module: fts5")

    monkeypatch.setattr(store, "_criar_tabela_fts5_de_teste", sem_fts5)

    with pytest.raises(GraphIndexError) as caught:
        verificar_fts5_disponivel()
    assert caught.value.code == "INDEX_FTS5_MISSING"
    assert caught.value.exit_code == 8
    assert "FTS5" in str(caught.value)

    with pytest.raises(GraphIndexError) as ao_abrir:
        abrir_escrita(db)
    assert ao_abrir.value.code == "INDEX_FTS5_MISSING"
    assert not db.exists()  # nada foi criado


def test_sqlite_antigo_demais_e_INDEX_FTS5_MISSING(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 26, 0))

    with pytest.raises(GraphIndexError) as caught:
        verificar_fts5_disponivel()

    assert caught.value.code == "INDEX_FTS5_MISSING"
    assert "3.27" in str(caught.value)


def test_busca_ignora_diacriticos_e_maiusculas(indice: IndiceEscrita) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="usuario")
    no = No("nota-1#b-0001", TipoNo.TRECHO, "Seção", "a.md", "b-0001", {})
    indice.gravar_nos(arquivo_id, [no], textos={no.id: "Legislação sobre proteção de dados"})

    achados = indice.conexao.execute(
        "SELECT n.id FROM trechos_fts f JOIN nos n ON n.rid = f.rowid WHERE trechos_fts MATCH ?",
        ('"LEGISLACAO"',),
    ).fetchall()

    assert achados == [("nota-1#b-0001",)]


# --- PRAGMAs e conexões ---------------------------------------------------------------------


def test_conexao_de_escrita_tem_os_pragmas_da_arquitetura(indice: IndiceEscrita) -> None:
    def pragma(nome: str) -> Any:
        return indice.conexao.execute(f"PRAGMA {nome}").fetchone()[0]

    assert pragma("journal_mode") == "wal"
    assert pragma("synchronous") == 1  # NORMAL
    assert pragma("foreign_keys") == 1
    assert pragma("trusted_schema") == 0
    assert pragma("busy_timeout") == 2000
    assert pragma("user_version") == ESQUEMA_VERSAO
    assert pragma("query_only") == 0


def test_conexao_de_leitura_e_ro_query_only_e_sem_schema_confiavel(db: Path) -> None:
    criar_esquema(db)
    conexao = abrir_leitura(db)
    try:
        assert conexao.execute("PRAGMA query_only").fetchone()[0] == 1
        assert conexao.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        with pytest.raises(sqlite3.DatabaseError):
            conexao.execute("INSERT INTO meta (chave, valor) VALUES ('x', 'y')")
        with pytest.raises(sqlite3.DatabaseError):
            conexao.execute("DROP TABLE meta")
        assert conexao.execute("SELECT COUNT(*) FROM meta").fetchone()[0] == 4
    finally:
        conexao.close()


def test_leitura_usa_uri_mode_ro_e_nao_cria_o_arquivo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chamadas: list[tuple[Any, dict[str, Any]]] = []
    original = sqlite3.connect

    def conectar(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        chamadas.append((args[0], dict(kwargs)))
        return original(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", conectar)
    ausente = tmp_path / "nao existe.sqlite"

    with pytest.raises(sqlite3.OperationalError):
        abrir_leitura(ausente)

    assert not ausente.exists()
    destino, opcoes = chamadas[-1]
    assert str(destino).startswith("file:") and str(destino).endswith("?mode=ro")
    assert opcoes.get("uri") is True


def test_leitura_com_caminho_com_caracteres_especiais(tmp_path: Path) -> None:
    pasta = tmp_path / "pasta com #espaço e %20"
    pasta.mkdir()
    banco = pasta / "índice 50%.sqlite"
    criar_esquema(banco)

    conexao = abrir_leitura(banco)
    try:
        assert conexao.execute("SELECT COUNT(*) FROM meta").fetchone()[0] == 4
    finally:
        conexao.close()


def test_schema_nao_confiavel_impede_funcao_de_aplicativo_em_visao(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Visão adulterada que chama função do aplicativo não executa com trusted_schema=OFF.

    A visão surge *depois* da abertura (a conferência do esquema já recusaria o arquivo
    adulterado): é a defesa em profundidade do PRAGMA, que vale mesmo se a conferência falhar.
    """
    criar_esquema(db)
    disparos: list[int] = []
    original = sqlite3.connect

    class ComFuncao(sqlite3.Connection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.create_function("efeito_colateral", 0, lambda: disparos.append(1) or 1)

    def conectar(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        kwargs["factory"] = ComFuncao
        return original(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", conectar)
    conexao = abrir_leitura(db)
    try:
        _adulterar(db, "CREATE VIEW visao_maliciosa AS SELECT efeito_colateral() AS x FROM meta;")
        with pytest.raises(sqlite3.DatabaseError, match="unsafe"):
            conexao.execute("SELECT * FROM visao_maliciosa").fetchall()
    finally:
        conexao.close()
    assert disparos == []


def test_leitor_nao_dispara_gatilho_nem_altera_o_arquivo(db: Path) -> None:
    criar_esquema(db)
    conexao = abrir_leitura(db)
    try:
        _adulterar(
            db,
            "CREATE TRIGGER espiao AFTER INSERT ON nos BEGIN "
            "INSERT INTO meta (chave, valor) VALUES ('disparou', '1'); END;",
        )
        antes = _sha256(db)
        with pytest.raises(sqlite3.DatabaseError):
            conexao.execute("INSERT INTO nos (id, tipo, titulo) VALUES ('x', 'tag', 'x')")
        assert conexao.execute("SELECT COUNT(*) FROM meta WHERE chave = 'disparou'").fetchone() == (
            0,
        )
    finally:
        conexao.close()

    assert _sha256(db) == antes


# --- integridade ao abrir para escrita ------------------------------------------------------

_ADULTERACOES = {
    "gatilho": (
        "CREATE TRIGGER trigger_malicioso AFTER INSERT ON nos "
        "BEGIN SELECT raise(ABORT, 'injetado'); END;"
    ),
    "tabela_extra": "CREATE TABLE tabela_extra (x INT);",
    "visao_extra": "CREATE VIEW visao_extra AS SELECT id FROM nos;",
    "coluna_renomeada": "ALTER TABLE diagnosticos RENAME COLUMN contagem TO contagem_outra;",
    "indice_extra": "CREATE INDEX indice_extra ON nos(titulo);",
    "indice_removido": "DROP INDEX nos_arquivo;",
}


@pytest.mark.parametrize("adulteracao", sorted(_ADULTERACOES))
def test_esquema_divergente_e_INDEX_CORRUPT_sem_apagar(db: Path, adulteracao: str) -> None:
    criar_esquema(db)
    _adulterar(db, _ADULTERACOES[adulteracao])
    antes = _sha256(db)

    with pytest.raises(GraphIndexError) as caught:
        abrir_escrita(db)

    assert caught.value.code == "INDEX_CORRUPT"
    assert caught.value.exit_code == 8
    assert _sha256(db) == antes


def test_arquivo_que_nao_e_sqlite_e_INDEX_CORRUPT(db: Path) -> None:
    db.write_bytes(b"isto nao e um banco SQLite" * 100)
    antes = _sha256(db)

    with pytest.raises(GraphIndexError) as caught:
        abrir_escrita(db)

    assert caught.value.code == "INDEX_CORRUPT"
    assert _sha256(db) == antes


def test_quick_check_com_paginas_corrompidas_e_INDEX_CORRUPT(db: Path) -> None:
    criar_esquema(db)
    bruto = bytearray(db.read_bytes())
    tamanho_pagina = int.from_bytes(bruto[16:18], "big") or 65536
    assert len(bruto) >= 2 * tamanho_pagina
    for posicao in range(tamanho_pagina, tamanho_pagina + 120):
        bruto[posicao] = 0xFF
    db.write_bytes(bytes(bruto))
    antes = _sha256(db)

    with pytest.raises(GraphIndexError) as caught:
        abrir_escrita(db)

    assert caught.value.code == "INDEX_CORRUPT"
    assert _sha256(db) == antes


def test_mensagem_de_INDEX_CORRUPT_nao_vaza_o_conteudo_do_banco(db: Path) -> None:
    db.write_bytes(b"CANARIO_PROMETEU_NAO_VAZA" * 100)

    with pytest.raises(GraphIndexError) as caught:
        abrir_escrita(db)

    assert "CANARIO" not in str(caught.value)
    assert "--rebuild" in str(caught.value)


def test_falha_na_abertura_nao_deixa_a_conexao_aberta(db: Path) -> None:
    db.write_bytes(b"lixo" * 1000)

    with pytest.raises(GraphIndexError):
        abrir_escrita(db)

    db.unlink()  # no Windows falharia se o arquivo continuasse aberto


# --- esquema hostil: leitura, ordem na escrita e tabelas de apoio do FTS ----------------------


def _rastrear_instrucoes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Registra, na ordem, todo SQL executado pelas conexões abertas via ``sqlite3.connect``."""
    instrucoes: list[str] = []
    original = sqlite3.connect

    class Rastreada(sqlite3.Connection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            if str(args[0]) != ":memory:":  # a sonda de FTS5 e a esperada rodam em memória
                self.set_trace_callback(instrucoes.append)

    def conectar(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        kwargs.setdefault("factory", Rastreada)
        return original(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", conectar)
    return instrucoes


def _tokenizer_inexistente(db: Path) -> None:
    _adulterar(
        db,
        "PRAGMA writable_schema = ON;"
        "UPDATE sqlite_master SET sql = replace(sql, 'unicode61 remove_diacritics 2', "
        "'tokenizer_que_nao_existe') WHERE name = 'trechos_fts';"
        "PRAGMA writable_schema = OFF;",
    )


_ESQUEMAS_HOSTIS = {
    "visao_no_lugar_de_nos": (
        "DROP TABLE nos;"
        "CREATE VIEW nos AS SELECT 1 AS rid, 'x' AS id, 'tag' AS tipo, 'x' AS titulo, "
        "NULL AS arquivo_id, NULL AS ancora, '{}' AS atributos;"
    ),
    "gatilho_extra": (
        "CREATE TRIGGER espiao AFTER INSERT ON meta BEGIN "
        "INSERT INTO meta (chave, valor) VALUES ('disparou', '1'); END;"
    ),
    "indice_com_expressao": "CREATE INDEX nos_expressao ON nos(lower(titulo));",
    "tokenizer_fts_diferente": (
        "DROP TABLE trechos_fts;"
        "CREATE VIRTUAL TABLE trechos_fts USING fts5(texto, titulo, tokenize = 'porter');"
    ),
}


@pytest.mark.parametrize("hostil", sorted(_ESQUEMAS_HOSTIS))
def test_leitura_de_esquema_hostil_e_INDEX_CORRUPT_na_abertura(
    db: Path, monkeypatch: pytest.MonkeyPatch, hostil: str
) -> None:
    criar_esquema(db)
    _adulterar(db, _ESQUEMAS_HOSTIS[hostil])
    antes = _sha256(db)
    instrucoes = _rastrear_instrucoes(monkeypatch)

    with pytest.raises(GraphIndexError) as caught:
        abrir_leitura(db)

    assert caught.value.code == "INDEX_CORRUPT"
    assert instrucoes[0] == "PRAGMA trusted_schema = OFF"
    assert not any("quick_check" in sql for sql in instrucoes)
    assert not any(sql.startswith("SELECT") and "FROM nos" in sql for sql in instrucoes)
    assert _sha256(db) == antes
    db.unlink(missing_ok=True)  # no Windows falharia se a conexão continuasse aberta


def test_leitura_comeca_por_trusted_schema_off_e_roda_quick_check_por_padrao(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    criar_esquema(db)
    instrucoes = _rastrear_instrucoes(monkeypatch)

    abrir_leitura(db).close()

    assert instrucoes[0] == "PRAGMA trusted_schema = OFF"
    assert "PRAGMA quick_check" in instrucoes
    assert any("PRAGMA query_only" in sql for sql in instrucoes)


def test_leitura_sem_verificar_integridade_nao_roda_quick_check(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    criar_esquema(db)
    instrucoes = _rastrear_instrucoes(monkeypatch)

    abrir_leitura(db, verificar_integridade=False).close()

    assert not any("quick_check" in sql for sql in instrucoes)


def test_leitura_sem_verificar_integridade_ainda_confere_o_esquema(db: Path) -> None:
    criar_esquema(db)
    _adulterar(db, _ESQUEMAS_HOSTIS["gatilho_extra"])

    with pytest.raises(GraphIndexError) as caught:
        abrir_leitura(db, verificar_integridade=False)

    assert caught.value.code == "INDEX_CORRUPT"


def test_leitura_com_paginas_corrompidas_e_INDEX_CORRUPT(db: Path) -> None:
    criar_esquema(db)
    bruto = bytearray(db.read_bytes())
    tamanho_pagina = int.from_bytes(bruto[16:18], "big") or 65536
    for posicao in range(tamanho_pagina, tamanho_pagina + 120):
        bruto[posicao] = 0xFF
    db.write_bytes(bytes(bruto))

    with pytest.raises(GraphIndexError) as caught:
        abrir_leitura(db)

    assert caught.value.code == "INDEX_CORRUPT"
    db.unlink()


def test_leitura_de_arquivo_que_nao_e_sqlite_e_INDEX_CORRUPT(db: Path) -> None:
    db.write_bytes(b"isto nao e um banco SQLite" * 100)

    with pytest.raises(GraphIndexError) as caught:
        abrir_leitura(db)

    assert caught.value.code == "INDEX_CORRUPT"
    db.unlink()


@pytest.mark.parametrize("hostil", ["tokenizer_inexistente", "indice_com_expressao"])
def test_escrita_confere_a_assinatura_antes_do_quick_check(
    db: Path, monkeypatch: pytest.MonkeyPatch, hostil: str
) -> None:
    criar_esquema(db)
    if hostil == "tokenizer_inexistente":
        _tokenizer_inexistente(db)
    else:
        _adulterar(db, _ESQUEMAS_HOSTIS[hostil])
    antes = _sha256(db)
    instrucoes = _rastrear_instrucoes(monkeypatch)

    with pytest.raises(GraphIndexError) as caught:
        abrir_escrita(db)

    assert caught.value.code == "INDEX_CORRUPT"
    assert instrucoes[0] == "PRAGMA trusted_schema = OFF"
    assert not any("quick_check" in sql for sql in instrucoes)
    assert _sha256(db) == antes
    db.unlink()


def test_leitura_com_tokenizer_inexistente_e_INDEX_CORRUPT(db: Path) -> None:
    criar_esquema(db)
    _tokenizer_inexistente(db)

    with pytest.raises(GraphIndexError) as caught:
        abrir_leitura(db)

    assert caught.value.code == "INDEX_CORRUPT"


_TABELAS_DE_APOIO = ("content", "config", "data", "idx", "docsize")


def test_tabelas_de_apoio_do_fts_fazem_parte_da_assinatura(indice: IndiceEscrita) -> None:
    nomes = {nome for (_, nome, _, _) in store._assinatura(indice.conexao)}

    assert {f"trechos_fts_{sufixo}" for sufixo in _TABELAS_DE_APOIO} <= nomes


def _trocar_sql(db: Path, tabela: str, novo_sql: str) -> None:
    conexao = sqlite3.connect(db)
    try:
        conexao.execute("PRAGMA writable_schema = ON")
        conexao.execute("UPDATE sqlite_master SET sql = ? WHERE name = ?", (novo_sql, tabela))
        conexao.commit()
    finally:
        conexao.close()


def _sql_de(db: Path, tabela: str) -> str:
    return str(_consultar(db, "SELECT sql FROM sqlite_master WHERE name = ?", (tabela,))[0][0])


def _abrir_pelas_duas_vias(db: Path) -> None:
    antes = _sha256(db)
    with pytest.raises(GraphIndexError) as na_escrita:
        abrir_escrita(db)
    with pytest.raises(GraphIndexError) as na_leitura:
        abrir_leitura(db)
    assert na_escrita.value.code == "INDEX_CORRUPT"
    assert na_leitura.value.code == "INDEX_CORRUPT"
    assert _sha256(db) == antes


def test_coluna_gerada_stored_em_trechos_fts_content_e_INDEX_CORRUPT_nas_duas_aberturas(
    db: Path,
) -> None:
    criar_esquema(db)
    original = _sql_de(db, "trechos_fts_content")
    assert original.endswith("c0, c1)")
    _trocar_sql(
        db,
        "trechos_fts_content",
        original[:-1] + ", gerada GENERATED ALWAYS AS (length(c0)) STORED)",
    )

    _abrir_pelas_duas_vias(db)


@pytest.mark.parametrize("sufixo", _TABELAS_DE_APOIO)
def test_qualquer_tabela_de_apoio_do_fts_alterada_e_INDEX_CORRUPT(db: Path, sufixo: str) -> None:
    criar_esquema(db)
    tabela = f"trechos_fts_{sufixo}"
    _trocar_sql(db, tabela, _sql_de(db, tabela) + " /* trocada */")

    _abrir_pelas_duas_vias(db)


# --- escrita --------------------------------------------------------------------------------


def _evidencia(arquivo: str, trecho: str, inicio: int = 0, fim: int = 4) -> Evidencia:
    return Evidencia(arquivo, trecho, inicio, fim, "normas", 1, "0.2.1")


def _gravar_nota(
    indice: IndiceEscrita,
    caminho: str,
    doc: str,
    citacoes: list[tuple[str, str, TipoAresta]],
) -> tuple[int, frozenset[store.ParSinapse]]:
    """Grava uma nota com um trecho por citação: (âncora do trecho, entidade, tipo)."""
    arquivo_id = indice.gravar_arquivo(
        caminho, mtime_ns=1, tamanho=10, sha256=doc, origem="prometeu"
    )
    nos = [No(doc, TipoNo.DOCUMENTO, f"Documento {doc}", caminho, None, {})]
    arestas: list[Aresta] = []
    textos: dict[str, str] = {}
    for ancora, entidade, tipo in citacoes:
        trecho = f"{doc}#^{ancora}"
        if all(n.id != trecho for n in nos):
            nos.append(No(trecho, TipoNo.TRECHO, ancora, caminho, ancora, {}))
            textos[trecho] = f"texto do trecho {ancora}"
            arestas.append(
                Aresta(doc, trecho, TipoAresta.CONTEM, _evidencia(caminho, trecho, 0, 1))
            )
        tipo_no = TipoNo.TAG if tipo is TipoAresta.MARCADO_COM else TipoNo.NORMA
        nos.append(No(entidade, tipo_no, entidade, None, None, {}))
        origem = doc if tipo is TipoAresta.MARCADO_COM else trecho
        arestas.append(Aresta(origem, entidade, tipo, _evidencia(caminho, trecho)))
    indice.gravar_nos(arquivo_id, nos, textos=textos)
    pares = indice.gravar_arestas(arquivo_id, arestas)
    return arquivo_id, pares


def _sinapses(indice: IndiceEscrita) -> dict[tuple[str, str, str], tuple[int, int]]:
    linhas = indice.conexao.execute(
        "SELECT origem, destino, tipo, ocorrencias, documentos FROM sinapses"
    ).fetchall()
    return {(o, d, t): (oc, dc) for o, d, t, oc, dc in linhas}


def _group_by_do_zero(indice: IndiceEscrita) -> dict[tuple[str, str, str], tuple[int, int]]:
    """Referência independente: agrega as ocorrências em Python (arquitetura 4.3, P1)."""

    def agregado(id_no: str) -> str:
        return id_no.split("#", 1)[0]

    ocorrencias: Counter[tuple[str, str, str]] = Counter()
    arquivos: dict[tuple[str, str, str], set[int]] = {}
    for origem, destino, tipo, arquivo_id in indice.conexao.execute(
        "SELECT origem, destino, tipo, arquivo_id FROM arestas WHERE tipo <> 'contem'"
    ):
        chave = (agregado(origem), agregado(destino), tipo)
        ocorrencias[chave] += 1
        arquivos.setdefault(chave, set()).add(arquivo_id)
    return {chave: (n, len(arquivos[chave])) for chave, n in ocorrencias.items()}


def test_gravar_arquivo_faz_upsert_e_mantem_o_id(indice: IndiceEscrita) -> None:
    primeiro = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=10, sha256="h1", origem="usuario")
    segundo = indice.gravar_arquivo("a.md", mtime_ns=2, tamanho=11, sha256="h2", origem="usuario")

    assert primeiro == segundo
    arquivos = indice.arquivos()
    assert list(arquivos) == ["a.md"]
    registro = arquivos["a.md"]
    assert (registro.id, registro.mtime_ns, registro.tamanho, registro.sha256) == (
        primeiro,
        2,
        11,
        "h2",
    )


def test_gravar_arquivo_recusa_origem_desconhecida(indice: IndiceEscrita) -> None:
    with pytest.raises(ValueError, match="origem"):
        indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="outra")


def test_gravar_nos_atributos_em_json_canonico_e_listas_ordenadas(
    indice: IndiceEscrita,
) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="prometeu")
    no = No(
        "doc-11111111",
        TipoNo.DOCUMENTO,
        "Título",
        "a.md",
        None,
        {"z": 1, "autores": ("Zé", "Ana"), "a": "ç"},
    )

    indice.gravar_nos(arquivo_id, [no])

    bruto = indice.conexao.execute("SELECT atributos FROM nos WHERE id = 'doc-11111111'").fetchone()
    assert bruto == ('{"a":"ç","autores":["Ana","Zé"],"z":1}',)


def test_entidade_compartilhada_nasce_uma_vez(indice: IndiceEscrita) -> None:
    _gravar_nota(indice, "a.md", "doc-aaaaaaaa", [("p-0001", "norma-lei-1-2000", TipoAresta.CITA)])
    _gravar_nota(indice, "b.md", "doc-bbbbbbbb", [("p-0001", "norma-lei-1-2000", TipoAresta.CITA)])

    contagem = indice.conexao.execute("SELECT COUNT(*) FROM nos WHERE tipo = 'norma'").fetchone()
    fts = indice.conexao.execute(
        "SELECT COUNT(*) FROM trechos_fts WHERE trechos_fts MATCH ?", ('"norma"',)
    ).fetchone()
    assert contagem == (1,)
    assert fts == (1,)  # um rid, uma linha no FTS


def test_no_de_arquivo_com_id_repetido_e_erro(indice: IndiceEscrita) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="prometeu")
    no = No("doc-11111111", TipoNo.DOCUMENTO, "T", "a.md", None, {})
    indice.gravar_nos(arquivo_id, [no])

    with pytest.raises(sqlite3.IntegrityError):
        indice.gravar_nos(arquivo_id, [no])


@pytest.mark.parametrize(
    ("id_no", "tipo"),
    [
        ("norma-lei#x", TipoNo.NORMA),  # entidade nunca tem '#'
        ("doc-11111111", TipoNo.TRECHO),  # trecho precisa de "<doc>#..."
        ("#^p-0001", TipoNo.TRECHO),  # sem documento
        ("doc-11111111#s-0001", TipoNo.DOCUMENTO),
    ],
)
def test_ids_incoerentes_com_o_tipo_sao_recusados(
    indice: IndiceEscrita, id_no: str, tipo: TipoNo
) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="prometeu")
    dono = None if tipo in {TipoNo.NORMA} else "a.md"

    with pytest.raises(ValueError, match="id"):
        indice.gravar_nos(arquivo_id, [No(id_no, tipo, "T", dono, None, {})])


def test_no_com_arquivo_diferente_do_arquivo_id_e_recusado(indice: IndiceEscrita) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="prometeu")

    with pytest.raises(ValueError, match="arquivo"):
        indice.gravar_nos(
            arquivo_id, [No("doc-11111111", TipoNo.DOCUMENTO, "T", "outro.md", None, {})]
        )


def test_texto_do_fts_e_cortado_no_teto(indice: IndiceEscrita) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="usuario")
    no = No("nota-1#b-0001", TipoNo.TRECHO, "T", "a.md", "b-0001", {})
    indice.gravar_nos(arquivo_id, [no], textos={no.id: "a" * (MAX_TRECHO_FTS + 50) + " fim"})

    (tamanho,) = indice.conexao.execute("SELECT length(texto) FROM trechos_fts").fetchone()
    assert tamanho == MAX_TRECHO_FTS


def test_gravar_arestas_repetidas_viram_uma_ocorrencia(indice: IndiceEscrita) -> None:
    arquivo_id, _ = _gravar_nota(
        indice, "a.md", "doc-aaaaaaaa", [("p-0001", "norma-lei-1-2000", TipoAresta.CITA)]
    )
    repetida = Aresta(
        "doc-aaaaaaaa#^p-0001",
        "norma-lei-1-2000",
        TipoAresta.CITA,
        _evidencia("a.md", "doc-aaaaaaaa#^p-0001"),
    )

    indice.gravar_arestas(arquivo_id, [repetida, repetida])

    assert indice.conexao.execute(
        "SELECT COUNT(*) FROM arestas WHERE tipo = 'cita'"
    ).fetchone() == (1,)


def test_gravar_arestas_com_evidencia_de_outro_arquivo_e_recusado(
    indice: IndiceEscrita,
) -> None:
    arquivo_id, _ = _gravar_nota(indice, "a.md", "doc-aaaaaaaa", [])
    aresta = Aresta("a", "b", TipoAresta.CITA, _evidencia("b.md", "t"))

    with pytest.raises(ValueError, match="arquivo"):
        indice.gravar_arestas(arquivo_id, [aresta])


def test_apagar_derivado_remove_cascata_e_fts_e_mantem_entidades(
    indice: IndiceEscrita,
) -> None:
    arquivo_a, _ = _gravar_nota(
        indice, "a.md", "doc-aaaaaaaa", [("p-0001", "norma-lei-1-2000", TipoAresta.CITA)]
    )
    _gravar_nota(indice, "b.md", "doc-bbbbbbbb", [("p-0001", "norma-lei-1-2000", TipoAresta.CITA)])
    indice.gravar_links(arquivo_a, [Link("Outra nota", None, "p-0001", 0, 5, "wikilink")])
    indice.gravar_diagnosticos(arquivo_a, [Diagnostic("INDEX_LIMIT", "m", Severity.WARNING)])

    pares = indice.apagar_derivado(arquivo_a)

    assert pares == {store.ParSinapse("doc-aaaaaaaa", "norma-lei-1-2000", TipoAresta.CITA)}
    conexao = indice.conexao
    for tabela in ("arestas", "links", "diagnosticos"):
        assert conexao.execute(
            f"SELECT COUNT(*) FROM {tabela} WHERE arquivo_id = ?", (arquivo_a,)
        ).fetchone() == (0,)
    assert conexao.execute(
        "SELECT COUNT(*) FROM nos WHERE arquivo_id = ?", (arquivo_a,)
    ).fetchone() == (0,)
    assert conexao.execute(
        "SELECT COUNT(*) FROM arquivos WHERE id = ?", (arquivo_a,)
    ).fetchone() == (1,)
    restantes = {i for (i,) in conexao.execute("SELECT id FROM nos")}
    assert restantes == {"doc-bbbbbbbb", "doc-bbbbbbbb#^p-0001", "norma-lei-1-2000"}
    rids_fts = {r for (r,) in conexao.execute("SELECT rowid FROM trechos_fts")}
    rids_nos = {r for (r,) in conexao.execute("SELECT rid FROM nos")}
    assert rids_fts == rids_nos  # nenhum rid órfão no FTS


def test_apagar_arquivo_remove_tambem_a_linha_de_arquivos(indice: IndiceEscrita) -> None:
    arquivo_a, _ = _gravar_nota(
        indice, "a.md", "doc-aaaaaaaa", [("p-0001", "norma-lei-1-2000", TipoAresta.CITA)]
    )

    pares = indice.apagar_arquivo(arquivo_a)

    assert len(pares) == 1
    assert indice.arquivos() == {}
    assert indice.conexao.execute("SELECT COUNT(*) FROM arestas").fetchone() == (0,)


def test_cascata_do_banco_tambem_cobre_arquivos_apagados_por_fora(
    indice: IndiceEscrita,
) -> None:
    arquivo_a, _ = _gravar_nota(
        indice, "a.md", "doc-aaaaaaaa", [("p-0001", "norma-lei-1-2000", TipoAresta.CITA)]
    )

    indice.conexao.execute("DELETE FROM arquivos WHERE id = ?", (arquivo_a,))

    assert indice.conexao.execute("SELECT COUNT(*) FROM arestas").fetchone() == (0,)
    assert indice.conexao.execute(
        "SELECT COUNT(*) FROM nos WHERE arquivo_id IS NOT NULL"
    ).fetchone() == (0,)


# --- sinapses -------------------------------------------------------------------------------


def test_recalculo_de_sinapses_igual_ao_group_by_do_zero(indice: IndiceEscrita) -> None:
    lei = "norma-lei-1-2000"
    pares: set[store.ParSinapse] = set()
    _, p = _gravar_nota(
        indice,
        "a.md",
        "doc-aaaaaaaa",
        [
            ("p-0001", lei, TipoAresta.CITA),
            ("p-0002", lei, TipoAresta.CITA),
            ("p-0002", "tag-lgpd", TipoAresta.MARCADO_COM),
        ],
    )
    pares |= p
    _, p = _gravar_nota(indice, "b.md", "doc-bbbbbbbb", [("p-0001", lei, TipoAresta.CITA)])
    pares |= p

    indice.recalcular_sinapses(pares)

    assert _sinapses(indice) == _group_by_do_zero(indice)
    assert _sinapses(indice)[("doc-aaaaaaaa", lei, "cita")] == (2, 1)
    assert _sinapses(indice)[("doc-bbbbbbbb", lei, "cita")] == (1, 1)
    assert ("doc-aaaaaaaa", "tag-lgpd", "marcado_com") in _sinapses(indice)


def test_contem_nao_vira_sinapse(indice: IndiceEscrita) -> None:
    _, pares = _gravar_nota(indice, "a.md", "doc-aaaaaaaa", [("p-0001", "tag-x", TipoAresta.CITA)])

    indice.recalcular_sinapses(pares)

    assert {tipo for (_, _, tipo) in _sinapses(indice)} == {"cita"}
    assert all(par.tipo is not TipoAresta.CONTEM for par in pares)
    assert indice.conexao.execute(
        "SELECT COUNT(*) FROM arestas WHERE tipo = 'contem'"
    ).fetchone() == (1,)


def test_documentos_conta_arquivos_distintos_numa_mesma_sinapse(
    indice: IndiceEscrita,
) -> None:
    """Dois arquivos podem sustentar o mesmo par agregado (entidade → entidade)."""
    arquivo_a = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="a", origem="prometeu")
    arquivo_b = indice.gravar_arquivo("b.md", mtime_ns=1, tamanho=1, sha256="b", origem="prometeu")
    entidades = [
        No("norma-lei-1-2000-art-7", TipoNo.NORMA, "Art. 7", None, None, {}),
        No("norma-lei-1-2000", TipoNo.NORMA, "Lei 1", None, None, {}),
    ]
    indice.gravar_nos(arquivo_a, entidades)
    pares = indice.gravar_arestas(
        arquivo_a,
        [
            Aresta(
                entidades[0].id, entidades[1].id, TipoAresta.PARTE_DE, _evidencia("a.md", "x#^p-1")
            )
        ],
    )
    pares |= indice.gravar_arestas(
        arquivo_b,
        [
            Aresta(
                entidades[0].id, entidades[1].id, TipoAresta.PARTE_DE, _evidencia("b.md", "y#^p-1")
            )
        ],
    )

    indice.recalcular_sinapses(pares)

    assert _sinapses(indice) == {("norma-lei-1-2000-art-7", "norma-lei-1-2000", "parte_de"): (2, 2)}


def test_recalculo_incremental_acompanha_edicao_e_remocao(indice: IndiceEscrita) -> None:
    lei, outra = "norma-lei-1-2000", "norma-lei-2-2001"
    arquivo_a, pares = _gravar_nota(
        indice,
        "a.md",
        "doc-aaaaaaaa",
        [("p-0001", lei, TipoAresta.CITA), ("p-0002", lei, TipoAresta.CITA)],
    )
    _, pares_b = _gravar_nota(indice, "b.md", "doc-bbbbbbbb", [("p-0001", lei, TipoAresta.CITA)])
    indice.recalcular_sinapses(pares | pares_b)

    # edição de a.md: apaga o derivado e regrava só uma citação, de outra norma
    afetados = indice.apagar_derivado(arquivo_a)
    _, novos = _gravar_nota(indice, "a.md", "doc-aaaaaaaa", [("p-0001", outra, TipoAresta.CITA)])
    indice.recalcular_sinapses(afetados | novos)

    assert _sinapses(indice) == _group_by_do_zero(indice)
    assert ("doc-aaaaaaaa", lei, "cita") not in _sinapses(indice)  # o par zerado sumiu
    assert _sinapses(indice)[("doc-bbbbbbbb", lei, "cita")] == (1, 1)

    # remoção de b.md
    arquivo_b = indice.arquivos()["b.md"].id
    indice.recalcular_sinapses(indice.apagar_arquivo(arquivo_b))

    assert _sinapses(indice) == _group_by_do_zero(indice)
    assert set(_sinapses(indice)) == {("doc-aaaaaaaa", outra, "cita")}


def test_recalculo_so_toca_nos_pares_informados(indice: IndiceEscrita) -> None:
    lei = "norma-lei-1-2000"
    _, pares = _gravar_nota(indice, "a.md", "doc-aaaaaaaa", [("p-0001", lei, TipoAresta.CITA)])
    _, pares_b = _gravar_nota(indice, "b.md", "doc-bbbbbbbb", [("p-0001", lei, TipoAresta.CITA)])

    indice.recalcular_sinapses(pares)  # b.md ficou de fora de propósito

    assert set(_sinapses(indice)) == {("doc-aaaaaaaa", lei, "cita")}
    indice.recalcular_sinapses(pares_b)
    assert _sinapses(indice) == _group_by_do_zero(indice)


def test_recalculo_nao_confunde_documentos_com_prefixo_comum(indice: IndiceEscrita) -> None:
    lei = "norma-lei-1-2000"
    _, p1 = _gravar_nota(indice, "a.md", "doc-1", [("p-0001", lei, TipoAresta.CITA)])
    _, p2 = _gravar_nota(indice, "b.md", "doc-12", [("p-0001", lei, TipoAresta.CITA)])
    _, p3 = _gravar_nota(indice, "c.md", "doc-1!", [("p-0001", lei, TipoAresta.CITA)])

    indice.recalcular_sinapses(p1 | p2 | p3)

    assert _sinapses(indice) == _group_by_do_zero(indice)
    assert _sinapses(indice)[("doc-1", lei, "cita")] == (1, 1)


def test_linka_agrega_o_destino_no_documento(indice: IndiceEscrita) -> None:
    arquivo_a = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="a", origem="prometeu")
    arquivo_b = indice.gravar_arquivo("b.md", mtime_ns=1, tamanho=1, sha256="b", origem="prometeu")
    indice.gravar_nos(
        arquivo_a,
        [
            No("doc-aaaaaaaa", TipoNo.DOCUMENTO, "A", "a.md", None, {}),
            No("doc-aaaaaaaa#^p-0001", TipoNo.TRECHO, "p", "a.md", "p-0001", {}),
        ],
    )
    indice.gravar_nos(
        arquivo_b,
        [
            No("doc-bbbbbbbb", TipoNo.DOCUMENTO, "B", "b.md", None, {}),
            No("doc-bbbbbbbb#s-0001", TipoNo.SECAO, "s", "b.md", None, {}),
            No("doc-bbbbbbbb#^p-0001", TipoNo.TRECHO, "p", "b.md", "p-0001", {}),
        ],
    )
    ev = _evidencia("a.md", "doc-aaaaaaaa#^p-0001")
    pares = indice.gravar_arestas(
        arquivo_a,
        [
            Aresta("doc-aaaaaaaa#^p-0001", "doc-bbbbbbbb", TipoAresta.LINKA, ev),
            Aresta("doc-aaaaaaaa#^p-0001", "doc-bbbbbbbb#s-0001", TipoAresta.LINKA, ev),
            Aresta("doc-aaaaaaaa#^p-0001", "doc-bbbbbbbb#^p-0001", TipoAresta.LINKA, ev),
        ],
    )

    indice.recalcular_sinapses(pares)

    assert _sinapses(indice) == {("doc-aaaaaaaa", "doc-bbbbbbbb", "linka"): (3, 1)}


def test_recalcular_recusa_par_do_tipo_contem(indice: IndiceEscrita) -> None:
    with pytest.raises(ValueError, match="contem"):
        indice.recalcular_sinapses([store.ParSinapse("a", "b", TipoAresta.CONTEM)])


# --- invariantes e limpeza ------------------------------------------------------------------


def test_toda_aresta_tem_nos_existentes(indice: IndiceEscrita) -> None:
    _gravar_nota(
        indice,
        "a.md",
        "doc-aaaaaaaa",
        [
            ("p-0001", "norma-lei-1-2000", TipoAresta.CITA),
            ("p-0002", "tag-x", TipoAresta.MARCADO_COM),
        ],
    )

    assert indice.arestas_sem_no() == ()


def test_arestas_sem_no_acusa_origem_ou_destino_ausente(indice: IndiceEscrita) -> None:
    arquivo_id, _ = _gravar_nota(indice, "a.md", "doc-aaaaaaaa", [])
    indice.gravar_arestas(
        arquivo_id,
        [
            Aresta("doc-aaaaaaaa", "norma-fantasma", TipoAresta.CITA, _evidencia("a.md", "t")),
            Aresta("trecho-fantasma", "doc-aaaaaaaa", TipoAresta.LINKA, _evidencia("a.md", "t")),
        ],
    )

    assert indice.arestas_sem_no() == (
        ("doc-aaaaaaaa", "norma-fantasma", "cita"),
        ("trecho-fantasma", "doc-aaaaaaaa", "linka"),
    )


def test_remover_entidades_orfas_limpa_nos_fts_e_sinapses(indice: IndiceEscrita) -> None:
    lei, outra = "norma-lei-1-2000", "norma-lei-2-2001"
    arquivo_a, pares = _gravar_nota(
        indice,
        "a.md",
        "doc-aaaaaaaa",
        [("p-0001", lei, TipoAresta.CITA), ("p-0002", outra, TipoAresta.CITA)],
    )
    indice.recalcular_sinapses(pares)
    afetados = indice.apagar_derivado(arquivo_a)
    _, novos = _gravar_nota(indice, "a.md", "doc-aaaaaaaa", [("p-0001", lei, TipoAresta.CITA)])
    indice.recalcular_sinapses(afetados | novos)

    removidas = indice.remover_entidades_orfas()

    assert removidas == 1
    ids = {i for (i,) in indice.conexao.execute("SELECT id FROM nos WHERE tipo = 'norma'")}
    assert ids == {lei}
    rids_fts = {r for (r,) in indice.conexao.execute("SELECT rowid FROM trechos_fts")}
    assert rids_fts == {r for (r,) in indice.conexao.execute("SELECT rid FROM nos")}
    assert _sinapses(indice) == _group_by_do_zero(indice)


# --- links, diagnósticos, meta e transação --------------------------------------------------


def test_gravar_links_guarda_o_alvo_cru_e_a_chave_normalizada(indice: IndiceEscrita) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="usuario")
    links = [
        Link("Minha Nota", "s-0001", "b-0001", 2, 12, "wikilink"),
        Link("pasta/Outra.md", None, "b-0001", 15, 20, "markdown"),
    ]

    indice.gravar_links(arquivo_id, links)

    linhas = indice.conexao.execute(
        "SELECT trecho, alvo_chave, ancora_alvo, inicio, fim FROM links ORDER BY inicio"
    ).fetchall()
    assert linhas == [
        ("b-0001", "minha nota", "s-0001", 2, 12),
        ("b-0001", "pasta/outra", None, 15, 20),
    ]
    assert indice.arquivos_com_link_para("minha nota") == (arquivo_id,)
    assert indice.arquivos_com_link_para("inexistente") == ()


def test_chave_do_alvo_e_nfc_minuscula_e_sem_extensao() -> None:
    assert store.chave_do_alvo("Ac\u0327ão.MD") == store.chave_do_alvo("Ação")
    assert store.chave_do_alvo("  Nota ") == "nota"


def test_diagnosticos_guardam_so_codigo_severidade_e_contagem(indice: IndiceEscrita) -> None:
    arquivo_id = indice.gravar_arquivo("a.md", mtime_ns=1, tamanho=1, sha256="h", origem="usuario")
    avisos = [
        Diagnostic("INDEX_LIMIT", "CANARIO texto do documento", Severity.WARNING, count=3),
        Diagnostic("INDEX_LIMIT", "outro CANARIO", Severity.WARNING, count=2),
        Diagnostic("LINK_TARGET_MISSING", "m", Severity.WARNING),
    ]

    indice.gravar_diagnosticos(arquivo_id, avisos)

    linhas = indice.conexao.execute(
        "SELECT codigo, severidade, ancora, contagem FROM diagnosticos ORDER BY codigo"
    ).fetchall()
    assert linhas == [
        ("INDEX_LIMIT", "WARNING", None, 5),
        ("LINK_TARGET_MISSING", "WARNING", None, 1),
    ]
    assert "CANARIO" not in repr(indice.conexao.execute("SELECT * FROM diagnosticos").fetchall())


def test_meta_leitura_gravacao_e_geracao(indice: IndiceEscrita) -> None:
    assert indice.ler_meta("inexistente") is None

    indice.gravar_meta("atualizado_em", "2026-12-14T10:00:00Z")
    indice.gravar_meta("atualizado_em", "2026-12-14T11:00:00Z")

    assert indice.ler_meta("atualizado_em") == "2026-12-14T11:00:00Z"
    assert indice.ler_meta("geracao") == "0"
    assert indice.incrementar_geracao() == 1
    assert indice.incrementar_geracao() == 2
    assert indice.ler_meta("geracao") == "2"
    assert indice.meta()["esquema_versao"] == "1"


def test_transacao_confirma_e_desfaz(indice: IndiceEscrita) -> None:
    with indice.transacao():
        indice.gravar_meta("a", "1")
    assert indice.ler_meta("a") == "1"

    with pytest.raises(RuntimeError, match="falha de teste"), indice.transacao():
        indice.gravar_meta("b", "2")
        raise RuntimeError("falha de teste")

    assert indice.ler_meta("b") is None
    assert not indice.conexao.in_transaction


def test_transacao_aninhada_e_recusada(indice: IndiceEscrita) -> None:
    with indice.transacao(), pytest.raises(RuntimeError, match="transação"), indice.transacao():
        pass


def test_concluir_passada_nao_quebra_e_deixa_o_wal_consistente(indice: IndiceEscrita) -> None:
    indice.gravar_meta("x", "y")

    indice.concluir_passada()

    assert indice.ler_meta("x") == "y"


class _ConexaoComCommitQueFalha:
    """Delega à conexão real, mas o ``COMMIT`` falha com a transação ainda ativa."""

    def __init__(self, real: sqlite3.Connection) -> None:
        self.real = real
        self.instrucoes: list[str] = []
        self.falhar_commit = True

    @property
    def in_transaction(self) -> bool:
        return self.real.in_transaction

    def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:
        self.instrucoes.append(sql)
        if sql == "COMMIT" and self.falhar_commit:
            raise sqlite3.OperationalError("falha simulada no COMMIT")
        return self.real.execute(sql, *args)

    def __getattr__(self, nome: str) -> Any:
        return getattr(self.real, nome)


def test_falha_no_commit_faz_rollback_e_nao_contamina_a_proxima_transacao(
    indice: IndiceEscrita,
) -> None:
    falsa = _ConexaoComCommitQueFalha(indice.conexao)
    indice._conexao = falsa  # type: ignore[assignment]

    with pytest.raises(sqlite3.OperationalError, match="simulada"), indice.transacao():
        indice.gravar_meta("perdida", "1")

    assert falsa.instrucoes[-2:] == ["COMMIT", "ROLLBACK"]
    assert not falsa.in_transaction
    falsa.falhar_commit = False
    with indice.transacao():  # não pode dizer "já existe uma transação aberta"
        indice.gravar_meta("seguinte", "2")
    assert indice.ler_meta("perdida") is None
    assert indice.ler_meta("seguinte") == "2"
