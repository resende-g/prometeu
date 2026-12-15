"""Normas (G4): a sigla leva ao MESMO nó do ato numerado (arquitetura 4.2).

``CDC`` e ``Lei 8.078/1990`` são a mesma lei: mesmo id, mesmo título, mesmos atributos.
"""

import pytest
from tests.unit.test_grafo_rules_normas import extrair

from prometeu.graph.dados.siglas import SIGLAS
from prometeu.graph.modelo import No, TipoAresta
from prometeu.graph.regras.normas import RegraNormas

PARES = [
    ("CDC", "Lei 8.078/1990"),
    ("CC", "Lei 10.406/2002"),
    ("CPC", "Lei 13.105/2015"),
    ("LGPD", "Lei 13.709/2018"),
    ("Marco Civil", "Lei 12.965/2014"),
    ("CLT", "Decreto-Lei 5.452/1943"),
    ("CP", "Decreto-Lei 2.848/1940"),
    ("CPP", "Decreto-Lei 3.689/1941"),
]


def nos_por_id(texto: str) -> dict[str, No]:
    return {n.id: n for n in extrair(texto).nos}


@pytest.mark.parametrize(("sigla", "lei"), PARES)
def test_sigla_e_numero_da_mesma_lei_dao_o_mesmo_no(sigla: str, lei: str) -> None:
    da_sigla = nos_por_id(f"O art. 6º do {sigla}.")
    do_numero = nos_por_id(f"O art. 6º da {lei}.")
    assert da_sigla.keys() == do_numero.keys()
    assert da_sigla == do_numero
    assert not any("sigla" in n.atributos for n in da_sigla.values())


def test_titulo_vem_da_chave_canonica_e_nao_da_sigla() -> None:
    nos = nos_por_id("O art. 6º do CDC.")
    assert nos["norma-lei-8078-1990"].titulo == "Lei 8.078/1990"
    assert nos["norma-lei-8078-1990-art-6"].titulo == "Lei 8.078/1990, art. 6º"
    clt = nos_por_id("O art. 58 da CLT.")
    assert clt["norma-decreto-lei-5452-1943"].titulo == "Decreto-Lei 5.452/1943"


def test_cf88_nao_tem_numero_e_usa_constituicao_1988() -> None:
    extracao = extrair("O art. 5º da CF/88.")
    assert [a.destino for a in extracao.arestas if a.tipo is TipoAresta.CITA] == [
        "norma-constituicao-1988-art-5"
    ]
    nos = {n.id: n for n in extracao.nos}
    assert nos["norma-constituicao-1988"].titulo == "Constituição Federal de 1988"


def test_tabela_de_siglas_so_tem_ids_canonicos() -> None:
    for sigla in SIGLAS.values():
        if sigla.lei is None:
            assert sigla.id_base == "constituicao-1988"
        else:
            especie, numero, ano = sigla.lei
            assert sigla.id_base == f"{especie}-{numero}-{ano}"


def test_aposto_de_sigla_com_lei_cita_o_mesmo_id() -> None:
    extracao = extrair("A LGPD (Lei 13.709/2018) vale.")
    assert [a.destino for a in extracao.arestas] == ["norma-lei-13709-2018"]
    assert RegraNormas.versao == 1
