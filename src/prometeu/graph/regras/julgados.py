"""Regra de julgados: ``cita`` (trecho → julgado) e ``julgado_por`` (julgado → órgão).

Ids (arquitetura 4.2): ``julgado-<tribunal>-<classe>[-<classe>...]-<número>`` e o órgão do
tribunal como ``orgao-<sigla canônica em minúsculas>`` (``orgao-stf``, ``orgao-stj``...).
**O id do nó órgão é, de propósito, o mesmo que a regra de órgãos (G6) gera para a mesma
sigla**: as duas regras emitem o nó e o indexador funde por id. Por isso a sigla aqui é a
canônica da tabela de órgãos e o nó (título e atributos) é montado pela mesma função da G6
(``no_do_tribunal``), sem duplicar a tabela.

Decisões onde a arquitetura não fixa (na dúvida, não liga):

* **Só siglas de classe** (``REsp``, ``ADI``, ``HC``...), com número. Nome por extenso
  (``Habeas Corpus 222``, ``Recurso Extraordinário``) não liga. Classe sem número não liga.
* **Número**: dígitos com milhar por ponto (``1.234.567``) ou sem; ``/UF`` colado entra no
  trecho, mas não no id. Número seguido de letra, ``/`` ou ``.`` + dígito é recusado
  (``REsp 123/2020`` é numeração por ano, não o número do processo). Zeros à esquerda saem do
  id; número zero não liga.
* **Tribunal pela classe, só se inequívoco**: ``REsp``, ``AREsp`` e ``EREsp`` são do STJ;
  ``ADI``, ``ADC``, ``ADO``, ``ADPF`` e ``ACO``, do STF (classes exclusivas); ``RE`` e ``ARE``
  têm o STF como padrão. Classe ambígua (``AI``, ``HC``, ``RHC``, ``MS``, ``RMS``, ``Rcl``,
  ``MI``, ``Pet``) só liga com tribunal explícito. Nunca se adivinha tribunal.
* **Tribunal explícito** é a sigla (``STF``, ``STJ``, ``TST``, ``TSE``, ``STM``) logo antes da
  classe, ligada por preposição (``O STJ no AI 777/SC``, ``o STF nos EDcl no RE 1/ES``). Ele
  vale sobre o padrão em ``RE``/``ARE`` e nas ambíguas (``STJ no RE 9`` liga ao STJ). Numa
  classe exclusiva, tribunal explícito diferente é contradição e não liga.
* **Cadeia de recursos** (``EDcl``, ``AgInt``, ``AgRg``, ``AgR``, ``EDv``, ``EAg``, ``ED``,
  até 3, com ``no``/``na``/``em``) entra no trecho e no id (``agint-resp``); o tribunal é o do
  recurso principal. Embargos sem recurso principal não ligam.
* **Súmula**: só com tribunal explícito depois do número (``Súmula 123 do STJ``; o trecho
  inclui o tribunal). ``Súmula Vinculante`` é sempre do STF (só existe lá); sem tribunal liga
  ao STF, com outro tribunal não liga. Plural (``Súmulas 1 e 2``) não liga.
* O tribunal depois do número (``HC 123 do STJ``) **não** é lido: não liga.
* Uma ocorrência gera ``cita`` e ``julgado_por``, ambas com a mesma evidência. O peso (P1) é
  agregado depois, a partir das ocorrências. Teto ``max_ocorrencias`` por ocorrência, mantendo
  as primeiras (``INDEX_LIMIT``); só os nós das ocorrências mantidas saem.

As expressões são lineares: repetições limitadas de alternativas fixas, sem quantificador
aninhado; a classe sem número falha no primeiro ``\\d``.
"""

import re
from dataclasses import dataclass

from prometeu.graph.modelo import Aresta, LimitesIndice, No, NotaLida, TipoAresta, TipoNo
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import evidencia, ids_dos_trechos, limitar, ordem_dos_trechos
from prometeu.graph.regras.orgaos import no_do_tribunal

_TRIBUNAIS = "STF|STJ|TST|TSE|STM"
_FIM_DE_PALAVRA = r"(?![A-Za-z0-9])"
_NUMERO = r"(?P<num>\d+(?:\.\d{3})*)(?:/[A-Z]{2})?(?![A-Za-z0-9/]|\.\d)"

# classe → tribunal padrão e se ele é exclusivo; ausente da tabela = ambígua
_EXCLUSIVAS = {
    "REsp": "STJ",
    "AREsp": "STJ",
    "EREsp": "STJ",
    "ADI": "STF",
    "ADC": "STF",
    "ADO": "STF",
    "ADPF": "STF",
    "ACO": "STF",
}
_PADRAO = {"RE": "STF", "ARE": "STF"}
_AMBIGUAS = ("HC", "RHC", "MS", "RMS", "AI", "Rcl", "MI", "Pet")
_CLASSES = "|".join(sorted((*_EXCLUSIVAS, *_PADRAO, *_AMBIGUAS), key=len, reverse=True))
_RECURSOS = "EDcl|AgInt|AgRg|AgR|EDv|EAg|ED"

_CLASSE = re.compile(
    rf"(?<![A-Za-z0-9])"
    rf"(?:(?P<trib>{_TRIBUNAIS}) (?:no|na|nos|nas|do|da|dos|das) )?"
    rf"(?P<cadeia>(?:(?:{_RECURSOS}) (?:no|na|em) ){{0,3}})"
    rf"(?P<classe>{_CLASSES}) {_NUMERO}"
)
_SUMULA = re.compile(
    rf"(?<![A-Za-z0-9])S[úu]mula(?P<vinc> Vinculante)?(?: n[.ºo°]{{1,2}})? "
    rf"(?P<num>\d+)(?:(?= d[oa] )(?: do (?P<trib>{_TRIBUNAIS}){_FIM_DE_PALAVRA})?)?"
    rf"(?![A-Za-z0-9/]|\.\d)"
)
_RECURSO_RE = re.compile(_RECURSOS)


@dataclass(frozen=True, slots=True)
class _Achado:
    inicio: int
    fim: int
    tribunal: str
    classes: str  # "agint-resp", "sumula", "sumula-vinculante"
    titulo_classe: str  # "AgInt no REsp", "Súmula"
    numero: str  # só dígitos, sem zeros à esquerda


def _milhar(numero: str) -> str:
    return f"{int(numero):,}".replace(",", ".")


def _numero(bruto: str) -> str | None:
    digitos = bruto.replace(".", "").lstrip("0")
    return digitos or None


def _classe(achado: re.Match[str]) -> _Achado | None:
    numero = _numero(achado["num"])
    if numero is None:
        return None
    classe, explicito = achado["classe"], achado["trib"]
    exclusivo = _EXCLUSIVAS.get(classe)
    if exclusivo is not None and explicito not in (None, exclusivo):
        return None  # contradição: nunca se adivinha
    tribunal = explicito or exclusivo or _PADRAO.get(classe)
    if tribunal is None:
        return None  # classe ambígua sem tribunal explícito
    cadeia = achado["cadeia"].split()
    recursos = cadeia[0::3]
    return _Achado(
        achado.start("cadeia"),
        achado.end(),
        tribunal,
        "-".join(c.lower() for c in (*recursos, classe)),
        " no ".join((*recursos, classe)),
        numero,
    )


def _sumula(achado: re.Match[str]) -> _Achado | None:
    numero = _numero(achado["num"])
    if numero is None:
        return None
    vinculante, explicito = achado["vinc"] is not None, achado["trib"]
    if vinculante:
        if explicito not in (None, "STF"):
            return None
    elif explicito is None:
        return None  # súmula sem tribunal explícito não liga
    return _Achado(
        achado.start(),
        achado.end(),
        "STF" if vinculante else str(explicito),
        "sumula-vinculante" if vinculante else "sumula",
        "Súmula Vinculante" if vinculante else "Súmula",
        numero,
    )


class RegraJulgados:
    """``cita``: trecho → julgado; ``julgado_por``: julgado → órgão. Sem estado entre notas."""

    __slots__ = ("_limites",)

    nome: str = "julgados"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def extrair(self, nota: NotaLida) -> Extracao:
        ids = ids_dos_trechos(nota)
        ordem = ordem_dos_trechos(nota)
        achadas: list[tuple[str, _Achado]] = []
        for trecho in sorted(nota.trechos, key=lambda t: ordem[t.ancora]):
            texto = trecho.texto
            achados = [_classe(m) for m in _CLASSE.finditer(texto)]
            achados += [_sumula(m) for m in _SUMULA.finditer(texto)]
            achadas += [
                (trecho.ancora, a)
                for a in sorted((a for a in achados if a is not None), key=lambda a: a.inicio)
            ]
        mantidas, avisos = limitar(self.nome, achadas, self._limites.max_ocorrencias)

        nos: dict[str, No] = {}
        arestas: list[Aresta] = []
        for ancora, a in mantidas:
            sigla = a.tribunal
            no_orgao = no_do_tribunal(sigla)
            id_orgao = no_orgao.id
            id_julgado = f"julgado-{sigla.lower()}-{a.classes}-{a.numero}"
            nos.setdefault(
                id_julgado,
                No(
                    id_julgado,
                    TipoNo.JULGADO,
                    f"{a.titulo_classe} {_milhar(a.numero)} ({sigla})",
                    None,
                    None,
                    {"tribunal": sigla, "numero": a.numero},
                ),
            )
            nos.setdefault(id_orgao, no_orgao)
            ev = evidencia(nota, ids[ancora], a.inicio, a.fim, self.nome, self.versao)
            arestas.append(Aresta(ids[ancora], id_julgado, TipoAresta.CITA, ev))
            arestas.append(Aresta(id_julgado, id_orgao, TipoAresta.JULGADO_POR, ev))
        return Extracao(tuple(nos.values()), tuple(arestas), avisos)
