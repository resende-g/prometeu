"""O nó ``orgao-<sigla>`` sai idêntico da regra de julgados (G5) e da de órgãos (G6)."""

import pytest

from prometeu.graph.modelo import LimitesIndice, NotaLida
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras.julgados import RegraJulgados
from prometeu.graph.regras.orgaos import RegraOrgaos

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"


def ler(texto: str) -> NotaLida:
    return LeitorMarkdown().ler("nota.md", (CAB + texto).encode("utf-8"), LimitesIndice())


@pytest.mark.parametrize(
    ("julgado", "sigla"),
    [
        ("O RE 1234 foi decidido.", "STF"),
        ("O REsp 1234 foi decidido.", "STJ"),
        ("O TST no AI 777/SP foi decidido.", "TST"),
    ],
)
def test_no_do_tribunal_e_identico_nas_duas_regras(julgado: str, sigla: str) -> None:
    id_no = f"orgao-{sigla.lower()}"
    de_julgados = {n.id: n for n in RegraJulgados().extrair(ler(julgado)).nos}
    de_orgaos = {n.id: n for n in RegraOrgaos().extrair(ler(f"O {sigla} decidiu.")).nos}
    assert id_no in de_julgados
    assert de_julgados[id_no] == de_orgaos[id_no]
