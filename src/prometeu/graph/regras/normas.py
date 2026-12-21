"""Regra de normas: ``cita`` (trecho → norma) e ``parte_de`` (artigo → norma).

Puro: sem E/S, sem rede, sem estado entre notas.

Decisões onde o plano e a arquitetura não fixam (sempre a opção conservadora: na dúvida,
não liga):

* **Mesma frase = colado.** O dispositivo (``art. 7º``, ``§ 1º do art. 58``, ``caput do art.
  5º``, ``art. 6º, III``) só liga à norma que vem *logo depois dele*, separada apenas por
  ``do``/``da``/``de`` (``art. 7º da Lei 13.709/2018``, ``art. 6º do CDC``), ou à norma que
  vem *logo antes*, com vírgula (``Lei 12.846/2013, art. 5º``). Enumeração de artigos
  (``art. 7º e o art. 8º da Lei X``) liga cada um à norma do fim. Qualquer coisa no meio
  (outra frase, oração intercalada) desfaz a ligação: nunca se infere norma de outra frase.
* **O que é norma.** ``Lei``, ``Lei Complementar``, ``Decreto``, ``Decreto-Lei`` e ``Medida
  Provisória`` com ``número/ano`` (ano de 4 dígitos; ponto de milhar opcional; ``nº``
  opcional), ou uma sigla da tabela fechada (``graph/dados/siglas.py``). A sigla é sensível a
  maiúsculas e nunca vale dentro de palavra (``xLGPDy``). ``desta Lei``, ``esta Lei``, ``Este
  Código`` e ``a referida Lei`` não têm número nem sigla: não ligam.
* **Sigla sozinha não liga** (``O CC define...``), só com dispositivo (``art. 186 do CC``) ou em
  aposto de lei (``LGPD (Lei 13.709/2018)``): então a citação é a sigla, com o id da lei entre
  parênteses, desde que bata com a equivalência da tabela. Lei entre parênteses sem sigla
  colada é aposto e não é citação própria (``art. 121 do CP (Decreto-Lei 2.848/1940)``).
* **Ids** (arquitetura 4.2): ``norma-<espécie>-<número>-<ano>``; a sigla é só outra forma de
  escrever a lei e leva ao MESMO id (``CDC`` = ``Lei 8.078/1990``), com título e atributos
  derivados da chave canônica, nunca da sigla escrita. A CF/88 não tem número:
  ``norma-constituicao-1988`` (decisão do orquestrador). Depois do id da norma vêm
  ``-art-<n>[-<letra>]`` e, abaixo do artigo, ``-caput``, ``-paragrafo-<n>`` ou ``-inciso-<n>``
  (inciso em número arábico). ``cita`` aponta o nó mais específico; ``parte_de`` sobe a
  hierarquia (parágrafo/inciso → artigo → norma). Um dispositivo com dois níveis (``§`` e
  inciso) é ignorado. ``arts.`` no plural e artigos listados só por vírgula não ligam.
* O teto ``max_ocorrencias`` conta citações (uma citação = seus ``cita`` e ``parte_de``); o
  corte vira ``INDEX_LIMIT`` e só saem os nós das citações mantidas.

As expressões são lineares: classes repetidas limitadas, sem quantificador aninhado, e cada
busca recomeça no fim da anterior. A ligação entre dispositivo e norma é por posição exata
(dicionário), nunca por nova busca.
"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from prometeu.graph.dados.siglas import SIGLAS, SiglaNorma
from prometeu.graph.modelo import (
    Aresta,
    LimitesIndice,
    No,
    NotaLida,
    TipoAresta,
    TipoNo,
)
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import (
    cortar,
    evidencia,
    ids_dos_trechos,
    limitar,
    ordem_dos_trechos,
)

_ESPECIES = {
    "lei": "Lei",
    "lei-complementar": "Lei Complementar",
    "decreto": "Decreto",
    "decreto-lei": "Decreto-Lei",
    "medida-provisoria": "Medida Provisória",
}
_ANO_MIN, _ANO_MAX = 1800, 2100

_ESPECIE_RE = r"Lei\s{1,4}Complementar|Lei|Decreto-Lei|Decreto|Medida\s{1,4}Provisória"
_LEI = re.compile(
    rf"(?<!\w)(?P<esp>{_ESPECIE_RE})\s{{1,4}}(?:n[º°]\s{{0,2}})?"
    r"(?P<num>\d{1,3}(?:\.\d{3})+|\d{1,6})/(?P<ano>\d{4})(?!\d)"
)
_SIGLA = re.compile(
    "(?<!\\w)(?P<sigla>"
    + "|".join(re.escape(s) for s in sorted(SIGLAS, key=len, reverse=True))
    + ")(?!\\w)"
)
_DISP = re.compile(
    r"(?<!\w)"
    r"(?:(?P<caput>[Cc]aput)\s{1,4}d[oa]\s{1,4}"
    r"|§\s{0,2}(?P<par>\d{1,3})[º°]?\s{1,4}d[oa]\s{1,4})?"
    r"(?:[Aa]rt\.|[Aa]rtigo)\s{0,2}(?P<art>\d{1,4}(?:\.\d{3})?)[º°]?"
    r"(?:-(?P<letra>[A-Z])(?!\w))?(?!\w)"
    r"(?:,\s{1,4}(?:(?:inciso\s{1,4})?(?P<inc>[IVXLC]{1,8})(?!\w)"
    r"|§\s{0,2}(?P<par2>\d{1,3})[º°]?))?"
)
_CONECTOR = re.compile(r",?\s{1,4}d[oae]\s{1,4}")
_ENCADEIA = re.compile(r"(?:,\s{1,4}|\s{1,4}e\s{1,4}(?:o\s{1,4}|a\s{1,4})?)")
_VIRGULA = re.compile(r",\s{1,4}")
_ABRE_APOSTO = re.compile(r"\s{1,2}\(\s?")
_ROMANO = re.compile(r"(?=[MDCLXVI])M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")
_VALORES = {"M": 1000, "D": 500, "C": 100, "L": 50, "X": 10, "V": 5, "I": 1}


def _romano(texto: str) -> int | None:
    """Valor de um numeral romano canônico (de 1 a 399 aqui); ``None`` se não for válido."""
    if _ROMANO.fullmatch(texto) is None:
        return None
    total = 0
    for atual, proximo in zip(texto, texto[1:] + " ", strict=True):
        valor = _VALORES[atual]
        total += -valor if _VALORES.get(proximo, 0) > valor else valor
    return total


def _para_romano(valor: int) -> str:
    saida = ""
    for simbolo, quanto in (("C", 100), ("XC", 90), ("L", 50), ("XL", 40), ("X", 10), ("IX", 9)):
        while valor >= quanto:
            saida += simbolo
            valor -= quanto
    for simbolo, quanto in (("V", 5), ("IV", 4), ("I", 1)):
        while valor >= quanto:
            saida += simbolo
            valor -= quanto
    return saida


def _ordinal(numero: int) -> str:
    return f"{numero}º" if numero <= 9 else str(numero)  # noqa: PLR2004


def _milhar(numero: int) -> str:
    return f"{numero:,}".replace(",", ".")


@dataclass(frozen=True, slots=True)
class _Norma:
    """A norma citada: ``id_base`` (sem ``norma-``), título e atributos do nó."""

    id_base: str
    titulo: str
    atributos: Mapping[str, str | int | tuple[str, ...]]
    lei: tuple[str, int, int] | None  # (espécie, número, ano) quando é ato numerado


@dataclass(frozen=True, slots=True)
class _Token:
    inicio: int
    fim: int
    norma: _Norma


@dataclass(frozen=True, slots=True)
class _Dispositivo:
    inicio: int
    fim: int
    artigo: str  # "7", "121-a"
    titulo_artigo: str
    sub: tuple[str, str, str] | None  # (sufixo do id, título, rótulo do atributo)


def _norma_de_lei(especie: str, numero: int, ano: int) -> _Norma:
    chave = re.sub(r"\s+", "-", especie.lower().replace("ó", "o"))
    return _Norma(
        f"{chave}-{numero}-{ano}",
        f"{_ESPECIES[chave]} {_milhar(numero)}/{ano}",
        {"especie": chave, "numero": numero, "ano": ano},
        (chave, numero, ano),
    )


def _token_de_lei(achado: re.Match[str]) -> _Token | None:
    numero = int(achado["num"].replace(".", ""))
    ano = int(achado["ano"])
    if numero < 1 or not _ANO_MIN <= ano <= _ANO_MAX:
        return None
    norma = _norma_de_lei(achado["esp"], numero, ano)
    return _Token(achado.start(), achado.end(), norma)


def _norma_de_sigla(sigla: SiglaNorma) -> _Norma:
    """O nó da sigla é o do ato numerado; só a CF/88 (sem número) tem título fixo."""
    if sigla.lei is not None:
        return _norma_de_lei(*sigla.lei)
    ano = int(sigla.id_base.rsplit("-", 1)[1])
    atributos: dict[str, str | int | tuple[str, ...]] = {
        "especie": sigla.id_base.rsplit("-", 1)[0],
        "ano": ano,
    }
    return _Norma(sigla.id_base, sigla.titulo_fixo or sigla.id_base, atributos, None)


def _token_de_sigla(achado: re.Match[str]) -> _Token:
    sigla: SiglaNorma = SIGLAS[achado["sigla"]]
    return _Token(achado.start(), achado.end(), _norma_de_sigla(sigla))


def _dispositivo(achado: re.Match[str]) -> _Dispositivo | None:
    artigo = achado["art"].replace(".", "")
    if achado["letra"]:
        artigo += "-" + achado["letra"].lower()
    titulo = f"art. {_ordinal(int(achado['art'].replace('.', '')))}"
    if achado["letra"]:
        titulo += "-" + achado["letra"]
    niveis: list[tuple[str, str, str]] = []
    if achado["caput"]:
        niveis.append(("caput", "caput", "caput"))
    for grupo in ("par", "par2"):
        if achado[grupo]:
            numero = int(achado[grupo])
            niveis.append((f"paragrafo-{numero}", f"§ {_ordinal(numero)}", f"§ {numero}"))
    if achado["inc"]:
        valor = _romano(achado["inc"])
        if valor is None:
            return None
        romano = _para_romano(valor)
        niveis.append((f"inciso-{valor}", f"inciso {romano}", f"inciso {romano}"))
    if len(niveis) > 1:
        return None
    return _Dispositivo(achado.start(), achado.end(), artigo, titulo, niveis[0] if niveis else None)


@dataclass(frozen=True, slots=True)
class _Citacao:
    inicio: int
    fim: int
    norma: _Norma
    dispositivo: _Dispositivo | None


def _citacoes(texto: str) -> list[_Citacao]:
    leis = [t for a in _LEI.finditer(texto) if (t := _token_de_lei(a)) is not None]
    siglas = [_token_de_sigla(a) for a in _SIGLA.finditer(texto)]
    normas_por_inicio = {t.inicio: t for t in (*leis, *siglas)}
    dispositivos = [d for a in _DISP.finditer(texto) if (d := _dispositivo(a)) is not None]
    por_inicio = {d.inicio: i for i, d in enumerate(dispositivos)}

    # dispositivo → norma que vem logo depois (de trás para a frente, para encadear)
    destino: list[_Token | None] = [None] * len(dispositivos)
    for i in range(len(dispositivos) - 1, -1, -1):
        fim = dispositivos[i].fim
        liga = _CONECTOR.match(texto, fim)
        token = normas_por_inicio.get(liga.end()) if liga else None
        if token is None and (encadeia := _ENCADEIA.match(texto, fim)):
            proximo = por_inicio.get(encadeia.end())
            token = destino[proximo] if proximo is not None else None
        destino[i] = token

    achadas: list[_Citacao] = []
    usados: set[int] = set()  # início dos tokens de norma já consumidos
    ocupados: set[int] = set()  # índice dos dispositivos já consumidos
    for i, (disp, token) in enumerate(zip(dispositivos, destino, strict=True)):
        if token is not None:
            achadas.append(_Citacao(disp.inicio, token.fim, token.norma, disp))
            usados.add(token.inicio)
            ocupados.add(i)

    for lei in leis:  # "Lei 12.846/2013, art. 5º"
        virgula = _VIRGULA.match(texto, lei.fim)
        j = por_inicio.get(virgula.end()) if virgula else None
        if j is not None and j not in ocupados and lei.inicio not in usados:
            achadas.append(_Citacao(lei.inicio, dispositivos[j].fim, lei.norma, dispositivos[j]))
            usados.add(lei.inicio)
            ocupados.add(j)

    por_inicio_lei = {t.inicio: t for t in leis}
    entre_parenteses: set[int] = set()
    for sigla in siglas:  # "LGPD (Lei 13.709/2018)": a citação é a sigla
        abre = _ABRE_APOSTO.match(texto, sigla.fim)
        aposto = por_inicio_lei.get(abre.end()) if abre else None
        if aposto is None or not texto.startswith(")", aposto.fim):
            continue
        entre_parenteses.add(aposto.inicio)
        if sigla.norma.lei == aposto.norma.lei and sigla.inicio not in usados:
            achadas.append(_Citacao(sigla.inicio, sigla.fim, aposto.norma, None))
    for lei in leis:
        if _entre_parenteses(texto, lei):
            entre_parenteses.add(lei.inicio)
    for lei in leis:  # lei solta, fora de dispositivo e fora de parênteses
        if lei.inicio not in usados and lei.inicio not in entre_parenteses:
            achadas.append(_Citacao(lei.inicio, lei.fim, lei.norma, None))
    achadas.sort(key=lambda c: (c.inicio, c.fim))
    return achadas


def normas_citadas(texto: str) -> Counter[str]:
    """Quantas vezes cada norma é citada no texto, pelo ``id_base`` (``lei-8078-1990``).

    Mesmas regras da extração do grafo (sigla sozinha não conta); usado para decidir o
    assunto de um documento na ingestão (gate J).
    """
    return Counter(c.norma.id_base for c in _citacoes(texto))


def _entre_parenteses(texto: str, token: _Token) -> bool:
    antes = token.inicio - 1
    if antes >= 0 and texto[antes] == " ":
        antes -= 1
    return antes >= 0 and texto[antes] == "(" and texto.startswith(")", token.fim)


class RegraNormas:
    """``cita``: trecho → norma; ``parte_de``: artigo → norma. Sem estado entre notas."""

    __slots__ = ("_limites",)

    nome: str = "normas"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def _no(
        self, id_no: str, titulo: str, atributos: Mapping[str, str | int | tuple[str, ...]]
    ) -> No:
        return No(
            id_no, TipoNo.NORMA, cortar(titulo, self._limites.max_titulo), None, None, atributos
        )

    def extrair(self, nota: NotaLida) -> Extracao:
        ids = ids_dos_trechos(nota)
        ordem = ordem_dos_trechos(nota)
        achadas: list[tuple[tuple[Aresta, ...], tuple[No, ...]]] = []
        for trecho in sorted(nota.trechos, key=lambda t: ordem[t.ancora]):
            for citacao in _citacoes(trecho.texto):
                achadas.append(self._montar(nota, ids[trecho.ancora], citacao))
        mantidas, avisos = limitar(self.nome, achadas, self._limites.max_ocorrencias)
        nos: dict[str, No] = {}
        for _, nos_da_citacao in mantidas:
            for no in nos_da_citacao:
                nos.setdefault(no.id, no)
        arestas = tuple(a for da_citacao, _ in mantidas for a in da_citacao)
        return Extracao(tuple(nos.values()), arestas, avisos)

    def _montar(
        self, nota: NotaLida, trecho: str, citacao: _Citacao
    ) -> tuple[tuple[Aresta, ...], tuple[No, ...]]:
        norma, disp = citacao.norma, citacao.dispositivo
        id_norma = f"norma-{norma.id_base}"
        # nós do mais geral ao mais específico: norma, artigo, parágrafo/inciso/caput
        cadeia = [self._no(id_norma, norma.titulo, norma.atributos)]
        if disp is not None:
            id_artigo = f"{id_norma}-art-{disp.artigo}"
            atributos = {**norma.atributos, "artigo": disp.artigo}
            titulo = f"{norma.titulo}, {disp.titulo_artigo}"
            cadeia.append(self._no(id_artigo, titulo, atributos))
            if disp.sub is not None:
                sufixo, rotulo, valor = disp.sub
                atributos = {**atributos, "dispositivo": valor}
                cadeia.append(self._no(f"{id_artigo}-{sufixo}", f"{titulo}, {rotulo}", atributos))

        arestas = [
            Aresta(
                trecho,
                cadeia[-1].id,
                TipoAresta.CITA,
                evidencia(nota, trecho, citacao.inicio, citacao.fim, self.nome, self.versao),
            )
        ]
        for filho, pai in zip(reversed(cadeia[1:]), reversed(cadeia[:-1]), strict=True):
            arestas.append(
                Aresta(
                    filho.id,
                    pai.id,
                    TipoAresta.PARTE_DE,
                    evidencia(nota, trecho, citacao.inicio, citacao.fim, self.nome, self.versao),
                )
            )
        return tuple(arestas), tuple(cadeia)
