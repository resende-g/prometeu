"""Testes de segurança T16: indexador sobrescreve nota do usuário.

Proteção por hash do gate F; escrita só nas 5 pastas de entidade; nome validado.
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from seg_apoio import vault_sintetico
from tests.support.semantic import rich_document

from prometeu.document.contracts import VaultConflictError
from prometeu.document.ingest import DocumentFormat, MarkdownOptions, NotaMarkdown, SourceFile
from prometeu.markdown.exporter import MarkdownNoteExporter
from prometeu.vault.layout import VaultLayout
from prometeu.vault.publish import PublishStatus, publish_document

T0 = datetime(2026, 12, 13, 14, 0, 0, tzinfo=UTC)


def _nota(versao: str = "0.2.0") -> NotaMarkdown:
    fonte = SourceFile("livro.pdf", DocumentFormat.PDF, "a" * 64, 10)
    return MarkdownNoteExporter().export(rich_document(), fonte, MarkdownOptions(T0, versao))


class TestNotasEntidadeProtecaoHash:
    """Proteção por hash (gate F) já vale hoje; as notas de entidade (gate G) a reutilizam."""

    def test_publicar_nota_editada_a_mao_recusa_VAULT_NOTE_EDITED(self, tmp_path: Path) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()
        publish_document(layout, _nota("0.2.0"), None)
        caminho = layout.note_path("documentos", _nota().filename)
        editado = caminho.read_text(encoding="utf-8").replace("Texto", "Texto EDITADO", 1)
        caminho.write_text(editado, encoding="utf-8", newline="\n")

        with pytest.raises(VaultConflictError) as caught:
            publish_document(layout, _nota("0.3.0"), None, force=False)

        assert caught.value.code == "VAULT_NOTE_EDITED"
        assert caminho.read_text(encoding="utf-8") == editado  # nada foi sobrescrito

    def test_publicar_com_force_true_sobrescreve_com_backup(self, tmp_path: Path) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()
        publish_document(layout, _nota("0.2.0"), None)
        caminho = layout.note_path("documentos", _nota().filename)
        editado = caminho.read_text(encoding="utf-8").replace("Texto", "Texto EDITADO", 1)
        caminho.write_bytes(editado.encode("utf-8"))

        resultado = publish_document(layout, _nota("0.2.0"), None, force=True)

        assert resultado.status is PublishStatus.UPDATED
        assert resultado.backup is not None
        # o backup guarda, byte a byte, o que o usuário editou
        assert (tmp_path / resultado.backup).read_bytes() == editado.encode("utf-8")
        assert "Texto EDITADO" not in caminho.read_text(encoding="utf-8")


class TestNotasEntidadeEscritaSoEmPastasPermitidas:
    """Indexador (gate G) só escreve nas 5 pastas de entidade."""

    @pytest.mark.xfail(strict=True, reason="gate G: G11 notas de entidade só em pastas permitidas")
    def test_indexador_nao_escreve_fora_das_5_pastas(self, tmp_path: Path) -> None:
        from prometeu.graph.entidades import publicar_notas_entidade

        layout = VaultLayout(tmp_path)
        layout.ensure()

        # tenta publicar nota em pasta não permitida
        with pytest.raises(Exception) as caught:
            publicar_notas_entidade(layout, pasta="documentos", notas={})
        assert "pasta" in str(caught.value).lower() or "permitida" in str(caught.value).lower()

    @pytest.mark.xfail(
        strict=True,
        reason="gate G: G11 pastas permitidas: normas, julgados, orgaos, obras, pessoas",
    )
    def test_indexador_so_escreve_nas_5_pastas_entidade(self, tmp_path: Path) -> None:
        from prometeu.graph.entidades import PASTAS_ENTIDADE

        assert PASTAS_ENTIDADE == ("normas", "julgados", "orgaos", "obras", "pessoas")


class TestNotasEntidadeNomeValidado:
    """Nome da nota de entidade validado por check_name (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G11 nome validado por check_name")
    def test_nome_entidade_com_traversal_recusado(self, tmp_path: Path) -> None:
        from prometeu.graph.entidades import validar_nome_entidade

        with pytest.raises(Exception) as caught:
            validar_nome_entidade("../fora.md")
        assert "VAULT_PATH_OUTSIDE" in str(caught.value) or "inválido" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G11 nome validado por check_name")
    def test_nome_entidade_reservado_windows_recusado(self, tmp_path: Path) -> None:
        from prometeu.graph.entidades import validar_nome_entidade

        with pytest.raises(Exception) as caught:
            validar_nome_entidade("CON.md")
        assert "VAULT_PATH_OUTSIDE" in str(caught.value) or "inválido" in str(caught.value).lower()


class TestNotasEntidadeIdDuplicado:
    """Id duplicado entre notas (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G11 INDEX_ID_DUPLICATE para id duplicado")
    def test_dois_arquivos_mesmo_id_primeiro_fica_segundo_avisa(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()

        # duas notas com mesmo id gerado
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: A\n---\n# A\n"
        )
        (vault / "prometeu" / "documentos" / "b.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: B\n---\n# B\n"
        )

        avisos = indexar_vault(vault)
        codigos = [a.code for a in avisos]
        assert "INDEX_ID_DUPLICATE" in codigos


class TestNotasEntidadeEditadaNaoReescrita:
    """Nota de entidade editada à mão não reescrita (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G11 INDEX_ENTITY_NOTE_EDITED")
    def test_nota_entidade_editada_nao_reescrita_avisa(self, tmp_path: Path) -> None:
        from prometeu.graph.entidades import publicar_notas_entidade
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()

        # publica nota de entidade
        publicar_notas_entidade(
            layout,
            notas={
                "norma-lei-13709-2018-art-7": {
                    "titulo": "Lei 13.709/2018, art. 7º",
                    "citacoes": [],
                }
            },
        )

        # usuário edita a nota
        nota_path = vault / "prometeu" / "normas" / "lei-13709-2018-art-7.md"
        texto = nota_path.read_text(encoding="utf-8")
        texto = texto.replace("## Notas\n", "## Notas\n\nEditado pelo usuário.\n")
        nota_path.write_text(texto, encoding="utf-8")

        # reindexa
        avisos = indexar_vault(vault)
        codigos = [a.code for a in avisos]
        assert "INDEX_ENTITY_NOTE_EDITED" in codigos


class TestNotasEntidadeOrfa:
    """Nota de entidade sem citações (P8): nunca apagada, regenerada vazia e com aviso."""

    @pytest.mark.xfail(strict=True, reason="gate G: G11 INDEX_ENTITY_ORPHAN nunca apaga a nota")
    def test_entidade_sem_citacoes_nao_e_apagada_e_avisa(self, tmp_path: Path) -> None:
        import sqlite3

        from prometeu.graph.indexer import indexar_vault

        vault = vault_sintetico(tmp_path)  # o documento cita o art. 7º da Lei 13.709/2018
        indexar_vault(vault)
        nota_entidade = vault / "prometeu" / "normas" / "lei-13709-2018-art-7.md"
        assert nota_entidade.is_file()
        assert "doc-11111111" in nota_entidade.read_text(encoding="utf-8")  # "Citado em"

        (vault / "prometeu" / "documentos" / "doc-11111111.md").unlink()
        avisos = indexar_vault(vault)

        assert [a.code for a in avisos].count("INDEX_ENTITY_ORPHAN") == 1
        assert nota_entidade.is_file()  # nunca apagada
        assert "doc-11111111" not in nota_entidade.read_text(encoding="utf-8")  # sem citações
        db = vault / ".prometeu" / "indice.sqlite"
        conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            nos = conexao.execute(
                "SELECT COUNT(*) FROM nos WHERE id = 'norma-lei-13709-2018-art-7'"
            )
            assert nos.fetchone()[0] == 0  # o nó some do índice
        finally:
            conexao.close()
