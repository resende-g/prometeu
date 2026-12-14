"""Testes de segurança T19: ReDoS ou nota gigante no parser e nas regras.

Expressões sem quantificador aninhado; teto de bytes, trechos e links por nota;
orçamento de tempo por nota.

Payload hostil **nunca** roda no processo do teste: roda em subprocesso com ``timeout`` e o
teste falha (em vez de travar a suíte) se o prazo estourar. O tempo de cada payload também é
medido no filho, depois de retornar.

Nomes a confirmar na G2: ``prometeu.graph.parser.LeitorMarkdown`` (implementação concreta do
Protocol ``LeitorNota``; a arquitetura, seção 3.2, só nomeia o Protocol) e os tipos
``LimitesIndice``, ``NotaLida``, ``Origem``, ``Secao`` e ``Trecho`` em ``prometeu.graph.modelo``.
"""

import subprocess
import sys
import textwrap
import time

import pytest

from prometeu.document.contracts import ExtractionError, InputError

_PRAZO_FILHO_S = 20.0
_CABECALHO_NOTA = "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: Teste\n---\n"


def _rodar_filho(script: str, *, prazo_s: float = _PRAZO_FILHO_S) -> list[list[str]]:
    """Roda ``script`` com ``python -c``; cada linha do stdout é ``campo<TAB>campo...``.

    Estourar o prazo falha o teste dizendo qual payload estava em andamento.
    """
    try:
        resultado = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=prazo_s,
        )
    except subprocess.TimeoutExpired as erro:
        saida = erro.stdout or ""
        if isinstance(saida, bytes):  # depende da plataforma, mesmo com text=True
            saida = saida.decode("utf-8", "replace")
        iniciados = [linha for linha in saida.splitlines() if linha.startswith("INICIO")]
        pytest.fail(f"payload travou além de {prazo_s} s: {iniciados[-1:] or 'antes do 1º'}")
    assert resultado.returncode == 0, resultado.stderr[-400:]
    return [
        linha.split("\t")
        for linha in resultado.stdout.splitlines()
        if not linha.startswith("INICIO")
    ]


_SCRIPT_PARSER = textwrap.dedent(
    f"""\
    import time
    from prometeu.document.contracts import ExtractionError
    from prometeu.graph.modelo import LimitesIndice
    from prometeu.graph.parser import LeitorMarkdown

    CABECALHO = {_CABECALHO_NOTA!r}
    PAYLOADS = {{
        "colchetes_abertos_e_fechados": "[" * 10000 + "]" * 10000,
        "wikilinks_abertos": "[[" * 10000,
        "links_markdown_abertos": "[a](" * 10000,
        "imagens_abertas": "![" * 10000,
        "titulos_vazios": "#" * 100000,
        "crases": "`" * 100000,
        "marcadores": "* " * 50000,
        "linha_unica_gigante": "a" * 1_000_000,
    }}
    leitor = LeitorMarkdown()
    for nome, corpo in PAYLOADS.items():
        print("INICIO", nome, flush=True)
        dados = (CABECALHO + corpo).encode("utf-8")
        inicio = time.monotonic()
        try:
            leitor.ler("teste.md", dados, LimitesIndice())
            resultado = "ok"
        except ExtractionError as erro:
            resultado = erro.code
        print(nome, f"{{time.monotonic() - inicio:.3f}}", resultado, sep="\\t", flush=True)
    """
)


class TestRedosParser:
    """Parser de Markdown (gate G): sem ReDoS, medido em subprocesso com prazo."""

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser sem ReDoS (subprocesso com prazo)")
    def test_parser_termina_no_prazo_com_entradas_patologicas(self) -> None:
        linhas = _rodar_filho(_SCRIPT_PARSER)

        assert len(linhas) == 8  # todos os payloads terminaram
        for nome, segundos, resultado in linhas:
            assert float(segundos) < 1.0, f"{nome}: {segundos} s"
            assert resultado in {"ok", "INDEX_LIMIT"}, f"{nome}: {resultado}"

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser teto bytes por nota")
    def test_parser_recusa_nota_acima_do_teto_bytes(self) -> None:
        from prometeu.graph.modelo import LimitesIndice
        from prometeu.graph.parser import LeitorMarkdown

        nota_grande = "# A\n" + "x" * (2 * 1024 * 1024)  # 2 MiB

        with pytest.raises(ExtractionError) as caught:
            LeitorMarkdown().ler(
                "grande.md", nota_grande.encode(), LimitesIndice(max_nota_bytes=1_000_000)
            )
        assert caught.value.code == "INDEX_LIMIT"

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser teto trechos por nota")
    def test_parser_limita_numero_trechos(self) -> None:
        from prometeu.graph.modelo import LimitesIndice
        from prometeu.graph.parser import LeitorMarkdown

        trechos = "\n\n".join(f"Parágrafo {i}." for i in range(2000))
        nota = _CABECALHO_NOTA + trechos

        with pytest.raises(ExtractionError) as caught:
            LeitorMarkdown().ler("muitos_trechos.md", nota.encode(), LimitesIndice(max_trechos=100))
        assert caught.value.code == "INDEX_LIMIT"

    @pytest.mark.xfail(strict=True, reason="gate G: G2 parser teto links por nota")
    def test_parser_mantem_os_primeiros_links_e_avisa_index_limit(self) -> None:
        from prometeu.graph.modelo import LimitesIndice
        from prometeu.graph.parser import LeitorMarkdown

        links = " ".join(f"[[link{i}]]" for i in range(2000))
        nota = _CABECALHO_NOTA + links

        lida = LeitorMarkdown().ler("muitos_links.md", nota.encode(), LimitesIndice(max_links=100))

        # arquitetura 3.2: os primeiros N na ordem do texto, e aviso (não erro)
        assert [link.alvo for link in lida.links] == [f"link{i}" for i in range(100)]
        assert any(d.code == "INDEX_LIMIT" for d in lida.diagnosticos)


def _nota_de_teste(texto: str) -> object:
    from prometeu.graph.modelo import NotaLida, Origem, Secao, Trecho

    return NotaLida(
        caminho="teste.md",
        sha256="a" * 64,
        id="doc-11111111",
        origem=Origem.PROMETEU,
        titulo="Teste",
        frontmatter={},
        tags=(),
        secoes=(Secao(id="s-0001", nivel=1, titulo="Teste", pai=None),),
        trechos=(Trecho(ancora="p-0001", bloco="paragrafo", texto=texto, secao="s-0001", linha=1),),
        links=(),
        diagnosticos=(),
    )


_SCRIPT_REGRAS = textwrap.dedent(
    """\
    import time
    from prometeu.graph.modelo import NotaLida, Origem, Secao, Trecho
    from prometeu.graph.regras import (
        Extracao, RegraEstrutura, RegraJulgados, RegraLinks, RegraNormas, RegraObras,
        RegraOrgaos, RegraPessoas, RegraTags, RegraUrls,
    )

    CASOS = [
        (RegraEstrutura, "#" * 10000),
        (RegraLinks, "[[" * 10000 + "]]" * 10000),
        (RegraTags, "#" * 10000),
        (RegraUrls, "http://" * 10000),
        (RegraNormas, "art. " * 10000 + "7º da Lei 13.709/2018"),
        (RegraJulgados, "REsp " * 10000 + "1234567"),
        (RegraOrgaos, "STF, STJ, TRF1. " * 5000),
        (RegraObras, "ISBN " * 10000 + "978-85-1234567-8"),
        (RegraPessoas, "João da Silva, " * 5000),
    ]
    for regra_cls, texto in CASOS:
        nota = NotaLida(
            caminho="teste.md", sha256="a" * 64, id="doc-11111111", origem=Origem.PROMETEU,
            titulo="Teste", frontmatter={}, tags=(), links=(), diagnosticos=(),
            secoes=(Secao(id="s-0001", nivel=1, titulo="Teste", pai=None),),
            trechos=(Trecho(ancora="p-0001", bloco="paragrafo", texto=texto,
                            secao="s-0001", linha=1),),
        )
        regra = regra_cls()
        print("INICIO", regra.nome, flush=True)
        inicio = time.monotonic()
        extracao = regra.extrair(nota)
        segundos = time.monotonic() - inicio
        assert isinstance(extracao, Extracao), type(extracao)
        invalidas = sum(
            1 for a in extracao.arestas
            if not (0 <= a.evidencia.inicio < a.evidencia.fim <= len(texto))
        )
        print(regra.nome, f"{segundos:.3f}", str(invalidas), sep="\\t", flush=True)
    """
)


class TestRedosRegras:
    """Regras de extração (gate G): sem ReDoS, medido em subprocesso com prazo."""

    @pytest.mark.xfail(strict=True, reason="gate G: G3-G8 regras sem ReDoS (subprocesso com prazo)")
    def test_todas_as_regras_terminam_no_prazo_com_texto_repetitivo(self) -> None:
        linhas = _rodar_filho(_SCRIPT_REGRAS)

        assert len(linhas) == 9  # as nove regras terminaram
        for nome, segundos, invalidas in linhas:
            assert float(segundos) < 0.5, f"regra {nome}: {segundos} s"
            assert invalidas == "0", f"regra {nome}: {invalidas} evidências fora do texto"

    @pytest.mark.xfail(strict=True, reason="gate G: G4 regra de normas devolve Extracao")
    def test_regra_normas_devolve_extracao_com_arestas_e_evidencia_validas(self) -> None:
        from prometeu.graph.regras import Extracao
        from prometeu.graph.regras.normas import RegraNormas

        texto = "Nos termos do art. 7º da Lei 13.709/2018, o tratamento exige base legal."
        nota = _nota_de_teste(texto)

        extracao = RegraNormas().extrair(nota)

        assert isinstance(extracao, Extracao)  # não um iterável de arestas (P2)
        destinos = {a.destino for a in extracao.arestas}
        assert "norma-lei-13709-2018-art-7" in destinos
        assert "norma-lei-13709-2018-art-7" in {n.id for n in extracao.nos}
        for aresta in extracao.arestas:
            assert aresta.evidencia.trecho == "doc-11111111#^p-0001"
            assert 0 <= aresta.evidencia.inicio < aresta.evidencia.fim <= len(texto)
            assert aresta.evidencia.regra == RegraNormas.nome
            assert aresta.evidencia.regra_versao == RegraNormas.versao


class TestRedosFTS5:
    """FTS5 consulta (gate G): compilador sem ReDoS e com teto de termos."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 compilador FTS5 sem ReDoS")
    def test_compilador_fts5_recusa_consulta_maliciosa_depressa(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        consulta = " ".join(f"termo{i}*" for i in range(100))
        inicio = time.monotonic()
        with pytest.raises(InputError) as caught:
            _compilar_fts5(consulta)
        duracao = time.monotonic() - inicio

        assert caught.value.code == "QUERY_INVALID"  # mais de 16 termos
        assert duracao < 0.1


class TestRedosFrontmatter:
    """Parser de frontmatter (gate F): sem ReDoS."""

    def test_frontmatter_parser_nao_trava_com_linhas_longas(self) -> None:
        from prometeu.markdown.frontmatter import parse_tolerant

        # linha muito longa com fence correto; parse_tolerant devolve um Header
        # (data = chaves geradas; o resto vai para user, byte a byte)
        yaml = "---\ntitulo: " + "x" * 100000 + "\nid: doc-12345678\n---\n"

        inicio = time.monotonic()
        resultado = parse_tolerant(yaml)
        duracao = time.monotonic() - inicio
        assert duracao < 0.5
        assert resultado.data["titulo"] == "x" * 100000
        assert resultado.data["id"] == "doc-12345678"


def test_rodar_filho_falha_com_prazo_estourado() -> None:
    """O próprio helper converte travamento em falha (já vale hoje)."""
    script = "import time; print('INICIO payload_lento', flush=True); time.sleep(30)"
    with pytest.raises(pytest.fail.Exception, match="payload_lento"):
        _rodar_filho(script, prazo_s=0.6)
