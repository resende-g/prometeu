"""Regra de estrutura (G3): ``contem`` documento → seção → trecho, nós e evidência.

Só Markdown sintético escrito aqui; nenhuma fixture do corpus anotado.
"""

import builtins
import dataclasses

import pytest

import prometeu
from prometeu.document.contracts import Severity
from prometeu.graph.modelo import (
    LimitesIndice,
    NotaLida,
    Origem,
    Secao,
    TipoAresta,
    TipoNo,
    Trecho,
)
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras import (
    Extracao,
    RegraEstrutura,
    RegraGrafo,
    RegraLinks,
    RegraTags,
    RegraUrls,
)

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"
DOC = "doc-3f2a1c9e"
CANARIO = "CANARIO_SECRETO_G3"


def ler(texto: str, caminho: str = "nota.md", limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(caminho, texto.encode("utf-8"), limites or LimitesIndice())


def pares(extracao: Extracao) -> list[tuple[str, str]]:
    return [(a.origem, a.destino) for a in extracao.arestas]


# --- teste que falha primeiro (plano G3) -------------------------------------------------


def test_estrutura_gera_contem() -> None:
    nota = ler(CAB + "# A\n\ntexto de A\n\n## B\n\ntexto de B\n")

    extracao = RegraEstrutura().extrair(nota)

    assert isinstance(extracao, Extracao)
    assert all(a.tipo is TipoAresta.CONTEM for a in extracao.arestas)
    # documento → seção → trecho, em ordem hierárquica (pré-ordem do texto)
    assert pares(extracao) == [
        (DOC, f"{DOC}#s-0001"),
        (f"{DOC}#s-0001", f"{DOC}#b-0001"),
        (f"{DOC}#s-0001", f"{DOC}#b-0002"),
        (f"{DOC}#s-0001", f"{DOC}#s-0002"),
        (f"{DOC}#s-0002", f"{DOC}#b-0003"),
        (f"{DOC}#s-0002", f"{DOC}#b-0004"),
    ]


# --- nós -----------------------------------------------------------------------------------


def test_nos_documento_secoes_e_trechos_com_ids_estaveis() -> None:
    corpo = "# A\n\nintro ^p-0001\n\n## B\n\n- item ^i-0001\n"
    nota = ler(CAB + corpo, caminho="prometeu/documentos/lgpd.md")

    nos = RegraEstrutura().extrair(nota).nos

    assert [(n.id, n.tipo) for n in nos] == [
        (DOC, TipoNo.DOCUMENTO),
        (f"{DOC}#s-0001", TipoNo.SECAO),
        (f"{DOC}#s-0002", TipoNo.SECAO),
        (f"{DOC}#b-0001", TipoNo.TRECHO),
        (f"{DOC}#^p-0001", TipoNo.TRECHO),
        (f"{DOC}#b-0002", TipoNo.TRECHO),
        (f"{DOC}#^i-0001", TipoNo.TRECHO),
    ]
    assert all(n.arquivo == "prometeu/documentos/lgpd.md" for n in nos)
    documento, secao_a, secao_b, titulo_a, paragrafo, *_ = nos
    assert documento.titulo == "LGPD comentada" and documento.ancora is None
    assert (secao_a.titulo, secao_a.ancora, dict(secao_a.atributos)) == (
        "A",
        "s-0001",
        {"nivel": 1},
    )
    assert (secao_b.titulo, dict(secao_b.atributos)) == ("B", {"nivel": 2})
    assert (titulo_a.titulo, titulo_a.ancora) == ("A", "b-0001")
    assert dict(titulo_a.atributos) == {"bloco": "titulo", "linha": 7}
    assert (paragrafo.titulo, paragrafo.ancora) == ("intro", "p-0001")


def test_titulo_do_trecho_e_a_primeira_linha_cortada_no_teto() -> None:
    nota = ler(
        CAB + "primeira linha bem longa\nsegunda linha\n", limites=LimitesIndice(max_titulo=10)
    )

    trecho = RegraEstrutura(LimitesIndice(max_titulo=10)).extrair(nota).nos[1]

    assert trecho.titulo == "primeira …"
    assert len(trecho.titulo) == 10


def test_nota_de_usuario_usa_id_de_nota_e_trecho_antes_de_qualquer_secao() -> None:
    nota = ler("solto no começo\n\n# Depois\n", caminho="pasta/minha nota.md")

    extracao = RegraEstrutura().extrair(nota)

    assert nota.id.startswith("nota-")
    assert pares(extracao) == [
        (nota.id, f"{nota.id}#b-0001"),  # trecho sem seção: o documento contém direto
        (nota.id, f"{nota.id}#s-0001"),
        (f"{nota.id}#s-0001", f"{nota.id}#b-0002"),
    ]
    assert extracao.nos[0].tipo is TipoNo.DOCUMENTO and extracao.nos[0].titulo == "minha nota"


def test_secoes_aninhadas_ligam_ao_pai_e_nao_ao_documento() -> None:
    nota = ler("# A\n\n## B\n\n### C\n\n## D\n")

    contidos = {a.destino: a.origem for a in RegraEstrutura().extrair(nota).arestas}

    assert contidos[f"{nota.id}#s-0001"] == nota.id
    assert contidos[f"{nota.id}#s-0002"] == f"{nota.id}#s-0001"
    assert contidos[f"{nota.id}#s-0003"] == f"{nota.id}#s-0002"
    assert contidos[f"{nota.id}#s-0004"] == f"{nota.id}#s-0001"


def test_nota_sem_trechos_gera_so_o_documento() -> None:
    nota = ler("---\ntags: [a]\n---\n")

    extracao = RegraEstrutura().extrair(nota)

    assert [n.tipo for n in extracao.nos] == [TipoNo.DOCUMENTO]
    assert extracao.arestas == () and extracao.diagnosticos == ()


def test_secao_sem_trecho_proprio_nao_vira_no_e_os_filhos_sobem_ao_ancestral() -> None:
    nota = NotaLida(
        caminho="n.md",
        sha256="a" * 64,
        id="nota-0123456789abcdef",
        origem=Origem.USUARIO,
        titulo="n",
        frontmatter={},
        tags=(),
        secoes=(
            Secao("s-0001", 1, "Raiz", None),
            Secao("s-0002", 2, "Oca", "s-0001"),  # nenhum trecho aponta para ela
            Secao("s-0003", 3, "Neta", "s-0002"),
        ),
        trechos=(
            Trecho("b-0001", "titulo", "Raiz", "s-0001", 1),
            Trecho("b-0002", "titulo", "Neta", "s-0003", 5),
        ),
        links=(),
        diagnosticos=(),
    )

    extracao = RegraEstrutura().extrair(nota)

    ids = {n.id for n in extracao.nos}
    assert "nota-0123456789abcdef#s-0002" not in ids
    assert ("nota-0123456789abcdef#s-0001", "nota-0123456789abcdef#s-0003") in pares(extracao)


# --- evidência ----------------------------------------------------------------------------


def test_evidencia_completa_aponta_para_o_trecho_filho() -> None:
    nota = ler(CAB + "# A\n\nolá mundo ^p-0001\n")

    arestas = RegraEstrutura().extrair(nota).arestas

    por_destino = {a.destino: a for a in arestas}
    paragrafo = por_destino[f"{DOC}#^p-0001"].evidencia
    assert dataclasses.astuple(paragrafo) == (
        "nota.md",
        f"{DOC}#^p-0001",
        0,
        len("olá mundo"),
        "estrutura",
        RegraEstrutura.versao,
        prometeu.__version__,
    )
    # a seção é sustentada pelo trecho do próprio título
    secao = por_destino[f"{DOC}#s-0001"].evidencia
    assert (secao.trecho, secao.inicio, secao.fim) == (f"{DOC}#b-0001", 0, 1)


def test_toda_evidencia_cabe_no_texto_do_trecho() -> None:
    nota = ler(CAB + "# Título\n\n- a\n- bb\n\n| x | y |\n| - | - |\n| 1 | 2 |\n")
    textos = {
        f"{nota.id}#{'^' if not t.ancora.startswith('b-') else ''}{t.ancora}": t.texto
        for t in nota.trechos
    }

    for aresta in RegraEstrutura().extrair(nota).arestas:
        evidencia = aresta.evidencia
        assert 0 <= evidencia.inicio < evidencia.fim <= len(textos[evidencia.trecho])


# --- protocolo, pureza, determinismo -------------------------------------------------------


@pytest.mark.parametrize("regra", [RegraEstrutura, RegraLinks, RegraTags, RegraUrls])
def test_regras_cumprem_o_protocolo_com_nome_e_versao(regra: type[RegraGrafo]) -> None:
    instancia = regra()

    assert isinstance(instancia, RegraGrafo)
    assert instancia.nome == regra.nome and isinstance(instancia.nome, str) and instancia.nome
    assert isinstance(instancia.versao, int) and instancia.versao >= 1


def test_nomes_das_regras_sao_distintos() -> None:
    nomes = {r.nome for r in (RegraEstrutura, RegraLinks, RegraTags, RegraUrls)}

    assert nomes == {"estrutura", "links", "tags", "urls"}


def test_regras_sao_puras_nao_abrem_arquivo_e_nao_mutam_a_nota(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nota = ler(CAB + "# A\n\nveja [[Outra]] e http://exemplo.invalid/x\n", limites=LimitesIndice())
    antes = repr(nota)

    def proibido(*_: object, **__: object) -> None:
        raise AssertionError("regra abriu arquivo")

    monkeypatch.setattr(builtins, "open", proibido)
    for regra in (RegraEstrutura(), RegraLinks(), RegraTags(), RegraUrls()):
        regra.extrair(nota)

    assert repr(nota) == antes


def test_saida_deterministica_e_sem_estado_entre_notas() -> None:
    nota = ler(CAB + "# A\n\nx\n\n## B\n\ny\n")
    outra = ler("# Z\n\nw\n", caminho="z.md")
    regra = RegraEstrutura()

    primeira = regra.extrair(nota)
    regra.extrair(outra)  # processar outra nota não muda a saída da primeira
    segunda = regra.extrair(nota)
    nova = RegraEstrutura().extrair(nota)

    assert primeira == segunda == nova
    assert isinstance(primeira.nos, tuple) and isinstance(primeira.arestas, tuple)


# --- limite (T19) --------------------------------------------------------------------------


def test_max_ocorrencias_corta_as_arestas_em_ordem_e_avisa_sem_texto() -> None:
    nota = ler(CAB + f"# A\n\n{CANARIO}\n\nb\n\nc\n\nd\n")
    regra = RegraEstrutura(LimitesIndice(max_ocorrencias=3))

    extracao = regra.extrair(nota)

    completo = RegraEstrutura().extrair(nota)
    assert extracao.arestas == completo.arestas[:3]
    assert len(completo.arestas) == 6
    (aviso,) = extracao.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 3)
    assert CANARIO not in aviso.message
    assert len(extracao.nos) == len(completo.nos)  # os nós continuam todos (busca funciona)


def test_sem_aviso_quando_cabe_no_limite() -> None:
    nota = ler(CAB + "# A\n\nx\n")

    extracao = RegraEstrutura(LimitesIndice(max_ocorrencias=3)).extrair(nota)

    assert len(extracao.arestas) == 3 and extracao.diagnosticos == ()
