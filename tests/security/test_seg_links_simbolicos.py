"""Testes de segurança T2: link simbólico e junção do Windows.

A varredura do indexador (gate G) não segue links; a publicação (gate F) recusa componentes
que sejam link simbólico ou ponto de reanálise (junção).
"""

import subprocess
import sys
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.support.semantic import rich_document

from prometeu.document.contracts import InputError
from prometeu.document.ingest import DocumentFormat, MarkdownOptions, SourceFile
from prometeu.markdown.exporter import MarkdownNoteExporter
from prometeu.vault.layout import VaultLayout, is_link
from prometeu.vault.publish import publish_document


def _criar_symlink(link: Path, alvo: Path, *, diretorio: bool = False) -> None:
    """Cria o symlink ou pula o teste (Windows sem privilégio/modo desenvolvedor)."""
    try:
        link.symlink_to(alvo, target_is_directory=diretorio)
    except (OSError, NotImplementedError) as erro:
        pytest.skip(f"symlink sem privilégio nesta plataforma: {type(erro).__name__}")


class TestIsLink:
    """is_link detecta symlink e junção (já vale hoje)."""

    def test_is_link_falso_para_arquivo_regular(self, tmp_path: Path) -> None:
        arquivo = tmp_path / "regular.txt"
        arquivo.write_text("x")
        info = arquivo.stat()
        assert is_link(info) is False

    def test_is_link_falso_para_diretorio_regular(self, tmp_path: Path) -> None:
        info = tmp_path.stat()
        assert is_link(info) is False

    def test_is_link_verdadeiro_para_symlink(self, tmp_path: Path) -> None:
        alvo = tmp_path / "alvo.txt"
        alvo.write_text("x")
        link = tmp_path / "link.txt"
        _criar_symlink(link, alvo)
        info = link.lstat()
        assert is_link(info) is True

    @pytest.mark.skipif(sys.platform != "win32", reason="junção é do Windows")
    def test_is_link_verdadeiro_para_juncao_windows(self, tmp_path: Path) -> None:
        fora = tmp_path / "fora"
        fora.mkdir()
        juncao = tmp_path / "juncao"
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(juncao), str(fora)], capture_output=True
        )
        if result.returncode != 0:
            pytest.skip("não foi possível criar a junção")
        try:
            info = juncao.lstat()
            assert is_link(info) is True
        finally:
            with suppress(OSError):
                subprocess.run(["cmd", "/c", "rmdir", str(juncao)])


class TestVaultLayoutRecusaLinks:
    """VaultLayout recusa componentes que são link/junção (já vale hoje)."""

    def test_diretorio_symlink_em_prometeu_e_recusado(self, tmp_path: Path) -> None:
        fora = tmp_path / "fora"
        fora.mkdir()
        vault = tmp_path / "vault"
        vault.mkdir()
        (vault / "prometeu").mkdir()
        _criar_symlink(vault / "prometeu" / "documentos", fora, diretorio=True)
        layout = VaultLayout(vault)
        with pytest.raises(InputError) as caught:
            layout.note_path("documentos", "a.md")
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    def test_arquivo_symlink_em_documentos_e_recusado_por_note_path(self, tmp_path: Path) -> None:
        # layout.py:146-150 (_file): lstat do arquivo + is_link recusa o link de arquivo
        fora = tmp_path / "fora"
        fora.mkdir()
        (fora / "alvo.md").write_text("x")
        vault = tmp_path / "vault"
        vault.mkdir()  # o Prometeu não cria a raiz do vault
        layout = VaultLayout(vault)
        layout.ensure()
        _criar_symlink(vault / "prometeu" / "documentos" / "a.md", fora / "alvo.md")
        with pytest.raises(InputError) as caught:
            layout.note_path("documentos", "a.md")
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    @pytest.mark.parametrize("force", [False, True])
    def test_publicacao_nao_escreve_atraves_de_symlink_de_arquivo(
        self, tmp_path: Path, force: bool
    ) -> None:
        # publish.py:645: a publicação valida o caminho com note_path antes de qualquer
        # escrita; nem --force atravessa o link
        fora = tmp_path / "fora"
        fora.mkdir()
        alvo = fora / "alvo.md"
        alvo.write_text("não toque", encoding="utf-8")
        vault = tmp_path / "vault"
        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        fonte = SourceFile("livro.pdf", DocumentFormat.PDF, "a" * 64, 10)
        nota = MarkdownNoteExporter().export(
            rich_document(), fonte, MarkdownOptions(datetime(2026, 12, 13, tzinfo=UTC), "0.2.0")
        )
        _criar_symlink(vault / "prometeu" / "documentos" / nota.filename, alvo)

        with pytest.raises(InputError) as caught:
            publish_document(layout, nota, None, force=force)

        assert caught.value.code == "VAULT_PATH_OUTSIDE"
        assert alvo.read_text(encoding="utf-8") == "não toque"
        assert [p.name for p in fora.iterdir()] == ["alvo.md"]

    @pytest.mark.skipif(sys.platform != "win32", reason="junção é do Windows")
    def test_juncao_em_documentos_e_recusada(self, tmp_path: Path) -> None:
        fora = tmp_path / "fora"
        fora.mkdir()
        vault = tmp_path / "vault"
        (vault / "prometeu").mkdir(parents=True)
        juncao = vault / "prometeu" / "documentos"
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(juncao), str(fora)], capture_output=True
        )
        if result.returncode != 0:
            pytest.skip("não foi possível criar a junção")
        try:
            layout = VaultLayout(vault)
            with pytest.raises(InputError) as caught:
                layout.note_path("documentos", "a.md")
            assert caught.value.code == "VAULT_PATH_OUTSIDE"
        finally:
            with suppress(OSError):
                subprocess.run(["cmd", "/c", "rmdir", str(juncao)])

    @pytest.mark.skipif(sys.platform != "win32", reason="junção é do Windows")
    def test_juncao_no_ensure_e_recusada(self, tmp_path: Path) -> None:
        fora = tmp_path / "fora"
        fora.mkdir()
        vault = tmp_path / "vault"
        (vault / "prometeu").mkdir(parents=True)
        juncao = vault / "prometeu" / "documentos"
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(juncao), str(fora)], capture_output=True
        )
        if result.returncode != 0:
            pytest.skip("não foi possível criar a junção")
        try:
            layout = VaultLayout(vault)
            with pytest.raises(InputError) as caught:
                layout.ensure()
            assert caught.value.code == "VAULT_PATH_OUTSIDE"
        finally:
            with suppress(OSError):
                subprocess.run(["cmd", "/c", "rmdir", str(juncao)])


class TestIndexadorNaoSegueLinks:
    """Indexador (gate G): varredura não segue links simbólicos nem junções."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 indexador varre sem seguir links")
    def test_indexador_pula_nota_atraves_de_symlink(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        fora = tmp_path / "fora"
        fora.mkdir()
        (fora / "secreta.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: Secreta\n---\n# Secreta\n"
        )
        vault = tmp_path / "vault"
        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        _criar_symlink(vault / "prometeu" / "documentos" / "link.md", fora / "secreta.md")
        # indexar_vault não deve seguir o link e não deve indexar a nota fora
        avisos = indexar_vault(vault)
        codigos = [a.codigo for a in avisos]
        assert "INDEX_NOTE_SKIPPED" in codigos

    @pytest.mark.xfail(strict=True, reason="gate G: G10 indexador varre sem seguir links")
    @pytest.mark.skipif(sys.platform != "win32", reason="junção é do Windows")
    def test_indexador_pula_nota_atraves_de_juncao(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        fora = tmp_path / "fora"
        fora.mkdir()
        (fora / "secreta.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-22222222\ntitulo: Secreta\n---\n# Secreta\n"
        )
        vault = tmp_path / "vault"
        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        juncao = vault / "prometeu" / "documentos" / "juncao_dir"
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(juncao), str(fora)], capture_output=True
        )
        if result.returncode != 0:
            pytest.skip("não foi possível criar a junção")
        try:
            avisos = indexar_vault(vault)
            codigos = [a.codigo for a in avisos]
            assert "INDEX_NOTE_SKIPPED" in codigos
        finally:
            with suppress(OSError):
                subprocess.run(["cmd", "/c", "rmdir", str(juncao)])

    @pytest.mark.xfail(strict=True, reason="gate G: G10 indexador varre sem seguir links")
    def test_indexador_avisa_sobre_link_no_vault(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"
        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-33333333\ntitulo: A\n---\n# A\n"
        )
        # cria symlink dentro do vault apontando para fora
        fora = tmp_path / "fora"
        fora.mkdir()
        _criar_symlink(vault / "prometeu" / "documentos" / "link_ruim.md", fora / "inexistente.md")
        avisos = indexar_vault(vault)
        codigos = [a.codigo for a in avisos]
        assert "INDEX_NOTE_SKIPPED" in codigos
