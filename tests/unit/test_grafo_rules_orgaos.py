"""Regra de órgãos (G6): ``emitida_por`` para órgão da lista fechada; sigla ambígua não liga.

Só Markdown sintético escrito aqui; nenhuma fixture do corpus anotado.
"""

import dataclasses

import pytest

import prometeu
from prometeu.document.contracts import Severity
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta, TipoNo
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras._base import Extracao, RegraGrafo
from prometeu.graph.regras.orgaos import RegraOrgaos

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: Orgaos sinteticos\n---\n"
DOC = "doc-3f2a1c9e"


def ler(texto: str, limites: LimitesIndice | None = None) -> NotaLida:
    dados = (CAB + texto).encode("utf-8")
    return LeitorMarkdown().ler("nota.md", dados, limites or LimitesIndice())


def destinos(extracao: Extracao) -> list[str]:
    return [a.destino for a in extracao.arestas]


def trecho_de(nota: NotaLida, aresta_inicio: int, aresta_fim: int) -> str:
    return nota.trechos[0].texto[aresta_inicio:aresta_fim]


# --- teste que falha primeiro (plano G6) -----------------------------------------------------


def test_sigla_ambigua_ignorada() -> None:
    extracao = RegraOrgaos().extrair(ler("O TRF sem região é ambíguo; o TRF3 não.\n"))

    assert destinos(extracao) == ["orgao-trf3"]
    assert [n.id for n in extracao.nos] == ["orgao-trf3"]


# --- contrato e ids --------------------------------------------------------------------------


def test_e_regra_do_grafo_e_devolve_extracao() -> None:
    regra = RegraOrgaos()

    assert isinstance(regra, RegraGrafo)
    assert (regra.nome, regra.versao) == ("orgaos", 1)
    assert isinstance(regra.extrair(ler("Nada.\n")), Extracao)


def test_sigla_gera_no_compartilhado_e_aresta_com_evidencia_completa() -> None:
    nota = ler("A ANPD fiscaliza a LGPD.\n")

    extracao = RegraOrgaos().extrair(nota)

    (no,) = extracao.nos
    assert (no.id, no.tipo, no.arquivo, no.ancora) == ("orgao-anpd", TipoNo.ORGAO, None, None)
    (aresta,) = extracao.arestas
    assert aresta.tipo is TipoAresta.EMITIDA_POR
    assert aresta.origem == aresta.evidencia.trecho == f"{DOC}#b-0001"
    assert (aresta.evidencia.inicio, aresta.evidencia.fim) == (2, 6)
    assert trecho_de(nota, 2, 6) == "ANPD"
    assert aresta.evidencia.arquivo == "nota.md"
    assert (aresta.evidencia.regra, aresta.evidencia.regra_versao) == ("orgaos", 1)
    assert aresta.evidencia.prometeu_versao == prometeu.__version__


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("O STF decidiu.", "orgao-stf"),
        ("O STJ decidiu.", "orgao-stj"),
        ("O TST decidiu.", "orgao-tst"),
        ("O CNMP decidiu.", "orgao-cnmp"),
        ("O TRF1 decidiu.", "orgao-trf1"),
        ("O TRF-5 decidiu.", "orgao-trf5"),
        ("O Congresso Nacional edita leis.", "orgao-congresso-nacional"),
        ("A Presidência da República edita MPs.", "orgao-presidencia-republica"),
        ("O Ministério da Justiça expediu.", "orgao-ministerio-justica"),
        ("O Banco Central do Brasil (BACEN) regula.", "orgao-bacen"),
        ("O Banco Central (BCB) regula.", "orgao-bcb"),
    ],
)
def test_ids_pela_sigla_canonica(texto: str, esperado: str) -> None:
    assert destinos(RegraOrgaos().extrair(ler(texto + "\n"))) == [esperado]


def test_titulo_do_no_vem_da_tabela_nunca_do_texto() -> None:
    extracao = RegraOrgaos().extrair(ler("O STF e o Congresso Nacional.\n"))

    assert [n.titulo for n in extracao.nos] == ["STF", "Congresso Nacional"]


# --- nome por extenso e sigla entre parênteses ----------------------------------------------


def test_nome_com_sigla_entre_parenteses_liga_so_na_sigla() -> None:
    nota = ler("O Supremo Tribunal Federal (STF) é a corte suprema.\n")

    (aresta,) = RegraOrgaos().extrair(nota).arestas

    assert aresta.destino == "orgao-stf"
    assert trecho_de(nota, aresta.evidencia.inicio, aresta.evidencia.fim) == "STF"


def test_nome_por_extenso_sem_sigla_liga_no_nome() -> None:
    nota = ler("O Superior Tribunal de Justiça uniformiza.\n")

    (aresta,) = RegraOrgaos().extrair(nota).arestas

    assert aresta.destino == "orgao-stj"
    assert trecho_de(nota, aresta.evidencia.inicio, aresta.evidencia.fim) == (
        "Superior Tribunal de Justiça"
    )


# --- CNJ vs CNJ/STF, bordas -------------------------------------------------------------------


def test_cnj_e_stf_separados_por_barra_sao_dois_orgaos() -> None:
    nota = ler("A resolução CNJ/STF vale.\n")

    extracao = RegraOrgaos().extrair(nota)

    assert destinos(extracao) == ["orgao-cnj", "orgao-stf"]
    spans = [(a.evidencia.inicio, a.evidencia.fim) for a in extracao.arestas]
    assert [trecho_de(nota, i, f) for i, f in spans] == ["CNJ", "STF"]


def test_cnj_sozinho_e_um_so_orgao() -> None:
    assert destinos(RegraOrgaos().extrair(ler("Resolução do CNJ.\n"))) == ["orgao-cnj"]


@pytest.mark.parametrize(
    "texto",
    [
        "ASTF, STFX, XSTJ, STJ2, STF_1.",  # sigla dentro de palavra
        "stf e stj em minúsculas.",
        "O TRF6X e o TRF7 não existem.",
        "TRF-12 não é região.",
        "O Banco Central do Brasil sem sigla não liga.",
    ],
)
def test_sigla_dentro_de_palavra_ou_invalida_nao_conta(texto: str) -> None:
    extracao = RegraOrgaos().extrair(ler(texto + "\n"))

    assert destinos(extracao) == []


def test_bacen_e_bcb_sem_parenteses_ainda_sao_siglas_validas() -> None:
    assert destinos(RegraOrgaos().extrair(ler("Ofício do BACEN e do BCB.\n"))) == [
        "orgao-bacen",
        "orgao-bcb",
    ]


# --- agregação e determinismo ----------------------------------------------------------------


def test_repeticao_gera_um_no_e_uma_ocorrencia_por_aparicao() -> None:
    extracao = RegraOrgaos().extrair(ler("O STF. De novo o STF.\n\nE o STJ.\n"))

    assert [n.id for n in extracao.nos] == ["orgao-stf", "orgao-stj"]
    assert destinos(extracao) == ["orgao-stf", "orgao-stf", "orgao-stj"]


def test_saida_ordenada_pela_ordem_do_texto_e_deterministica() -> None:
    nota = ler("O TST antes do STF.\n\nDepois o CNJ.\n")

    primeira = RegraOrgaos().extrair(nota)

    assert destinos(primeira) == ["orgao-tst", "orgao-stf", "orgao-cnj"]
    assert RegraOrgaos().extrair(nota) == primeira


def test_nota_sem_orgao_nao_gera_nada() -> None:
    extracao = RegraOrgaos().extrair(ler("Texto comum sem órgão.\n"))

    assert (extracao.nos, extracao.arestas, extracao.diagnosticos) == ((), (), ())


# --- teto -------------------------------------------------------------------------------------


def test_teto_de_ocorrencias_mantem_as_primeiras_e_avisa() -> None:
    limites = dataclasses.replace(LimitesIndice(), max_ocorrencias=2)
    nota = ler("STF, STJ, TST, CNJ.\n", limites)

    extracao = RegraOrgaos(limites).extrair(nota)

    assert destinos(extracao) == ["orgao-stf", "orgao-stj"]
    assert [n.id for n in extracao.nos] == ["orgao-stf", "orgao-stj"]
    (aviso,) = extracao.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 2)
    assert "STF" not in aviso.message


def test_texto_repetitivo_termina_rapido() -> None:
    import time

    nota = ler("ST " * 20000 + "TRF" * 20000 + "\n")
    inicio = time.perf_counter()

    RegraOrgaos().extrair(nota)

    assert time.perf_counter() - inicio < 2.0


def test_nome_depois_da_sigla_na_mesma_frase_e_uma_mencao_so() -> None:
    nota = ler("O TRF1 é o Tribunal Regional Federal da 1ª Região.\n")

    (aresta,) = RegraOrgaos().extrair(nota).arestas

    assert (aresta.evidencia.inicio, aresta.evidencia.fim) == (2, 6)


def test_nome_e_sigla_em_frases_diferentes_sao_duas_mencoes() -> None:
    extracao = RegraOrgaos().extrair(ler("O Supremo Tribunal Federal decidiu. O STF volta.\n"))

    assert destinos(extracao) == ["orgao-stf", "orgao-stf"]
