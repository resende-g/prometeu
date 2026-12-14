"""Testes de segurança T19: ReDoS ou nota gigante no parser e nas regras.

Expressões sem quantificador aninhado; teto de bytes, trechos e links por nota;
orçamento de tempo por nota.
"""

from pathlib import Path

import pytest

from prometeu.document.contracts import ExtractionError


class TestRedosParser:
    """Parser de Markdown (gate G): sem ReDoS."""

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser sem ReDoS")
    def test_parser_nao_trava_com_muitos_colchetes_aninhados(self, tmp_path: Path) -> None:
        from prometeu.graph.parser import LeitorNota, LimitesIndice

        # nota com muitos [ para testar ReDoS em regex de wikilink
        nota = "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: Teste\n---\n"
        nota += "[" * 10000 + "]" * 10000

        leitor: LeitorNota
        # import tardio
        from prometeu.graph.parser import LeitorNota as LN

        leitor = LN()
        limites = LimitesIndice(max_nota_bytes=1_000_000, max_trechos=1000, max_links=1000)

        import time

        inicio = time.monotonic()
        try:
            leitor.ler("teste.md", nota.encode(), limites)
        except ExtractionError as e:
            assert e.code in ("XML_LIMIT", "MARKDOWN_LIMIT", "INDEX_LIMIT")
        duracao = time.monotonic() - inicio
        assert duracao < 2.0  # não deve travar

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser teto bytes por nota")
    def test_parser_recusa_nota_acima_do_teto_bytes(self, tmp_path: Path) -> None:
        from prometeu.graph.parser import LimitesIndice

        nota_grande = "# A\n" + "x" * (2 * 1024 * 1024)  # 2 MiB

        from prometeu.graph.parser import LeitorNota as LN

        leitor = LN()
        limites = LimitesIndice(max_nota_bytes=1_000_000)

        with pytest.raises(ExtractionError) as caught:
            leitor.ler("grande.md", nota_grande.encode(), limites)
        assert caught.value.code in ("MARKDOWN_LIMIT", "INDEX_LIMIT")

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser teto trechos por nota")
    def test_parser_limita_numero_trechos(self, tmp_path: Path) -> None:
        from prometeu.graph.parser import LimitesIndice

        # muitos parágrafos = muitos trechos
        trechos = "\n\n".join([f"Parágrafo {i}." for i in range(2000)])
        nota = f"---\nprometeu: 1\ntipo: documento\nid: doc-22222222\ntitulo: Teste\n---\n{trechos}"

        from prometeu.graph.parser import LeitorNota as LN

        leitor = LN()
        limites = LimitesIndice(max_trechos=100)

        with pytest.raises(ExtractionError) as caught:
            leitor.ler("muitos_trechos.md", nota.encode(), limites)
        assert caught.value.code == "INDEX_LIMIT"

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser teto links por nota")
    def test_parser_limita_numero_links(self, tmp_path: Path) -> None:
        from prometeu.graph.parser import LimitesIndice

        links = " ".join([f"[[link{i}]]" for i in range(2000)])
        nota = f"---\nprometeu: 1\ntipo: documento\nid: doc-33333333\ntitulo: Teste\n---\n{links}"

        from prometeu.graph.parser import LeitorNota as LN

        leitor = LN()
        limites = LimitesIndice(max_links=100)

        with pytest.raises(ExtractionError) as caught:
            leitor.ler("muitos_links.md", nota.encode(), limites)
        assert caught.value.code == "INDEX_LIMIT"


class TestRedosRegras:
    """Regras de extração (gate G): sem ReDoS."""

    @pytest.mark.xfail(strict=True, reason="gate G: G3-G8 regras sem ReDoS")
    def test_regra_normas_nao_trava_com_texto_repetitivo(self) -> None:
        from prometeu.graph.regras.normas import RegraNormas

        # texto que poderia causar backtracking excessivo
        texto = "art. " * 10000 + "7º da Lei 13.709/2018"
        nota = criar_nota_teste(texto=texto)

        regra = RegraNormas()
        import time

        inicio = time.monotonic()
        list(regra.extrair(nota))
        duracao = time.monotonic() - inicio
        assert duracao < 1.0

    @pytest.mark.xfail(strict=True, reason="gate G: G3-G8 regras orçamento tempo por nota")
    def test_todas_regras_completam_em_tempo_limite(self) -> None:
        from prometeu.graph.regras import (
            RegraEstrutura,
            RegraJulgados,
            RegraLinks,
            RegraNormas,
            RegraObras,
            RegraOrgaos,
            RegraPessoas,
            RegraTags,
            RegraUrls,
        )

        # nota com conteúdo que estressa todas as regras
        texto = (
            "# Título\n\n"
            + "art. 1º da Lei 13.709/2018. " * 100
            + "REsp 1234567. " * 100
            + "STF, STJ, TRF1. " * 100
            + "ISBN 978-85-1234567-8. " * 100
            + "João da Silva. " * 100
            + "[[link]] " * 100
        )
        nota = criar_nota_teste(texto=texto)

        regras = [
            RegraEstrutura(),
            RegraLinks(),
            RegraTags(),
            RegraUrls(),
            RegraNormas(),
            RegraJulgados(),
            RegraOrgaos(),
            RegraObras(),
            RegraPessoas(),
        ]

        for regra in regras:
            import time

            inicio = time.monotonic()
            list(regra.extrair(nota))
            duracao = time.monotonic() - inicio
            assert duracao < 0.5, f"Regra {regra.nome} excedeu tempo: {duracao}s"


class TestRedosFTS5:
    """FTS5 consulta (gate G): compilador sem ReDoS."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 compilador FTS5 sem ReDoS")
    def test_compilador_fts5_nao_trava_com_consulta_maliciosa(self) -> None:
        import time

        from prometeu.graph.consultas import _compilar_fts5

        consulta = " ".join(f"termo{i}*" for i in range(100))
        inicio = time.monotonic()
        try:
            _compilar_fts5(consulta)
        except ValueError:
            pass  # recusar (mais de 16 termos / 200 caracteres) também é aceitável
        duracao = time.monotonic() - inicio
        assert duracao < 0.1


def criar_nota_teste(texto: str):
    """Helper para criar NotaLida de teste."""
    from prometeu.graph.parser import NotaLida, Origem, Secao, Trecho

    return NotaLida(
        caminho="teste.md",
        sha256="a" * 64,
        id="doc-test",
        origem=Origem.PROMETEU,
        titulo="Teste",
        frontmatter={},
        tags=(),
        secoes=(Secao(id="s-1", nivel=1, titulo="Teste", pai=None),),
        trechos=(Trecho(ancora="^p-1", bloco="paragrafo", texto=texto, secao="s-1", linha=1),),
        links=(),
        diagnosticos=(),
    )


class TestRedosFrontmatter:
    """Parser de frontmatter (gate F): sem ReDoS."""

    def test_frontmatter_parser_nao_trava_com_linhas_longas(self) -> None:
        from prometeu.markdown.frontmatter import parse_tolerant

        # linha muito longa com fence correto; parse_tolerant devolve um Header
        # (data = chaves geradas; o resto vai para user, byte a byte)
        yaml = "---\ntitulo: " + "x" * 100000 + "\nid: doc-12345678\n---\n"

        import time

        inicio = time.monotonic()
        resultado = parse_tolerant(yaml)
        duracao = time.monotonic() - inicio
        assert duracao < 0.5
        assert resultado.data["titulo"] == "x" * 100000
        assert resultado.data["id"] == "doc-12345678"
