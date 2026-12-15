"""Tabela fechada de siglas de normas (G4). Sigla fora desta tabela nunca vira norma.

A chave é a sigla exatamente como escrita (maiúsculas, sem normalização). ``id_base`` é o
que vem depois de ``norma-`` no id do nó (arquitetura 4.2); ``lei`` é a equivalência com o
ato numerado, quando existe (espécie, número, ano). Ela serve para conferir o aposto
``LGPD (Lei 13.709/2018)``: se o número entre parênteses não for o da tabela, a regra não liga.

Os ids seguem o corpus anotado: ``CDC`` e ``Marco Civil`` têm id próprio (``norma-cdc``,
``norma-marco-civil``), distinto do id numerado (``norma-lei-8078-1990``). Unir os dois ids é
decisão do indexador (alias), não desta tabela; ``lei`` guarda a ponte.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class SiglaNorma:
    sigla: str
    id_base: str  # "cf88" → nó "norma-cf88"
    titulo: str
    lei: tuple[str, int, int] | None  # (espécie, número, ano) do ato numerado equivalente


def _tabela(*siglas: SiglaNorma) -> Mapping[str, SiglaNorma]:
    return MappingProxyType({s.sigla: s for s in siglas})


SIGLAS: Mapping[str, SiglaNorma] = _tabela(
    SiglaNorma("LGPD", "lei-13709-2018", "Lei 13.709/2018", ("lei", 13709, 2018)),
    SiglaNorma("CF/88", "cf88", "CF/88", None),
    SiglaNorma("CDC", "cdc", "CDC", ("lei", 8078, 1990)),
    SiglaNorma("CLT", "clt", "CLT", ("decreto-lei", 5452, 1943)),
    SiglaNorma("CPC", "cpc", "CPC", ("lei", 13105, 2015)),
    SiglaNorma("CC", "cc", "CC", ("lei", 10406, 2002)),
    SiglaNorma("CP", "cp", "CP", ("decreto-lei", 2848, 1940)),
    SiglaNorma("CPP", "cpp", "CPP", ("decreto-lei", 3689, 1941)),
    SiglaNorma("Marco Civil", "marco-civil", "Marco Civil", ("lei", 12965, 2014)),
)
