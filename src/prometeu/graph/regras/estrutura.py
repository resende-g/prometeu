"""Regra de estrutura: ``contem`` documento → seção → trecho (arquitetura 4.1 e 4.2).

Gera também os nós do próprio arquivo (documento, seções e trechos): é a única regra que os
cria, porque os ids de seção e trecho têm a forma ``<doc>#...`` e pertencem à nota.

Decisões onde a arquitetura não fixa:

* Cada aresta ``contem`` tem como evidência o **trecho que sustenta o filho**: para um trecho,
  ele mesmo (``0..len(texto)``); para uma seção, o primeiro trecho dela (o título). Assim a
  evidência sempre existe e cabe no texto do trecho.
* Ordem: pré-ordem do texto. Percorrem-se os trechos na ordem da nota; a seção (e as
  ancestrais ainda não ligadas) é ligada à primeira vez que um trecho dela aparece. Os nós saem
  como documento, seções (ordem da nota) e trechos (ordem da nota).
* Seção sem trecho próprio (só ocorre em ``NotaLida`` montada à mão; o parser sempre cria o
  trecho do título) não vira nó; as seções filhas sobem para a ancestral mais próxima que vira.
* O teto ``max_ocorrencias`` corta só as **arestas** (``INDEX_LIMIT``); os nós ficam todos,
  para a busca continuar achando o trecho.
"""

from prometeu.graph.modelo import Aresta, LimitesIndice, No, NotaLida, TipoAresta, TipoNo, Trecho
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import (
    cortar,
    evidencia,
    ids_dos_trechos,
    limitar,
    primeira_linha,
)


class RegraEstrutura:
    """``contem``: hierarquia da nota. Sem estado entre notas."""

    __slots__ = ("_limites",)

    nome: str = "estrutura"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def extrair(self, nota: NotaLida) -> Extracao:
        maximo_titulo = self._limites.max_titulo
        ids = ids_dos_trechos(nota)
        # primeiro trecho de cada seção: o que sustenta a ligação da seção ao pai
        sustento: dict[str, Trecho] = {}
        for trecho in nota.trechos:
            if trecho.secao is not None:
                sustento.setdefault(trecho.secao, trecho)
        secoes = {secao.id: secao for secao in nota.secoes if secao.id in sustento}
        todas = {secao.id: secao for secao in nota.secoes}

        def pai_que_vira_no(secao_id: str) -> str | None:
            visitadas = {secao_id}
            pai = todas[secao_id].pai
            while pai is not None and pai not in secoes and pai not in visitadas:
                visitadas.add(pai)
                pai = todas[pai].pai
            return pai if pai in secoes else None

        pais = {secao_id: pai_que_vira_no(secao_id) for secao_id in secoes}

        nos = [
            No(
                nota.id,
                TipoNo.DOCUMENTO,
                cortar(nota.titulo, maximo_titulo),
                nota.caminho,
                None,
                {"origem": nota.origem.value},
            )
        ]
        nos.extend(
            No(
                f"{nota.id}#{secao.id}",
                TipoNo.SECAO,
                cortar(secao.titulo, maximo_titulo),
                nota.caminho,
                secao.id,
                {"nivel": secao.nivel},
            )
            for secao in secoes.values()
        )
        nos.extend(
            No(
                ids[trecho.ancora],
                TipoNo.TRECHO,
                cortar(primeira_linha(trecho.texto), maximo_titulo),
                nota.caminho,
                trecho.ancora,
                {"bloco": trecho.bloco, "linha": trecho.linha},
            )
            for trecho in nota.trechos
        )

        arestas: list[Aresta] = []
        ligadas: set[str] = set()

        def ligar(origem: str, destino: str, sustentador: str, tamanho: int) -> None:
            arestas.append(
                Aresta(
                    origem,
                    destino,
                    TipoAresta.CONTEM,
                    evidencia(nota, sustentador, 0, tamanho, self.nome, self.versao),
                )
            )

        def ligar_secao(secao_id: str) -> None:
            cadeia: list[str] = []
            atual: str | None = secao_id
            while atual is not None and atual not in ligadas and atual not in cadeia:
                cadeia.append(atual)
                atual = pais[atual]
            for filha in reversed(cadeia):
                ligadas.add(filha)
                pai = pais[filha]
                sustentador = sustento[filha]
                ligar(
                    nota.id if pai is None else f"{nota.id}#{pai}",
                    f"{nota.id}#{filha}",
                    ids[sustentador.ancora],
                    len(sustentador.texto),
                )

        for trecho in nota.trechos:
            if trecho.secao is None:
                origem = nota.id
            else:
                ligar_secao(trecho.secao)
                origem = f"{nota.id}#{trecho.secao}"
            ligar(origem, ids[trecho.ancora], ids[trecho.ancora], len(trecho.texto))

        mantidas, avisos = limitar(self.nome, arestas, self._limites.max_ocorrencias)
        return Extracao(tuple(nos), mantidas, avisos)
