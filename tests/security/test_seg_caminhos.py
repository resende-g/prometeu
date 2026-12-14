"""Testes de segurança T1: injeção de caminho (path traversal, absolutos, unidade, reservados).

Cobre vetores em:
- ingestão (nome do arquivo de entrada)
- upload web (X-Prometeu-Nome)
- anexo (/api/anexo/<doc>/<nome>)
- wikilink / id de entidade resolvido a caminho

Códigos esperados: VAULT_PATH_OUTSIDE, MCP_INGEST_NAME_INVALID, WEB_REQUEST_INVALID.
"""

from pathlib import Path

import pytest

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

    @pytest.mark.parametrize(
        "name",
        [
            # achados: check_name atual aceita estes mas não deveria para segurança
            pytest.param(
                "x.txt",
                marks=pytest.mark.xfail(
                    strict=True, reason="achado: check_name aceita extensão não-.md sem suffix"
                ),
            ),
            pytest.param(
                ".md",
                marks=pytest.mark.xfail(
                    strict=True, reason="achado: check_name aceita nome que é só extensão"
                ),
            ),
        ],
    )
    def test_check_name_achados_nomes_perigosos_aceitos(self, name: str) -> None:
        with pytest.raises(InputError) as caught:
            check_name(name)
        assert caught.value.code == "VAULT_PATH_OUTSIDE"

    @pytest.mark.parametrize(
        "name",
        [
            "ＮＯＴＡ．ｍｄ",  # fullwidth
            "nota\u200b.md",  # zero-width space
            "nota\u200e.md",  # LRM
            "nota\u200f.md",  # RLM
            "nota\ufeff.md",  # BOM
            "nota\u00ad.md",  # soft hyphen
        ],
    )
    def test_check_name_recusa_unicode_largura_total_e_controle(self, name: str) -> None:
        # achado: check_name atual não rejeita Unicode largura total / controle
        pytest.xfail("achado: check_name não rejeita Unicode largura total (fullwidth) nem Cc/Cf")
        with pytest.raises(InputError) as caught:
            check_name(name)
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
    """IngestPipeline: nome do arquivo de entrada nunca vira caminho."""

    @pytest.mark.xfail(
        strict=True,
        reason="achado: pipeline rejeita por PDF_MALFORMED antes de validar nome do arquivo",
    )
    def test_ingest_recusa_nome_com_traversal_no_arquivo_unico(self, tmp_path: Path) -> None:
        from prometeu.application.ingest import ConversionLimits, IngestPipeline, IngestRequest

        vault = tmp_path / "vault"
        vault.mkdir()
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        arquivo = entrada / "..md"
        arquivo.write_bytes(b"%PDF-1.4\n%%EOF\n")

        request = IngestRequest(
            inputs=(arquivo,),
            vault=vault,
            limits=ConversionLimits(),
            force=False,
        )
        pipeline = IngestPipeline()
        result = pipeline.run(request)

        assert len(result.files) == 1
        assert result.files[0].status.name == "FAILED"
        assert result.files[0].code == "VAULT_PATH_OUTSIDE"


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
