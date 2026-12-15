"""Testes de segurança T18: índice SQLite trocado por terceiro.

``trusted_schema=OFF``, ``quick_check``, conferência do esquema; leitores em ``query_only``.

Contrato (arquitetura 4.4 e seção 8):

- Abrir **para escrita** (indexador): ``quick_check`` e conferência do esquema contra o
  esperado; divergência → ``GraphIndexError`` ``INDEX_CORRUPT``, sem apagar o arquivo
  (reconstrução só com ``--rebuild``).
- Abrir **para leitura** (``ConsultasSQLite``): ``file:...?mode=ro`` com ``uri=True``,
  ``PRAGMA query_only=ON`` e ``trusted_schema=OFF``; esquema de outra versão →
  ``INDEX_OUTDATED``; arquivo ausente → ``INDEX_MISSING`` (e nunca cria o arquivo).
- ``verificar_fts5_disponivel()`` falha com ``INDEX_FTS5_MISSING`` (exit 8).

As falhas simuladas usam fábricas de ``sqlite3.connect`` (``factory=``) e o autorizador do
SQLite: ``sqlite3.Connection.execute`` não aceita ``monkeypatch`` (tipo em C).

Nomes a confirmar na G9/G10: ``prometeu.graph.store.criar_esquema(db)``,
``verificar_fts5_disponivel()``, ``prometeu.graph.indexer.indexar_vault(vault, *,
reconstruir=False)``.
"""

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import escrever_nota_documento, vault_sintetico

from prometeu.document.contracts import GraphIndexError


def _sha256(arquivo: Path) -> str:
    return hashlib.sha256(arquivo.read_bytes()).hexdigest()


def _indice_do_vault(tmp_path: Path) -> tuple[Path, Path]:
    """(vault, caminho do índice) com um índice real já criado pelo indexador."""
    from prometeu.graph.indexer import indexar_vault

    vault = vault_sintetico(tmp_path)
    indexar_vault(vault)
    return vault, vault / ".prometeu" / "indice.sqlite"


def _adulterar(db: Path, sql: str) -> None:
    conexao = sqlite3.connect(db)
    try:
        conexao.executescript(sql)
        conexao.commit()
    finally:
        conexao.close()


_ADULTERACOES = {
    "gatilho_malicioso": (
        "CREATE TRIGGER trigger_malicioso AFTER INSERT ON nos "
        "BEGIN SELECT raise(ABORT, 'injetado'); END;"
    ),
    "tabela_extra": "CREATE TABLE tabela_extra (x INT);",
    "visao_extra": "CREATE VIEW visao_extra AS SELECT id FROM nos;",
    "coluna_renomeada": "ALTER TABLE diagnosticos RENAME COLUMN contagem TO contagem_outra;",
}


class TestAberturaParaEscrita:
    """Indexador (gate G): índice adulterado → ``INDEX_CORRUPT``, arquivo preservado."""

    @pytest.mark.parametrize("adulteracao", sorted(_ADULTERACOES))
    def test_indice_com_esquema_divergente_e_recusado_sem_apagar(
        self, tmp_path: Path, adulteracao: str
    ) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault, db = _indice_do_vault(tmp_path)
        _adulterar(db, _ADULTERACOES[adulteracao])
        antes = _sha256(db)

        with pytest.raises(GraphIndexError) as caught:
            indexar_vault(vault)

        assert caught.value.code == "INDEX_CORRUPT"
        assert caught.value.exit_code == 8
        assert _sha256(db) == antes  # não foi reconstruído nem apagado sem `--rebuild`

    def test_arquivo_que_nao_e_sqlite_e_INDEX_CORRUPT(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = vault_sintetico(tmp_path)
        db = vault / ".prometeu" / "indice.sqlite"
        db.parent.mkdir(parents=True, exist_ok=True)
        db.write_bytes(b"isto nao e um banco SQLite" * 100)

        with pytest.raises(GraphIndexError) as caught:
            indexar_vault(vault)
        assert caught.value.code == "INDEX_CORRUPT"

    def test_paginas_corrompidas_sao_INDEX_CORRUPT(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault, db = _indice_do_vault(tmp_path)
        bruto = bytearray(db.read_bytes())
        tamanho_pagina = int.from_bytes(bruto[16:18], "big") or 65536
        assert len(bruto) >= 2 * tamanho_pagina
        for posicao in range(tamanho_pagina, tamanho_pagina + 120):  # cabeçalho da 2ª página
            bruto[posicao] = 0xFF
        db.write_bytes(bytes(bruto))

        with pytest.raises(GraphIndexError) as caught:
            indexar_vault(vault)
        assert caught.value.code == "INDEX_CORRUPT"

    def test_rebuild_explicito_elimina_o_gatilho_e_preserva_os_dados(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault, db = _indice_do_vault(tmp_path)
        _adulterar(db, _ADULTERACOES["gatilho_malicioso"])

        avisos = indexar_vault(vault, reconstruir=True)

        assert "INDEX_SCHEMA_REBUILT" in [a.code for a in avisos]
        conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            gatilhos = conexao.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
            titulos = conexao.execute("SELECT titulo FROM nos WHERE id = 'doc-11111111'")
            assert gatilhos.fetchall() == []
            assert titulos.fetchall() == [("Documento de teste",)]
        finally:
            conexao.close()


class TestAberturaParaLeitura:
    """Leitores (gate G): ``mode=ro``, ``query_only``, ``trusted_schema=OFF``."""

    def test_consultas_abrem_o_banco_somente_leitura_e_sem_schema_confiavel(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.store import criar_esquema

        db = tmp_path / "indice.sqlite"
        criar_esquema(db)
        conexoes: list[sqlite3.Connection] = []
        chamadas: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        original = sqlite3.connect

        class Espiao(sqlite3.Connection):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                conexoes.append(self)

        def conectar(*args: Any, **kwargs: Any) -> sqlite3.Connection:
            chamadas.append((args, dict(kwargs)))
            kwargs.setdefault("factory", Espiao)
            return original(*args, **kwargs)

        monkeypatch.setattr(sqlite3, "connect", conectar)
        ConsultasSQLite(db)

        assert conexoes, "a conexão de leitura precisa passar por sqlite3.connect"
        assert any(
            str(args[0]).startswith("file:") and "mode=ro" in str(args[0]) and kwargs.get("uri")
            for args, kwargs in chamadas
        )
        for conexao in conexoes:
            assert conexao.execute("PRAGMA query_only").fetchone()[0] == 1
            assert conexao.execute("PRAGMA trusted_schema").fetchone()[0] == 0
            with pytest.raises(sqlite3.DatabaseError):
                conexao.execute("INSERT INTO meta (chave, valor) VALUES ('x', 'y')")

    def test_leitor_nao_dispara_gatilho_de_indice_adulterado(self, tmp_path: Path) -> None:
        """O leitor recusa o índice com gatilho (``INDEX_CORRUPT``), sem tocar no arquivo.

        Mesma política do indexador: o índice é derivado e sempre reconstruível
        (``prometeu index --rebuild``); objeto de esquema inesperado nunca é consultado.
        """
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.store import criar_esquema

        db = tmp_path / "indice.sqlite"
        criar_esquema(db)
        _adulterar(
            db,
            "CREATE TRIGGER espiao AFTER INSERT ON nos BEGIN "
            "INSERT INTO meta (chave, valor) VALUES ('disparou', '1'); END;",
        )
        antes = _sha256(db)

        with pytest.raises(GraphIndexError) as caught:
            ConsultasSQLite(db)

        assert caught.value.code == "INDEX_CORRUPT"
        assert caught.value.exit_code == 8
        assert _sha256(db) == antes  # leitura não altera nem o arquivo principal
        conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            # o efeito do gatilho (a linha em ``meta``) nunca aconteceu
            assert conexao.execute("SELECT 1 FROM meta WHERE chave = 'disparou'").fetchall() == []
        finally:
            conexao.close()

    def test_indice_ausente_e_INDEX_MISSING_e_nao_cria_o_arquivo(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "nao-existe.sqlite"

        with pytest.raises(GraphIndexError) as caught:
            ConsultasSQLite(db)

        assert caught.value.code == "INDEX_MISSING"
        assert caught.value.exit_code == 8
        assert not db.exists()  # mode=ro nunca cria

    @pytest.mark.parametrize(
        "alteracao",
        [
            "PRAGMA user_version = 999;",
            "UPDATE meta SET valor = '999' WHERE chave = 'esquema_versao';",
        ],
        ids=["user_version", "meta"],
    )
    def test_esquema_de_outra_versao_e_INDEX_OUTDATED(self, tmp_path: Path, alteracao: str) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.store import criar_esquema

        db = tmp_path / "indice.sqlite"
        criar_esquema(db)
        _adulterar(db, alteracao)

        with pytest.raises(GraphIndexError) as caught:
            ConsultasSQLite(db)

        assert caught.value.code == "INDEX_OUTDATED"
        assert caught.value.exit_code == 8


class _ConexaoSemFts5(sqlite3.Connection):
    """Conexão cujo autorizador nega ``CREATE VIRTUAL TABLE ... USING fts5``."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.set_authorizer(self._autorizar)

    @staticmethod
    def _autorizar(acao: int, arg1: Any, arg2: Any, banco: Any, origem: Any) -> int:
        if acao == sqlite3.SQLITE_CREATE_VTABLE and str(arg2).lower() == "fts5":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK


def _simular_sqlite_sem_fts5(monkeypatch: pytest.MonkeyPatch) -> None:
    original = sqlite3.connect

    def conectar(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        kwargs["factory"] = _ConexaoSemFts5
        return original(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", conectar)


class TestIndiceHostilFTS5:
    """Checagem de FTS5 na inicialização (gate G)."""

    def test_o_simulador_nega_fts5_e_deixa_o_resto_funcionar(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A própria simulação funciona (já vale hoje)."""
        _simular_sqlite_sem_fts5(monkeypatch)
        conexao = sqlite3.connect(":memory:")
        conexao.execute("CREATE TABLE t (x INT)")  # tabela comum passa
        with pytest.raises(sqlite3.DatabaseError):
            conexao.execute("CREATE VIRTUAL TABLE temp.f USING fts5(x)")
        conexao.close()

    def test_fts5_ausente_levanta_INDEX_FTS5_MISSING(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from prometeu.graph.store import verificar_fts5_disponivel

        _simular_sqlite_sem_fts5(monkeypatch)

        with pytest.raises(GraphIndexError) as caught:
            verificar_fts5_disponivel()

        assert caught.value.code == "INDEX_FTS5_MISSING"
        assert caught.value.exit_code == 8

    def test_indexador_sem_fts5_levanta_INDEX_FTS5_MISSING(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = vault_sintetico(tmp_path)
        _simular_sqlite_sem_fts5(monkeypatch)

        with pytest.raises(GraphIndexError) as caught:
            indexar_vault(vault)

        assert caught.value.code == "INDEX_FTS5_MISSING"


class TestIndiceHostilReconstrucao:
    """Reconstrução por esquema divergente (gate G)."""

    def test_mudanca_versao_esquema_forca_reconstrucao_e_preserva_os_dados(
        self, tmp_path: Path
    ) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault, db = _indice_do_vault(tmp_path)
        escrever_nota_documento(vault, "doc-12121212", "Segunda", "Texto da segunda nota.")
        indexar_vault(vault)
        _adulterar(db, "UPDATE meta SET valor = '999' WHERE chave = 'esquema_versao';")

        avisos = indexar_vault(vault)

        assert [a.code for a in avisos].count("INDEX_SCHEMA_REBUILT") == 1
        conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            versao = conexao.execute("SELECT valor FROM meta WHERE chave = 'esquema_versao'")
            ids = conexao.execute("SELECT id FROM nos WHERE tipo = 'documento' ORDER BY id")
            assert versao.fetchall() != [("999",)]

            # o vault sintético também tem a nota do usuário (id de nota: hash do caminho) e as
            # 2 notas de entidade geradas pelo passo 8 (G11), com id de nota pelo caminho
            def id_de_nota(caminho: str) -> str:
                return "nota-" + hashlib.sha256(caminho.encode()).hexdigest()[:16]

            esperados = [
                "doc-11111111",
                "doc-12121212",
                id_de_nota("Minha nota.md"),
                id_de_nota("prometeu/normas/lei-13709-2018-art-7.md"),
                id_de_nota("prometeu/normas/lei-13709-2018.md"),
            ]
            assert ids.fetchall() == [(i,) for i in sorted(esperados)]
        finally:
            conexao.close()
        temporarios = [p.name for p in db.parent.iterdir() if p.name.endswith((".tmp", ".new"))]
        assert temporarios == []  # o arquivo novo foi trocado por os.replace, sem sobras
