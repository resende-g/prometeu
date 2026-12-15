"""Store do grafo em arquivo real: WAL, duas conexões e leitura concorrente (arquitetura 4.4, 5)."""

import sqlite3
from pathlib import Path

import pytest

from prometeu.graph.modelo import Aresta, Evidencia, No, TipoAresta, TipoNo
from prometeu.graph.store import IndiceEscrita, abrir_escrita, abrir_leitura, criar_esquema


def _contar_documentos(conexao: sqlite3.Connection) -> int:
    return int(conexao.execute("SELECT COUNT(*) FROM nos WHERE tipo = 'documento'").fetchone()[0])


def _gravar_documento(escrita: IndiceEscrita, caminho: str, doc: str) -> None:
    arquivo_id = escrita.gravar_arquivo(
        caminho, mtime_ns=1, tamanho=1, sha256=doc, origem="prometeu"
    )
    trecho = f"{doc}#^p-0001"
    escrita.gravar_nos(
        arquivo_id,
        [
            No(doc, TipoNo.DOCUMENTO, f"Documento {doc}", caminho, None, {}),
            No(trecho, TipoNo.TRECHO, "p-0001", caminho, "p-0001", {}),
            No("tag-lgpd", TipoNo.TAG, "lgpd", None, None, {}),
        ],
        textos={trecho: "Lei geral de proteção de dados"},
    )
    pares = escrita.gravar_arestas(
        arquivo_id,
        [
            Aresta(
                doc,
                "tag-lgpd",
                TipoAresta.MARCADO_COM,
                Evidencia(caminho, trecho, 0, 4, "tags", 1, "0.2.1"),
            )
        ],
    )
    escrita.recalcular_sinapses(pares)


def test_indice_novo_nasce_em_wal_e_persiste_o_modo(tmp_path: Path) -> None:
    db = tmp_path / ".prometeu" / "indice.sqlite"
    db.parent.mkdir()

    criar_esquema(db)

    conexao = sqlite3.connect(db)
    try:
        assert conexao.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conexao.close()
    with abrir_escrita(db) as escrita:
        assert escrita.conexao.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_leitor_ro_ve_so_o_que_foi_confirmado(tmp_path: Path) -> None:
    db = tmp_path / "indice.sqlite"
    with abrir_escrita(db) as escrita:
        leitor = abrir_leitura(db)
        try:
            with escrita.transacao():
                _gravar_documento(escrita, "a.md", "doc-aaaaaaaa")
                assert _contar_documentos(leitor) == 0  # ainda não confirmado
            assert _contar_documentos(leitor) == 1  # WAL: o leitor vê o último commit
        finally:
            leitor.close()


def test_leitor_nao_ve_transacao_desfeita(tmp_path: Path) -> None:
    db = tmp_path / "indice.sqlite"
    with abrir_escrita(db) as escrita:
        leitor = abrir_leitura(db)
        try:
            with pytest.raises(RuntimeError), escrita.transacao():
                _gravar_documento(escrita, "a.md", "doc-aaaaaaaa")
                raise RuntimeError("falha no meio da nota")
            assert _contar_documentos(leitor) == 0
            assert escrita.arquivos() == {}
        finally:
            leitor.close()


def test_leitura_consistente_durante_transacao_de_leitura_aberta(tmp_path: Path) -> None:
    """Snapshot do WAL: quem começou a ler antes do commit continua vendo o estado antigo."""
    db = tmp_path / "indice.sqlite"
    with abrir_escrita(db) as escrita:
        with escrita.transacao():
            _gravar_documento(escrita, "a.md", "doc-aaaaaaaa")
        leitor = abrir_leitura(db)
        try:
            leitor.execute("BEGIN")
            assert _contar_documentos(leitor) == 1
            with escrita.transacao():
                _gravar_documento(escrita, "b.md", "doc-bbbbbbbb")
            assert _contar_documentos(leitor) == 1
            leitor.execute("COMMIT")
            assert _contar_documentos(leitor) == 2
        finally:
            leitor.close()


def test_duas_conexoes_de_escrita_serializam_com_busy_timeout(tmp_path: Path) -> None:
    db = tmp_path / "indice.sqlite"
    with abrir_escrita(db) as primeira, abrir_escrita(db) as segunda:
        segunda.conexao.execute("PRAGMA busy_timeout = 50")
        with primeira.transacao():
            primeira.gravar_meta("quem", "primeira")
            with pytest.raises(sqlite3.OperationalError, match="locked"), segunda.transacao():
                pass  # pragma: no cover - não chega aqui
        with segunda.transacao():
            assert segunda.ler_meta("quem") == "primeira"
            segunda.gravar_meta("quem", "segunda")
        assert primeira.ler_meta("quem") == "segunda"


def test_reabrir_o_indice_preserva_os_dados_e_a_geracao(tmp_path: Path) -> None:
    db = tmp_path / "indice.sqlite"
    with abrir_escrita(db) as escrita:
        with escrita.transacao():
            _gravar_documento(escrita, "a.md", "doc-aaaaaaaa")
            escrita.incrementar_geracao()
        escrita.concluir_passada()

    with abrir_escrita(db) as escrita:
        assert set(escrita.arquivos()) == {"a.md"}
        assert escrita.ler_meta("geracao") == "1"
        assert escrita.arestas_sem_no() == ()
        sinapse = escrita.conexao.execute(
            "SELECT origem, destino, tipo, ocorrencias FROM sinapses"
        ).fetchall()
        assert sinapse == [("doc-aaaaaaaa", "tag-lgpd", "marcado_com", 1)]


def test_fechar_remove_os_arquivos_auxiliares_do_wal(tmp_path: Path) -> None:
    db = tmp_path / "indice.sqlite"
    with abrir_escrita(db) as escrita:
        with escrita.transacao():
            _gravar_documento(escrita, "a.md", "doc-aaaaaaaa")

    assert sorted(p.name for p in tmp_path.iterdir()) == ["indice.sqlite"]


def test_leitor_continua_funcionando_depois_que_o_escritor_fecha(tmp_path: Path) -> None:
    db = tmp_path / "indice.sqlite"
    escrita = abrir_escrita(db)
    with escrita.transacao():
        _gravar_documento(escrita, "a.md", "doc-aaaaaaaa")
    leitor = abrir_leitura(db)
    try:
        escrita.fechar()
        busca = leitor.execute(
            "SELECT n.id FROM trechos_fts AS f JOIN nos AS n ON n.rid = f.rowid "
            "WHERE trechos_fts MATCH ?",
            ('"protecao"',),
        ).fetchall()
        assert busca == [("doc-aaaaaaaa#^p-0001",)]
    finally:
        leitor.close()
