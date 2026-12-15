"""Regra de normas (G4): ``cita`` (trecho → norma) e ``parte_de`` (artigo → norma).

Só Markdown sintético escrito aqui. O artigo só liga à norma citada colada a ele (mesma frase);
sigla só pela tabela fechada e nunca dentro de palavra.
"""

import time

import pytest

import prometeu
from prometeu.graph.dados.siglas import SIGLAS
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta, TipoNo
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras import Extracao
from prometeu.graph.regras._comum import id_do_trecho
from prometeu.graph.regras.normas import RegraNormas

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"
CANARIO = "CANARIO_SECRETO_G4"


def ler(texto: str, limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(
        "nota.md", (CAB + texto).encode("utf-8"), limites or LimitesIndice()
    )


def extrair(texto: str, limites: LimitesIndice | None = None) -> Extracao:
    return RegraNormas(limites).extrair(ler(texto, limites))


def citados(texto: str) -> list[str]:
    return [a.destino for a in extrair(texto).arestas if a.tipo is TipoAresta.CITA]


def test_artigo_so_mesma_frase() -> None:
    assert citados("O art. 7º da Lei 13.709/2018 define bases.") == ["norma-lei-13709-2018-art-7"]
    # artigo numa frase e lei em outra: não liga o artigo; a lei sozinha só liga a lei
    outra = citados("O art. 8º complementa as regras. A Lei 13.709/2018 é geral.")
    assert outra == ["norma-lei-13709-2018"]
    assert not any("art-8" in d for d in outra)
    assert citados("O art. 8º complementa as regras. Da referida Lei decorrem as sanções.") == []


@pytest.mark.parametrize(
    "texto",
    [
        "Desta Lei decorrem as penas.",
        "Conforme esta Lei, vale.",
        "Este Código inovou.",
        "Da referida Lei.",
    ],
)
def test_esta_lei_sozinha_nao_liga(texto: str) -> None:
    assert extrair(texto).arestas == ()
    assert extrair(texto).nos == ()


def test_sigla_tabela_fechada() -> None:
    assert citados("Veja o art. 186 do CC.") == ["norma-lei-10406-2002-art-186"]
    assert citados("Veja o art. 5º da CF/88.") == ["norma-constituicao-1988-art-5"]
    assert citados("Veja o art. 7º da LGPD.") == ["norma-lei-13709-2018-art-7"]
    assert citados("Veja o art. 7º da LXYZ.") == []  # fora da tabela
    assert citados("Veja o art. 7º da OAB.") == []
    assert set(SIGLAS) >= {"LGPD", "CF/88", "CDC", "CLT", "CPC", "CC", "Marco Civil"}
    assert all(chave == s.sigla for chave, s in SIGLAS.items())


@pytest.mark.parametrize("palavra", ["xLGPDy", "xCDCx", "xCF/88y", "LGPDx", "xCLT", "CCs", "1CC1"])
def test_sigla_nunca_dentro_de_palavra(palavra: str) -> None:
    assert citados(f"O art. 7º da {palavra} não liga.") == []
    assert citados(f"O termo {palavra} não deve gerar aresta.") == []


def test_sigla_sozinha_sem_artigo_nao_liga() -> None:
    assert citados("O CC define responsabilidade civil.") == []
    assert citados("A CLT regula o trabalho.") == []


def test_varias_normas_na_mesma_frase() -> None:
    texto = "O art. 186 do CC e o art. 6º do CDC tratam de consumo."
    assert citados(texto) == ["norma-lei-10406-2002-art-186", "norma-lei-8078-1990-art-6"]
    texto = "O Decreto 10.000/2019, art. 1º, regulamenta a Lei 13.709/2018."
    assert citados(texto) == ["norma-decreto-10000-2019-art-1", "norma-lei-13709-2018"]


def test_enumeracao_de_artigos_com_a_lei_no_fim() -> None:
    texto = "O art. 7º e o art. 8º da Lei 13.709/2018 tratam de bases."
    extracao = extrair(texto)
    cita = [a for a in extracao.arestas if a.tipo is TipoAresta.CITA]
    assert [a.destino for a in cita] == ["norma-lei-13709-2018-art-7", "norma-lei-13709-2018-art-8"]
    assert [(a.evidencia.inicio, a.evidencia.fim) for a in cita] == [(2, 40), (14, 40)]


def test_dispositivos_e_formatos_de_numero() -> None:
    assert citados("O § 1º do art. 58 da CLT.") == [
        "norma-decreto-lei-5452-1943-art-58-paragrafo-1"
    ]
    assert citados("O caput do art. 5º da CF/88.") == ["norma-constituicao-1988-art-5-caput"]
    assert citados("O art. 6º, III, do CDC.") == ["norma-lei-8078-1990-art-6-inciso-3"]
    assert citados("O art. 5º, LIV, da CF/88.") == ["norma-constituicao-1988-art-5-inciso-54"]
    assert citados("O art. 7º da Lei 13709/2018.") == ["norma-lei-13709-2018-art-7"]
    assert citados("A Lei 12.846/2013, art. 5º, pune.") == ["norma-lei-12846-2013-art-5"]
    assert citados("O art. 9º da Lei Complementar 101/2000.") == [
        "norma-lei-complementar-101-2000-art-9"
    ]
    assert citados("O art. 1º do Decreto-Lei 2.848/1940.") == ["norma-decreto-lei-2848-1940-art-1"]
    assert citados("O art. 121-A do CP.") == ["norma-decreto-lei-2848-1940-art-121-a"]


def test_aposto_entre_parenteses_nao_vira_citacao_propria() -> None:
    assert citados("A LGPD (Lei 13.709/2018) é a norma geral.") == ["norma-lei-13709-2018"]
    assert citados("O art. 121 do CP (Decreto-Lei 2.848/1940) pune.") == [
        "norma-decreto-lei-2848-1940-art-121"
    ]
    # aposto que contradiz a tabela: não liga
    assert citados("A LGPD (Lei 8.078/1990) é a norma geral.") == []


def test_arestas_cita_e_parte_de_com_evidencia() -> None:
    texto = "Veja o § 1º do art. 58 da CLT."
    extracao = extrair(texto)
    pares = [(a.tipo, a.origem, a.destino) for a in extracao.arestas]
    nota = ler(texto)
    trecho = id_do_trecho(nota.id, nota.trechos[0].ancora)
    assert pares == [
        (TipoAresta.CITA, trecho, "norma-decreto-lei-5452-1943-art-58-paragrafo-1"),
        (
            TipoAresta.PARTE_DE,
            "norma-decreto-lei-5452-1943-art-58-paragrafo-1",
            "norma-decreto-lei-5452-1943-art-58",
        ),
        (TipoAresta.PARTE_DE, "norma-decreto-lei-5452-1943-art-58", "norma-decreto-lei-5452-1943"),
    ]
    ids = {n.id for n in extracao.nos}
    assert ids == {
        "norma-decreto-lei-5452-1943",
        "norma-decreto-lei-5452-1943-art-58",
        "norma-decreto-lei-5452-1943-art-58-paragrafo-1",
    }
    for no in extracao.nos:
        assert no.tipo is TipoNo.NORMA
        assert no.arquivo is None
    inicio = texto.index("§")
    fim = texto.index("CLT") + 3
    for aresta in extracao.arestas:
        e = aresta.evidencia
        assert (e.inicio, e.fim) == (inicio, fim)
        assert e.trecho == trecho
        assert e.arquivo == "nota.md"
        assert (e.regra, e.regra_versao) == ("normas", 1)
        assert e.prometeu_versao == prometeu.__version__


def test_norma_sem_artigo_so_tem_cita() -> None:
    extracao = extrair("A Lei 13.709/2018 estabelece a LGPD.")
    assert [(a.tipo, a.destino) for a in extracao.arestas] == [
        (TipoAresta.CITA, "norma-lei-13709-2018")
    ]
    assert [n.id for n in extracao.nos] == ["norma-lei-13709-2018"]
    assert extracao.nos[0].titulo == "Lei 13.709/2018"


def test_no_de_norma_nunca_existe_sem_a_versao_da_regra() -> None:
    extracao = extrair("O art. 7º da Lei 13.709/2018.")
    versoes = {a.evidencia.regra_versao for a in extracao.arestas}
    assert versoes == {RegraNormas.versao} == {1}
    assert RegraNormas.nome == "normas"
    assert extrair("Sem nenhuma norma aqui.").nos == ()


def test_mesma_norma_repetida_gera_um_no_e_uma_ocorrencia_por_aparicao() -> None:
    extracao = extrair("O art. 7º da LGPD. Também o art. 7º da LGPD.")
    assert len([a for a in extracao.arestas if a.tipo is TipoAresta.CITA]) == 2
    assert len({n.id for n in extracao.nos}) == len(extracao.nos) == 2


def test_so_o_trecho_conta_e_a_saida_e_deterministica() -> None:
    texto = "Primeiro o art. 5º da CF/88.\n\nDepois o art. 7º da LGPD.\n"
    a, b = extrair(texto), extrair(texto)
    assert a == b
    assert [x.destino for x in a.arestas if x.tipo is TipoAresta.CITA] == [
        "norma-constituicao-1988-art-5",
        "norma-lei-13709-2018-art-7",
    ]


def test_teto_de_ocorrencias_avisa_index_limit_sem_texto_da_nota() -> None:
    texto = " ".join(f"{CANARIO} art. {i} da CLT." for i in range(1, 9))
    extracao = extrair(texto, LimitesIndice(max_ocorrencias=3))
    cita = [a for a in extracao.arestas if a.tipo is TipoAresta.CITA]
    assert len(cita) == 3
    assert [d.code for d in extracao.diagnosticos] == ["INDEX_LIMIT"]
    assert all(CANARIO not in d.message for d in extracao.diagnosticos)
    assert {n.id for n in extracao.nos} == {
        "norma-decreto-lei-5452-1943",
        "norma-decreto-lei-5452-1943-art-1",
        "norma-decreto-lei-5452-1943-art-2",
        "norma-decreto-lei-5452-1943-art-3",
    }


def test_entrada_hostil_termina_rapido() -> None:
    for texto in (
        "art. " * 20000 + "7º da Lei 13.709/2018",
        "art. 7º, " * 20000 + "da CLT",
        "art. 7º e o " * 20000 + "art. 8º da CC",
        "Lei " * 20000 + "13.709/2018",
        "1" * 100000 + "/2018 Lei " + "9" * 100000,
        "(" * 50000 + "Lei 13.709/2018" + ")" * 50000,
    ):
        inicio = time.monotonic()
        extrair(texto)
        assert time.monotonic() - inicio < 2.0
