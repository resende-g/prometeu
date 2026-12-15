"""Tabela fechada de siglas de normas (G4). Sigla fora desta tabela nunca vira norma.

A chave é a sigla exatamente como escrita (maiúsculas, sem normalização). ``id_base`` é o
que vem depois de ``norma-`` no id do nó (arquitetura 4.2); ``lei`` é a equivalência com o
ato numerado, quando existe (espécie, número, ano). Ela serve para conferir o aposto
``LGPD (Lei 13.709/2018)``: se o número entre parênteses não for o da tabela, a regra não liga.

A sigla é só outra forma de escrever a lei (arquitetura 4.2: ``norma-<espécie>-<número>-<ano>``,
"siglas pela tabela fechada"): o ``id_base`` é sempre o do ato numerado, então ``CDC`` e
``Lei 8.078/1990`` dão o MESMO nó, com o mesmo título e os mesmos atributos (derivados da
chave canônica, nunca da sigla como escrita). Exceção por decisão do orquestrador: a
Constituição de 1988 não tem número de ato e usa o id ``constituicao-1988``, título fixo.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class SiglaNorma:
    sigla: str
    id_base: str  # "lei-8078-1990" → nó "norma-lei-8078-1990"
    lei: tuple[str, int, int] | None  # (espécie, número, ano) do ato numerado; None na CF/88
    titulo_fixo: str | None = None  # só quando não há ato numerado (CF/88)


def _tabela(*siglas: SiglaNorma) -> Mapping[str, SiglaNorma]:
    return MappingProxyType({s.sigla: s for s in siglas})


SIGLAS: Mapping[str, SiglaNorma] = _tabela(
    SiglaNorma("LGPD", "lei-13709-2018", ("lei", 13709, 2018)),
    SiglaNorma("CF/88", "constituicao-1988", None, "Constituição Federal de 1988"),
    SiglaNorma("CDC", "lei-8078-1990", ("lei", 8078, 1990)),
    SiglaNorma("CLT", "decreto-lei-5452-1943", ("decreto-lei", 5452, 1943)),
    SiglaNorma("CPC", "lei-13105-2015", ("lei", 13105, 2015)),
    SiglaNorma("CC", "lei-10406-2002", ("lei", 10406, 2002)),
    SiglaNorma("CP", "decreto-lei-2848-1940", ("decreto-lei", 2848, 1940)),
    SiglaNorma("CPP", "decreto-lei-3689-1941", ("decreto-lei", 3689, 1941)),
    SiglaNorma("Marco Civil", "lei-12965-2014", ("lei", 12965, 2014)),
)
