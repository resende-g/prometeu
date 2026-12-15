"""Regra de órgãos: ``emitida_por`` para menção a órgão da **lista fechada** (G6).

Só liga o que está em ``graph/dados/orgaos.py``; o resto é ignorado, nunca adivinhado.

Decisões onde a arquitetura não fixa:

* **Origem da aresta**: a regra vê uma nota por vez, sem a regra de normas. Por isso a
  ocorrência é ``trecho → órgão`` (como no corpus anotado), com a evidência no trecho da
  menção. A leitura "norma → órgão" da arquitetura 4.1 é a sinapse agregada (P1) que o
  indexador deriva depois; a regra emite uma ocorrência por aparição e nenhuma agregação.
* **Id do nó**: ``orgao-<chave canônica>`` (arquitetura 4.2), derivado só da sigla canônica
  (ou do slug do nome, para órgão sem sigla). A regra de julgados (G5) gera os mesmos ids
  para STF e STJ. O título do nó vem da tabela (sigla ou nome), nunca do texto. Nó de
  entidade compartilhada: ``arquivo`` e ``ancora`` nulos.
* **Sigla**: só em maiúsculas, inteira, não colada em letra, dígito, ``_`` ou ``-``
  (``ASTF``, ``STFx``, ``STJ2`` não contam). ``TRF`` sozinha é ambígua e é ignorada;
  ``TRF1`` a ``TRF6`` (também ``TRF-1``) ligam. ``CNJ/STF`` são dois órgãos, duas
  ocorrências.
* **Nome por extenso**: liga no nome. Se a sigla do mesmo órgão aparece na mesma frase
  (``Supremo Tribunal Federal (STF)``, ``O TRF1 é o Tribunal Regional Federal da 1ª
  Região``), é uma menção só e liga só na sigla, como o corpus anota. Frase termina em
  ``. ; ! ?`` ou quebra de linha. Sem normalização Unicode: nome com acento decomposto (NFD)
  não casa, fica de fora.
* **Texto de link e URL**: não são tratados à parte; a regra lê o texto plano do trecho.
* **Teto**: ``max_ocorrencias`` mantém as primeiras (``INDEX_LIMIT``) e só os nós das
  ocorrências mantidas saem.

A expressão é uma alternância de literais fixos com âncoras de borda, sem quantificador
aninhado; a busca é linear no tamanho do texto.
"""

import re

from prometeu.graph.dados.orgaos import ORGAOS, Orgao
from prometeu.graph.modelo import Aresta, LimitesIndice, No, NotaLida, TipoAresta, TipoNo
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import evidencia, ids_dos_trechos, limitar, ordem_dos_trechos

_POR_FORMA: dict[str, Orgao] = {}
_POR_SIGLA: dict[str, Orgao] = {}
for _orgao in ORGAOS:
    for _forma in (*_orgao.siglas, *_orgao.nomes):
        _POR_FORMA[_forma] = _orgao
    for _sigla in _orgao.siglas:
        _POR_SIGLA[_sigla] = _orgao

# "TRF-1" é a mesma região que "TRF1"; o hífen sai antes da consulta à tabela.
_FORMAS = sorted(
    {*_POR_FORMA, *(f"{o.siglas[0][:3]}-{o.siglas[0][3:]}" for o in ORGAOS if o.id[6:9] == "trf")},
    key=lambda forma: (-len(forma), forma),
)
_ORGAO = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(f) for f in _FORMAS) + r")(?!\w)")
_FIM_DE_FRASE = re.compile(r"[.;!?\n]")


def no_do_orgao(orgao: Orgao) -> No:
    """O nó de um órgão da tabela; é o único construtor (a regra de julgados também o usa)."""
    return No(orgao.id, TipoNo.ORGAO, orgao.titulo, None, None, {})


def no_do_tribunal(sigla: str) -> No:
    """O nó do órgão cuja sigla canônica é ``sigla`` (precisa estar na tabela fechada)."""
    return no_do_orgao(_POR_SIGLA[sigla])


def _orgao_da_forma(forma: str) -> Orgao:
    return _POR_FORMA.get(forma) or _POR_FORMA[forma.replace("-", "")]


class RegraOrgaos:
    """``emitida_por``: trecho → órgão, só da lista fechada. Sem estado entre notas."""

    __slots__ = ("_limites",)

    nome: str = "orgaos"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def extrair(self, nota: NotaLida) -> Extracao:
        ids = ids_dos_trechos(nota)
        ordem = ordem_dos_trechos(nota)
        achadas: list[tuple[Aresta, No]] = []
        for trecho in sorted(nota.trechos, key=lambda t: ordem[t.ancora]):
            texto = trecho.texto
            achados = [(m, _orgao_da_forma(m.group())) for m in _ORGAO.finditer(texto)]
            for achado, orgao in (
                a for a in achados if not self._repete_a_sigla(texto, a, achados)
            ):
                no = no_do_orgao(orgao)
                aresta = Aresta(
                    ids[trecho.ancora],
                    orgao.id,
                    TipoAresta.EMITIDA_POR,
                    evidencia(
                        nota,
                        ids[trecho.ancora],
                        achado.start(),
                        achado.end(),
                        self.nome,
                        self.versao,
                    ),
                )
                achadas.append((aresta, no))
        mantidas, avisos = limitar(self.nome, achadas, self._limites.max_ocorrencias)
        nos = {no.id: no for _, no in mantidas}
        return Extracao(tuple(nos.values()), tuple(aresta for aresta, _ in mantidas), avisos)

    @staticmethod
    def _repete_a_sigla(
        texto: str, achado: tuple[re.Match[str], Orgao], todos: list[tuple[re.Match[str], Orgao]]
    ) -> bool:
        """Nome por extenso cuja sigla, do mesmo órgão, está na mesma frase."""
        match, orgao = achado
        if match.group() in _POR_SIGLA:
            return False
        for outro, outro_orgao in todos:
            if outro_orgao is not orgao or outro.group() not in _POR_SIGLA:
                continue
            inicio, fim = sorted((match.start(), outro.start()))
            if not _FIM_DE_FRASE.search(texto, inicio, fim):
                return True
        return False
