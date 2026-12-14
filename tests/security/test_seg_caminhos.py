"""Testes de segurança T1: injeção de caminho (path traversal, absolutos, unidade, reservados).

Cobre vetores em:
- ingestão (nome do arquivo de entrada)
- upload web (X-Prometeu-Nome)
- anexo (/api/anexo/<doc>/<nome>)
- wikilink / id de entidade resolvido a caminho

Códigos esperados: VAULT_PATH_OUTSIDE, MCP_INGEST_NAME_INVALID, WEB_REQUEST_INVALID.
"""

import re
from pathlib import Path

import pytest
from seg_apoio import escrever_nota_usuario, vault_sintetico

from prometeu.document.contracts import InputError
from prometeu.vault.layout import VaultLayout, check_name


class TestCaminhosVaultLayout:
    """check_name e VaultLayout já valem hoje (gate F)."""

    @pytest.mark.parametrize(
        "name",
        [
            "../fora.md",
            "a/b.md",
            "/abs.md",
            "C:\\x.md",
            "C:x.md",
            "",
            "a\x00.md",
            "..md",
            "con.md",
            "NUL.md",
            "lpt1.md",
            "a.md ",
            "nota:fluxo.md",
            "a" * 300 + ".md",
            "COM¹.md",
            "com².md",
            "LPT³.md",
            "CONOUT$.md",
            "conin$.md",
            "CLOCK$.md",
            "CON .md",
            "nul.x.md",
        ],
    )
    def test_check_name_recusa_nomes_inseguros(self, name: str) -> None:
        with pytest.raises(InputError) as caught:
            check_name(name)
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    @pytest.mark.parametrize("name", ["x.txt", ".md", "nota", "nota.md.txt"])
    def test_check_name_com_sufixo_md_recusa_extensao_errada_e_so_extensao(
        self, tmp_path: Path, name: str
    ) -> None:
        # os chamadores reais de nota passam o sufixo (layout.py:156 note_path, :160
        # attachment_dir); sem sufixo check_name só valida o nome simples (entrada_path)
        with pytest.raises(InputError) as caught:
            check_name(name, ".md")
        assert caught.value.code == "VAULT_PATH_OUTSIDE"
        layout = VaultLayout(tmp_path)
        layout.ensure()
        with pytest.raises(InputError) as caught_note:
            layout.note_path("documentos", name)
        assert caught_note.value.code == "VAULT_PATH_OUTSIDE"

    @pytest.mark.parametrize(
        "name",
        [
            "nota\u200b.md",  # zero-width space (Cf)
            "nota\u200e.md",  # LRM (Cf)
            "nota\u200f.md",  # RLM (Cf)
            "nota\ufeff.md",  # BOM / ZWNBSP (Cf)
            "nota\u00ad.md",  # soft hyphen (Cf)
            "nota\u202e.md",  # RLO, inversão visual (Cf)
            "nota\x85.md",  # NEL (Cc fora de C0)
        ],
    )
    @pytest.mark.xfail(
        strict=True,
        reason=(
            "achado: VaultLayout.note_path aceita Cf/Cc fora de C0 em nome de nota "
            "(layout.py:33 _FORBIDDEN_CHARS só cobre \\x00-\\x1f e \\x7f); nenhum chamador "
            "atual gera esse nome (slugify é ASCII, exporter.py:118), o risco é dos "
            "chamadores futuros (entidades G11, ingerir H7, upload I7)"
        ),
    )
    def test_note_path_recusa_caracteres_cf_e_cc_no_nome(self, tmp_path: Path, name: str) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()
        with pytest.raises(InputError) as caught:
            layout.note_path("documentos", name)
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "achado: VaultLayout.entrada_path aceita Unicode de largura total em nome "
            "(layout.py:163-164, check_name sem normalização NFKC); nenhum chamador atual "
            "o produz, o risco é do ingerir MCP (H7) e do upload web (I7)"
        ),
    )
    def test_entrada_path_recusa_unicode_largura_total(self, tmp_path: Path) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()
        with pytest.raises(InputError) as caught:
            layout.entrada_path("\uff2e\uff2f\uff34\uff21\uff0e\uff4d\uff44")  # largura total
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    @pytest.mark.parametrize(
        "name",
        [
            "nota.md",
            "minha-nota.md",
            "nota_123.md",
            "a.md",
            "açúcar.md",
            "a" * 195 + ".md",
        ],
    )
    def test_check_name_aceita_nomes_validos(self, name: str) -> None:
        check_name(name, ".md")

    def test_vaultlayout_note_path_recusa_traversal(self, tmp_path: Path) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()
        with pytest.raises(InputError) as caught:
            layout.note_path("documentos", "../fora.md")
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    def test_vaultlayout_entrada_path_recusa_traversal(self, tmp_path: Path) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()
        with pytest.raises(InputError) as caught:
            layout.entrada_path("../x.pdf")
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    def test_vaultlayout_attachment_dir_recusa_traversal(self, tmp_path: Path) -> None:
        layout = VaultLayout(tmp_path)
        layout.ensure()
        with pytest.raises(InputError) as caught:
            layout.attachment_dir("..")
        assert caught.value.code == "VAULT_PATH_OUTSIDE"


class TestCaminhosIngestao:
    """IngestPipeline: o nome do arquivo de entrada nunca vira caminho no vault."""

    def test_nome_da_nota_gerada_sai_saneado_e_dentro_do_vault(self, tmp_path: Path) -> None:
        # o arquivo de entrada é um caminho escolhido pelo usuário; o vetor é o nome da nota
        # gerada, derivado do TÍTULO do documento (slugify + sha, exporter.py:584), que é
        # conteúdo hostil
        from tests.support.pdf import TextLine, write_pdf

        from prometeu.application.ingest import IngestPipeline
        from prometeu.document.ingest import IngestRequest, IngestStatus

        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = write_pdf(
            tmp_path / "entrada.pdf",
            [[TextLine("Capítulo 1", 72, 770, 20, bold=True), TextLine("Texto.", 72, 730)]],
            {"Title": "../../fora/CON:NUL <x>\\..\\z"},
        )
        result = IngestPipeline().run(IngestRequest((entrada,), vault))

        assert result.files[0].status is IngestStatus.INGESTED
        nota = result.files[0].note
        assert nota is not None
        assert re.fullmatch(r"prometeu/documentos/[a-z0-9-]+-[0-9a-f]{8}\.md", nota.as_posix())
        publicada = (vault / nota).resolve(strict=True)
        assert publicada.is_relative_to(vault.resolve())
        # nada foi criado fora do vault (só o PDF de entrada e o próprio vault)
        assert sorted(p.name for p in tmp_path.iterdir()) == ["entrada.pdf", "vault"]


class TestCaminhosMCP:
    """MCP: ferramenta ingerir só aceita nome simples em _entrada/ (gate H)."""

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir MCP valida nome simples")
    def test_mcp_ingerir_recusa_nome_com_barra(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import validar_nome_ingestao

        with pytest.raises(InputError) as caught:
            validar_nome_ingestao("sub/pasta.md")
        assert caught.value.code == "MCP_INGEST_NAME_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir MCP valida nome simples")
    def test_mcp_ingerir_recusa_nome_com_pontos(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import validar_nome_ingestao

        with pytest.raises(InputError) as caught:
            validar_nome_ingestao("..md")
        assert caught.value.code == "MCP_INGEST_NAME_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir MCP valida nome simples")
    def test_mcp_ingerir_recusa_unidade_windows(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import validar_nome_ingestao

        with pytest.raises(InputError) as caught:
            validar_nome_ingestao("C:x.md")
        assert caught.value.code == "MCP_INGEST_NAME_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate H: H7 ingerir MCP valida nome simples")
    def test_mcp_ingerir_recusa_nome_reservado(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.ingestao import validar_nome_ingestao

        with pytest.raises(InputError) as caught:
            validar_nome_ingestao("CON.pdf")
        assert caught.value.code == "MCP_INGEST_NAME_INVALID"


class TestCaminhosWeb:
    """Web: upload e anexo validam nome (gate I)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I7 upload valida X-Prometeu-Nome")
    def test_web_upload_recusa_nome_com_traversal(self, tmp_path: Path) -> None:
        from prometeu.web.api import validar_nome_upload

        with pytest.raises(InputError) as caught:
            validar_nome_upload("../malicioso.pdf")
        assert caught.value.code == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I6 anexo valida nome")
    def test_web_anexo_recusa_nome_com_traversal(self, tmp_path: Path) -> None:
        from prometeu.web.api import validar_nome_anexo

        with pytest.raises(InputError) as caught:
            validar_nome_anexo("..", "malicioso.png")
        assert caught.value.code == "WEB_REQUEST_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I6 anexo valida nome")
    def test_web_anexo_recusa_nome_reservado(self, tmp_path: Path) -> None:
        from prometeu.web.api import validar_nome_anexo

        with pytest.raises(InputError) as caught:
            validar_nome_anexo("doc", "CON.png")
        assert caught.value.code == "WEB_REQUEST_INVALID"


class TestCaminhosWikilink:
    """Wikilink é dado: só resolve contra ``arquivos`` do índice, nunca contra o disco (G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 wikilink só resolve contra arquivos")
    @pytest.mark.parametrize(
        "alvo",
        ["../../fora", "/etc/passwd", "C:\\Windows\\win.ini", "..\\..\\x", "a/../../b"],
        ids=["relativo", "absoluto", "unidade", "barra_invertida", "meio_do_caminho"],
    )
    def test_wikilink_para_caminho_externo_nao_liga_e_avisa(
        self, tmp_path: Path, alvo: str
    ) -> None:
        import sqlite3

        from prometeu.graph.indexer import indexar_vault

        vault = vault_sintetico(tmp_path)
        escrever_nota_usuario(vault, "Origem.md", f"Texto com [[{alvo}]] e fim.\n")

        avisos = indexar_vault(vault)

        db = vault / ".prometeu" / "indice.sqlite"
        conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            ligacoes = conexao.execute("SELECT COUNT(*) FROM arestas WHERE tipo = 'linka'")
            assert ligacoes.fetchone()[0] == 1  # só o [[Minha nota]] legítimo do vault sintético
        finally:
            conexao.close()
        assert [a.code for a in avisos].count("LINK_TARGET_MISSING") >= 1
        assert not any(
            alvo.replace("\\", "/") in str(a.message) for a in avisos
        )  # a mensagem não ecoa o alvo

    @pytest.mark.xfail(strict=True, reason="gate G: G10 LINK_TARGET_AMBIGUOUS")
    def test_wikilink_ambiguo_nao_liga_e_avisa_LINK_TARGET_AMBIGUOUS(self, tmp_path: Path) -> None:
        import sqlite3

        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"
        vault.mkdir()
        VaultLayout(vault).ensure()
        escrever_nota_usuario(vault, "A/Mesmo nome.md", "Primeira.\n")
        escrever_nota_usuario(vault, "B/Mesmo nome.md", "Segunda.\n")
        escrever_nota_usuario(vault, "Origem.md", "Veja [[Mesmo nome]].\n")

        avisos = indexar_vault(vault)

        db = vault / ".prometeu" / "indice.sqlite"
        conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            ligacoes = conexao.execute("SELECT COUNT(*) FROM arestas WHERE tipo = 'linka'")
            assert ligacoes.fetchone()[0] == 0  # ambíguo não liga (como no Obsidian)
        finally:
            conexao.close()
        assert [a.code for a in avisos].count("LINK_TARGET_AMBIGUOUS") == 1
