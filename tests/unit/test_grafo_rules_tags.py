"""Regra de tags (G3): ``marcado_com`` só do frontmatter (decisão Q6); nó ``tag`` estável.

Só Markdown sintético escrito aqui; nenhuma fixture do corpus anotada.
"""

import dataclasses
import hashlib

import pytest

import prometeu
from prometeu.document.contracts import Severity
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta, TipoNo
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras import Extracao, RegraTags

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"
DOC = "doc-3f2a1c9e"
CANARIO = "CANARIO_SECRETO_G3"


def ler(texto: str, caminho: str = "nota.md", limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(caminho, texto.encode("utf-8"), limites or LimitesIndice())


def hex8(tag: str) -> str:
    return hashlib.sha256(tag.encode("utf-8")).hexdigest()[:8]


# --- teste que falha primeiro (plano G3) -------------------------------------------------


def test_marcado_com_so_frontmatter() -> None:
    nota = ler("---\ntags: [lgpd, privacidade]\n---\nTexto com #corpo e #outra-tag no meio.\n")

    extracao = RegraTags().extrair(nota)

    assert isinstance(extracao, Extracao)
    assert [(a.origem, a.destino, a.tipo) for a in extracao.arestas] == [
        (nota.id, "tag-lgpd", TipoAresta.MARCADO_COM),
        (nota.id, "tag-privacidade", TipoAresta.MARCADO_COM),
    ]
    assert {n.id for n in extracao.nos} == {"tag-lgpd", "tag-privacidade"}


def test_tag_no_corpo_e_ignorada_q6() -> None:
    nota = ler("# Título\n\nFalando de #lgpd e #direito/civil no texto. #solta\n")

    assert RegraTags().extrair(nota) == Extracao((), (), ())


def test_tag_do_corpo_nao_se_soma_a_do_frontmatter() -> None:
    nota = ler("---\ntags: [a]\n---\nTexto #b #c\n")

    extracao = RegraTags().extrair(nota)

    assert [a.destino for a in extracao.arestas] == ["tag-a"]


def test_so_usa_nota_tags_mesmo_que_o_texto_tenha_tags_literais() -> None:
    # a regra lê `NotaLida.tags`; um trecho com "tags: x" ou "#x" não conta
    nota = ler("tags: [fake]\n\n#fake\n")

    assert nota.tags == () and RegraTags().extrair(nota).arestas == ()


# --- nó tag e id estável --------------------------------------------------------------------


def test_no_tag_e_entidade_compartilhada() -> None:
    nota = ler("---\ntags: [lgpd]\n---\nx\n")

    (no,) = RegraTags().extrair(nota).nos

    assert (no.id, no.tipo, no.titulo) == ("tag-lgpd", TipoNo.TAG, "lgpd")
    assert no.arquivo is None and no.ancora is None
    assert dict(no.atributos) == {}


@pytest.mark.parametrize(
    ("tag", "esperado"),
    [
        ("lgpd", "tag-lgpd"),
        ("direito-civil", "tag-direito-civil"),
        ("a1-b2", "tag-a1-b2"),
        ("LGPD", f"tag-lgpd-{hex8('LGPD')}"),  # o slug não é a própria tag
        ("Direito Civil", f"tag-direito-civil-{hex8('Direito Civil')}"),
        ("Ação", f"tag-acao-{hex8('Ação')}"),
        ("dados/pessoais", f"tag-dados-pessoais-{hex8('dados/pessoais')}"),
        ("日本語", f"tag-{hex8('日本語')}"),  # slug vazio: só o hash
        ("--", f"tag-{hex8('--')}"),
    ],
)
def test_id_da_tag_pelo_slug_e_hash(tag: str, esperado: str) -> None:
    nota = ler(f'---\ntags: ["{tag}"]\n---\nx\n')

    extracao = RegraTags().extrair(nota)

    assert [n.id for n in extracao.nos] == [esperado]
    assert [a.destino for a in extracao.arestas] == [esperado]
    assert extracao.nos[0].titulo == tag


def test_id_da_tag_e_o_mesmo_em_notas_diferentes_e_nfc_e_nfd_se_igualam() -> None:
    nfc, nfd = "Ação", "Ac\u0327a\u0303o"  # o parser só aceita NFC; a regra não depende disso
    base = ler("---\ntags: [x]\n---\ntexto\n")
    um = RegraTags().extrair(dataclasses.replace(base, tags=(nfc,)))
    dois = RegraTags().extrair(dataclasses.replace(base, caminho="b/c.md", tags=(nfd,)))
    juntas = RegraTags().extrair(dataclasses.replace(base, tags=(nfc, nfd)))

    assert um.nos[0].id == dois.nos[0].id == juntas.nos[0].id
    assert dois.nos[0].titulo == nfc  # título sempre em NFC
    assert len(juntas.nos) == len(juntas.arestas) == 1  # a mesma tag não conta duas vezes


def test_slug_longo_e_cortado_e_o_id_continua_unico() -> None:
    longa = "a" * 200
    outra = "a" * 199 + "b"
    ids = []
    for tag in (longa, outra):
        (no,) = RegraTags().extrair(ler(f"---\ntags: [{tag}]\n---\nx\n")).nos
        ids.append(no.id)
        assert len(no.id) <= 80
        assert no.titulo == tag

    assert ids[0] != ids[1]


# --- evidência -----------------------------------------------------------------------------


def test_evidencia_aponta_para_o_pseudotrecho_de_tags_do_frontmatter() -> None:
    cabecalho = CAB[: -len("---\n")] + 'tags: [lgpd, "Direito Civil"]\n---\n'
    nota = ler(cabecalho + "# A\n\ncorpo\n")

    aresta_a, aresta_b = RegraTags().extrair(nota).arestas

    juntas = "lgpd\nDireito Civil"
    assert aresta_a.origem == aresta_b.origem == DOC
    assert (aresta_a.evidencia.trecho, aresta_b.evidencia.trecho) == (f"{DOC}#@tags",) * 2
    assert juntas[aresta_a.evidencia.inicio : aresta_a.evidencia.fim] == "lgpd"
    assert juntas[aresta_b.evidencia.inicio : aresta_b.evidencia.fim] == "Direito Civil"
    assert dataclasses.astuple(aresta_a.evidencia)[4:] == (
        "tags",
        RegraTags.versao,
        prometeu.__version__,
    )
    assert aresta_a.evidencia.arquivo == "nota.md"


# --- ordem, pureza, limite --------------------------------------------------------------------


def test_saida_na_ordem_do_frontmatter_e_deterministica() -> None:
    nota = ler("---\ntags: [zeta, alfa, meio]\n---\nx\n")
    regra = RegraTags()

    extracao = regra.extrair(nota)
    regra.extrair(ler("---\ntags: [outra]\n---\nx\n", caminho="o.md"))

    assert [a.destino for a in extracao.arestas] == ["tag-zeta", "tag-alfa", "tag-meio"]
    assert [n.id for n in extracao.nos] == ["tag-zeta", "tag-alfa", "tag-meio"]
    assert regra.extrair(nota) == extracao == RegraTags().extrair(nota)


def test_nota_sem_tags_nao_gera_nada() -> None:
    assert RegraTags().extrair(ler("---\ntitulo: x\n---\ncorpo\n")) == Extracao((), (), ())


def test_max_ocorrencias_corta_e_avisa_sem_texto() -> None:
    tags = ", ".join(f"{CANARIO.lower()}{i}" for i in range(6))
    nota = ler(f"---\ntags: [{tags}]\n---\nx\n")

    extracao = RegraTags(LimitesIndice(max_ocorrencias=2)).extrair(nota)

    assert len(extracao.arestas) == 2 and len(extracao.nos) == 2
    (aviso,) = extracao.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 4)
    assert CANARIO.lower() not in aviso.message.lower()
