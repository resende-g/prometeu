"""Regra de links (G3): ``linka`` com alvo **cru**; a resolução é do indexador (G10).

Só Markdown sintético escrito aqui; nenhuma fixture do corpus anotado.
"""

import dataclasses

import prometeu
from prometeu.document.contracts import Severity
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras import Extracao, RegraLinks

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"
DOC = "doc-3f2a1c9e"
CANARIO = "CANARIO_SECRETO_G3"


def ler(texto: str, caminho: str = "nota.md", limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(caminho, texto.encode("utf-8"), limites or LimitesIndice())


def destinos(extracao: Extracao) -> list[str]:
    return [a.destino for a in extracao.arestas]


# --- teste que falha primeiro (plano G3) -------------------------------------------------


def test_linka_alvo_cru() -> None:
    nota = ler("Veja [[Minha Nota|apelido]], [[pasta/Outra#Seção]] e [x](../Fora%20.md#sec).\n")

    extracao = RegraLinks().extrair(nota)

    assert isinstance(extracao, Extracao)
    assert all(a.tipo is TipoAresta.LINKA for a in extracao.arestas)
    # alvo como escrito (sem apelido), com a âncora do destino; nada é resolvido nem normalizado
    assert destinos(extracao) == ["Minha Nota", "pasta/Outra#Seção", "../Fora%20.md#sec"]
    # a regra não cria nó: o alvo pode nem existir, e a resolução é do indexador
    assert extracao.nos == ()
    assert extracao.diagnosticos == ()


# --- origem, evidência e posição -----------------------------------------------------------


def test_origem_e_o_trecho_e_a_evidencia_cobre_o_texto_visivel_do_link() -> None:
    nota = ler(CAB + "# A\n\nO tratamento exige [[Lei 13.709|LGPD]] sempre. ^p-0001\n")

    (aresta,) = RegraLinks().extrair(nota).arestas

    assert aresta.origem == f"{DOC}#^p-0001"
    assert aresta.destino == "Lei 13.709"
    evidencia = aresta.evidencia
    texto = "O tratamento exige LGPD sempre."
    assert texto[evidencia.inicio : evidencia.fim] == "LGPD"
    assert dataclasses.astuple(evidencia) == (
        "nota.md",
        f"{DOC}#^p-0001",
        evidencia.inicio,
        evidencia.fim,
        "links",
        RegraLinks.versao,
        prometeu.__version__,
    )


def test_trecho_sintetico_nao_leva_circunflexo_no_id() -> None:
    nota = ler("# A\n\nveja [[B]]\n")

    (aresta,) = RegraLinks().extrair(nota).arestas

    assert aresta.origem == f"{nota.id}#b-0002"
    assert aresta.evidencia.trecho == f"{nota.id}#b-0002"


def test_cada_forma_de_link_explicito_vira_linka() -> None:
    corpo = "[[a]] ![[b.png]] [c](c.md) ![d](d.png) [e](https://exemplo.invalid/p#frag)"

    extracao = RegraLinks().extrair(ler(corpo))

    # URL com esquema fica inteira (a âncora pertence à URL); `linka` vale também para URL (P10)
    assert destinos(extracao) == [
        "a",
        "b.png",
        "c.md",
        "d.png",
        "https://exemplo.invalid/p#frag",
    ]


def test_link_so_com_ancora_aponta_para_a_propria_nota() -> None:
    extracao = RegraLinks().extrair(ler("Ver [[#Bases legais]] e [aqui](#fim)\n"))

    assert destinos(extracao) == ["#Bases legais", "#fim"]


def test_alvo_nao_e_resolvido_nem_normalizado() -> None:
    extracao = RegraLinks().extrair(ler("[[ Nota Que Não Existe.MD ]] [[nota/../outra]]\n"))

    assert destinos(extracao) == ["Nota Que Não Existe.MD", "nota/../outra"]


def test_saida_ordenada_por_trecho_e_posicao() -> None:
    nota = ler("[[c]] e [[a]]\n\n- [[b]]\n\n## Seção\n\n[[d]]\n")

    arestas = RegraLinks().extrair(nota).arestas

    assert destinos(Extracao((), arestas, ())) == ["c", "a", "b", "d"]
    chaves = [(a.evidencia.trecho, a.evidencia.inicio) for a in arestas]
    ordem_dos_trechos = {f"{nota.id}#{t.ancora}": i for i, t in enumerate(nota.trechos)}
    assert chaves == sorted(chaves, key=lambda c: (ordem_dos_trechos[c[0]], c[1]))


def test_mesmo_alvo_em_dois_pontos_gera_duas_ocorrencias() -> None:
    extracao = RegraLinks().extrair(ler("[[x]] depois [[x]]\n"))

    assert destinos(extracao) == ["x", "x"]
    posicoes = {(a.evidencia.inicio, a.evidencia.fim) for a in extracao.arestas}
    assert len(posicoes) == 2


def test_nota_sem_links_nao_gera_nada() -> None:
    assert RegraLinks().extrair(ler("só texto, sem ligação\n")) == Extracao((), (), ())


def test_tabela_e_item_tambem_geram_linka() -> None:
    nota = ler("| a | b |\n| - | - |\n| [[x]] | y |\n\n- [[z]]\n")

    assert destinos(RegraLinks().extrair(nota)) == ["x", "z"]


# --- pureza, determinismo, limite -----------------------------------------------------------


def test_saida_deterministica_e_independente_de_outras_notas() -> None:
    nota = ler("[[a]] [[b]]\n")
    outra = ler("[[z]]\n", caminho="z.md")
    regra = RegraLinks()

    primeira = regra.extrair(nota)
    regra.extrair(outra)

    assert regra.extrair(nota) == primeira == RegraLinks().extrair(nota)


def test_max_ocorrencias_mantem_os_primeiros_e_avisa_sem_texto() -> None:
    nota = ler(" ".join(f"[[{CANARIO}{i}]]" for i in range(10)) + "\n")

    extracao = RegraLinks(LimitesIndice(max_ocorrencias=4)).extrair(nota)

    assert destinos(extracao) == [f"{CANARIO}{i}" for i in range(4)]
    (aviso,) = extracao.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 6)
    assert CANARIO not in aviso.message


def test_links_adversariais_terminam_com_evidencia_valida() -> None:
    texto = "[[" * 5000 + "]]" * 5000 + " " + "[a](" * 3000 + "[[ok]]"
    nota = ler(texto)

    extracao = RegraLinks().extrair(nota)

    assert "ok" in destinos(extracao)
    comprimento = len(nota.trechos[0].texto)
    assert all(0 <= a.evidencia.inicio < a.evidencia.fim <= comprimento for a in extracao.arestas)
