"""Regra de julgados (G5): ``cita`` (trecho → julgado) e ``julgado_por`` (julgado → órgão).

Só Markdown sintético escrito aqui. Os ids de julgado e de órgão seguem ``arquitetura.md`` 4.2
(``julgado-<tribunal>-<classe>-<número>``, ``orgao-<sigla>``).
"""

import pytest

import prometeu
from prometeu.document.contracts import Severity
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta, TipoNo
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras._base import Extracao, RegraGrafo
from prometeu.graph.regras.julgados import RegraJulgados

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"
DOC = "doc-3f2a1c9e"


def ler(texto: str, limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(
        "nota.md", (CAB + texto).encode("utf-8"), limites or LimitesIndice()
    )


def citados(texto: str) -> list[str]:
    extracao = RegraJulgados().extrair(ler(texto))
    return [a.destino for a in extracao.arestas if a.tipo is TipoAresta.CITA]


# --- testes que falham primeiro (plano G5) --------------------------------------------------


def test_tribunal_por_classe_inequivoco() -> None:
    assert citados("O REsp 1.234.567/SP firmou tese.\n") == ["julgado-stj-resp-1234567"]
    assert citados("A ADI 1234/DF foi julgada.\n") == ["julgado-stf-adi-1234"]
    assert citados("A ADPF 678/DF e a ADC 9.\n") == ["julgado-stf-adpf-678", "julgado-stf-adc-9"]
    assert citados("O AREsp 555.555/SP negou provimento.\n") == ["julgado-stj-aresp-555555"]
    assert citados("O RE 987.654/RS reconheceu repercussão.\n") == ["julgado-stf-re-987654"]


def test_sumula_sem_tribunal_nao_liga() -> None:
    assert citados("A Súmula 456 trata de tema diverso.\n") == []
    assert citados("A Súmula 123 do STJ firmou tese.\n") == ["julgado-stj-sumula-123"]
    assert citados("A Súmula 700 do STF e a Súmula 701 sem tribunal.\n") == [
        "julgado-stf-sumula-700"
    ]


# --- classe ambígua e número ----------------------------------------------------------------


@pytest.mark.parametrize("classe", ["AI", "HC", "MS", "RHC", "Rcl"])
def test_classe_ambigua_sem_tribunal_nao_liga(classe: str) -> None:
    assert citados(f"O {classe} 777.777/SC foi decidido.\n") == []


def test_classe_ambigua_com_tribunal_explicito_liga() -> None:
    assert citados("O STJ no AI 777.777/SC não conheceu.\n") == ["julgado-stj-ai-777777"]
    assert citados("O STF no AI 555.555/RS negou seguimento.\n") == ["julgado-stf-ai-555555"]
    assert citados("O STJ no HC 111.111/MG concedeu.\n") == ["julgado-stj-hc-111111"]


def test_tribunal_explicito_prevalece_em_classe_nao_exclusiva() -> None:
    assert citados("O STJ no RE 999.999/SP analisou.\n") == ["julgado-stj-re-999999"]


def test_tribunal_explicito_contraditorio_nao_liga() -> None:
    assert citados("O STF no REsp 1.234.567/SP firmou.\n") == []
    assert citados("O STJ na ADI 1234/DF julgou.\n") == []


def test_classe_sem_numero_nao_liga() -> None:
    assert citados("O REsp firmou entendimento. A ADI foi procedente.\n") == []
    assert citados("REsp " * 5 + "\n") == []
    assert citados("O STJ no REsp firmou.\n") == []


def test_numero_colado_em_letra_ou_ano_nao_liga() -> None:
    assert citados("O REsp 123abc firmou.\n") == []
    assert citados("O REsp 123/2020 firmou.\n") == []
    assert citados("xREsp 123/SP firmou.\n") == []


def test_cadeia_de_recursos_segue_o_tribunal_do_principal() -> None:
    assert citados("O AgInt no REsp 111.111/SP manteve.\n") == ["julgado-stj-agint-resp-111111"]
    assert citados("O STF nos EDcl no RE 222.222/ES acolheu.\n") == ["julgado-stf-edcl-re-222222"]
    assert citados("O STJ nos EDcl no REsp 999.999/SP rejeitou.\n") == [
        "julgado-stj-edcl-resp-999999"
    ]


def test_embargos_sozinhos_nao_ligam() -> None:
    assert citados("Os EDcl 123/SP foram opostos.\n") == []


def test_sumula_vinculante_e_sempre_stf() -> None:
    assert citados("A Súmula Vinculante 44 do STF cria.\n") == ["julgado-stf-sumula-vinculante-44"]
    assert citados("A Súmula Vinculante 44 cria.\n") == ["julgado-stf-sumula-vinculante-44"]
    assert citados("A Súmula Vinculante 44 do STJ cria.\n") == []


# --- arestas, nós, evidência ----------------------------------------------------------------


def test_cita_e_julgado_por_com_evidencia_e_ids_de_orgao() -> None:
    texto = "O STJ no REsp 1.234.567/SP firmou tese.\n"
    nota = ler(texto)
    extracao = RegraJulgados().extrair(nota)

    assert isinstance(extracao, Extracao)
    cita, por = extracao.arestas
    trecho = f"{DOC}#b-0001"
    assert (cita.origem, cita.destino, cita.tipo) == (
        trecho,
        "julgado-stj-resp-1234567",
        TipoAresta.CITA,
    )
    assert (por.origem, por.destino, por.tipo) == (
        "julgado-stj-resp-1234567",
        "orgao-stj",  # o mesmo id que a regra de órgãos gera (arquitetura 4.2)
        TipoAresta.JULGADO_POR,
    )
    plano = next(t.texto for t in nota.trechos if "REsp" in t.texto)
    for aresta in (cita, por):
        ev = aresta.evidencia
        assert plano[ev.inicio : ev.fim] == "REsp 1.234.567/SP"
        assert (ev.arquivo, ev.trecho, ev.regra, ev.regra_versao) == (
            "nota.md",
            trecho,
            "julgados",
            1,
        )
        assert ev.prometeu_versao == prometeu.__version__
    assert {n.id: n.tipo for n in extracao.nos} == {
        "julgado-stj-resp-1234567": TipoNo.JULGADO,
        "orgao-stj": TipoNo.ORGAO,
    }
    assert all(n.arquivo is None for n in extracao.nos)


def test_posicao_da_cadeia_e_da_sumula() -> None:
    nota = ler("O STJ nos EDcl no REsp 999.999/SP e a Súmula 123 do STJ.\n")
    plano = next(t.texto for t in nota.trechos if "EDcl" in t.texto)
    spans = [
        plano[a.evidencia.inicio : a.evidencia.fim]
        for a in RegraJulgados().extrair(nota).arestas
        if a.tipo is TipoAresta.CITA
    ]
    assert spans == ["EDcl no REsp 999.999/SP", "Súmula 123 do STJ"]


def test_ocorrencias_repetidas_geram_uma_aresta_cada_e_um_no() -> None:
    extracao = RegraJulgados().extrair(
        ler("O REsp 1/SP e de novo o REsp 1/SP.\n\nOutra vez o REsp 1/SP.\n")
    )
    cita = [a for a in extracao.arestas if a.tipo is TipoAresta.CITA]
    assert len(cita) == 3
    assert len(extracao.nos) == 2  # um julgado e um órgão
    assert len({a.origem for a in cita}) == 2  # dois trechos distintos


def test_ordem_deterministica_pelo_texto() -> None:
    texto = "A ADI 2/DF antes do REsp 1/SP.\n\nDepois a Súmula 5 do STF.\n"
    assert citados(texto) == ["julgado-stf-adi-2", "julgado-stj-resp-1", "julgado-stf-sumula-5"]
    assert RegraJulgados().extrair(ler(texto)) == RegraJulgados().extrair(ler(texto))


def test_numero_com_zeros_a_esquerda_e_zero() -> None:
    assert citados("O REsp 0001234/SP.\n") == ["julgado-stj-resp-1234"]
    assert citados("O REsp 0/SP.\n") == []


def test_titulo_do_no_vem_da_chave_canonica() -> None:
    extracao = RegraJulgados().extrair(ler("O AgInt no REsp 1.234.567/SP.\n"))
    julgado = next(n for n in extracao.nos if n.tipo is TipoNo.JULGADO)
    assert julgado.titulo == "AgInt no REsp 1.234.567 (STJ)"
    assert julgado.atributos["tribunal"] == "STJ"


# --- contrato -------------------------------------------------------------------------------


def test_contrato_da_regra() -> None:
    regra = RegraJulgados()
    assert isinstance(regra, RegraGrafo)
    assert (regra.nome, regra.versao) == ("julgados", 1)


def test_teto_de_ocorrencias_avisa_e_mantem_as_primeiras() -> None:
    limites = LimitesIndice(max_ocorrencias=2)
    nota = ler("O REsp 1/SP, o REsp 2/SP, o REsp 3/SP e o REsp 4/SP.\n", limites)
    extracao = RegraJulgados(limites).extrair(nota)
    cita = [a.destino for a in extracao.arestas if a.tipo is TipoAresta.CITA]
    assert cita == ["julgado-stj-resp-1", "julgado-stj-resp-2"]
    assert "julgado-stj-resp-3" not in {n.id for n in extracao.nos}
    (aviso,) = extracao.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 2)


def test_diagnostico_nunca_cita_o_texto_da_nota() -> None:
    limites = LimitesIndice(max_ocorrencias=1)
    nota = ler("O REsp 1/SP e o CANARIO_SECRETO REsp 2/SP.\n", limites)
    for d in RegraJulgados(limites).extrair(nota).diagnosticos:
        assert "CANARIO" not in d.message


def test_nota_sem_julgado_devolve_vazio() -> None:
    extracao = RegraJulgados().extrair(ler("Nada citado aqui.\n"))
    assert extracao == Extracao((), (), ())
