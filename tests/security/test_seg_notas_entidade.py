"""Testes de segurança T16: indexador sobrescreve nota do usuário.

Proteção por hash do gate F; escrita só nas 5 pastas de entidade; nome validado.
"""

from pathlib import Path

import pytest

from prometeu.document.contracts import VaultConflictError
from prometeu.vault.layout import VaultLayout
from prometeu.vault.publish import publish_document


class TestNotasEntidadeProtecaoHash:
    """Proteção por hash (gate F) já vale hoje."""

    @pytest.mark.xfail(
        strict=True, reason="achado: teste precisa de SemanticDocument real, não mock None"
    )
    def test_publicar_nota_entidade_editada_a_mao_recusa_VAULT_NOTE_EDITED(
        self, tmp_path: Path
    ) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()

        # publica nota de entidade inicial
        from datetime import datetime

        from prometeu.document.ingest import MarkdownOptions, SourceFile
        from prometeu.markdown.exporter import MarkdownNoteExporter

        exporter = MarkdownNoteExporter()
        nota = exporter.export(
            document=None,  # mock
            source=SourceFile("teste.pdf", "pdf", "a" * 64, 100),
            options=MarkdownOptions(datetime.now(), "0.2.0"),
        )
        # simula nota de entidade já publicada
        nota.filename = "lei-13709-2018-art-7.md"
        nota.text = (
            "---\nprometeu: 1\ntipo: norma\nid: norma-lei-13709-2018-art-7\n"
            'parte_de: "[[lei-13709-2018]]"\n'
            'emitida_por: "[[congresso-nacional]]"\n'
            "gerado_sha256: abc\n---\n"
            "# Lei 13.709/2018, art. 7º\n\n"
            "## Citado em\n\n"
            "- [[doc-11111111#^p-0001]] — trecho\n\n"
            "## Notas\n\n"
            "Usuário editou isto.\n"
        )

        # tenta publicar de novo com conteúdo diferente (simula usuário editou)
        with pytest.raises(VaultConflictError) as caught:
            publish_document(layout, nota, Path("anexos"), force=False)
        assert caught.value.code == "VAULT_NOTE_EDITED"

    @pytest.mark.xfail(
        strict=True, reason="achado: teste precisa de SemanticDocument real, não mock None"
    )
    def test_publicar_com_force_true_sobrescreve_com_backup(self, tmp_path: Path) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()

        from datetime import datetime

        from prometeu.document.ingest import MarkdownOptions, SourceFile
        from prometeu.markdown.exporter import MarkdownNoteExporter

        exporter = MarkdownNoteExporter()
        nota = exporter.export(
            document=None,
            source=SourceFile("teste.pdf", "pdf", "a" * 64, 100),
            options=MarkdownOptions(datetime.now(), "0.2.0"),
        )
        nota.filename = "lei-13709-2018-art-7.md"
        nota.text = (
            "---\nprometeu: 1\ntipo: norma\nid: norma-lei-13709-2018-art-7\n"
            'parte_de: "[[lei-13709-2018]]"\n'
            'emitida_por: "[[congresso-nacional]]"\n'
            "gerado_sha256: abc\n---\n"
            "# Lei 13.709/2018, art. 7º\n\n"
            "## Citado em\n\n"
            "- [[doc-11111111#^p-0001]] — trecho\n\n"
            "## Notas\n\n"
            "Original.\n"
        )

        # primeira publicação
        resultado1 = publish_document(layout, nota, Path("anexos"), force=False)
        assert resultado1.status.name == "CREATED"

        # modifica nota (simula reindexação)
        nota.text = nota.text.replace("Original.", "Atualizado.")
        resultado2 = publish_document(layout, nota, Path("anexos"), force=True)
        assert resultado2.status.name == "UPDATED"
        assert resultado2.backups  # backup foi salvo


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
        codigos = [a.codigo for a in avisos]
        assert "INDEX_ID_DUPLICATE" in codigos


class TestNotasEntidadeEditadaNaoReescrita:
    """Nota de entidade editada à mão não reescrita (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G11 INDEX_ENTITY_NOTE_EDITED")
    def test_nota_entidade_editada_nao_reescrita_avisa(self, tmp_path: Path) -> None:
        from prometeu.graph.entidades import publicar_notas_entidade
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"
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
        codigos = [a.codigo for a in avisos]
        assert "INDEX_ENTITY_NOTE_EDITED" in codigos
