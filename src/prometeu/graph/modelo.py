"""Tipos do parser de nota e do grafo (arquitetura, seções 3.2 e 3.3).

Tudo é imutável (``frozen``, ``slots``) e a ``NotaLida`` confere, ao ser criada, as
invariantes de que o resto do grafo depende: âncoras únicas, seções existentes e todo
``Link`` dentro do texto do trecho de origem (``0 <= inicio < fim <= len(texto)``).
Violar uma invariante é bug de quem construiu o objeto, não aviso: levanta ``ValueError``
com mensagem fixa, que nunca cita o texto da nota.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite
from types import MappingProxyType

from prometeu.document.contracts import Diagnostic
from prometeu.graph import limites

BLOCOS = frozenset({"paragrafo", "tabela", "item", "titulo"})
FORMAS = frozenset({"wikilink", "markdown", "embed"})
_NIVEL_MAXIMO = 6
_MENOR_TITULO = 2  # cabe ao menos um caractere e a reticência


class Origem(StrEnum):
    PROMETEU = "prometeu"  # nota de documento gerada (prometeu/documentos/)
    ENTIDADE = "entidade"  # nota de entidade gerada pelo indexador
    USUARIO = "usuario"  # qualquer outra nota .md do vault


@dataclass(frozen=True, slots=True)
class LimitesIndice:
    """Tetos determinísticos por nota (arquitetura 3.2). Exceder um deles nunca é silencioso."""

    max_nota_bytes: int = limites.MAX_NOTA_BYTES
    max_trechos: int = limites.MAX_TRECHOS
    max_links: int = limites.MAX_LINKS
    max_ocorrencias: int = limites.MAX_OCORRENCIAS
    max_titulo: int = limites.MAX_TITULO
    max_trecho_fts: int = limites.MAX_TRECHO_FTS
    max_citado_em: int = limites.MAX_CITADO_EM
    orcamento_regras_s: float = limites.ORCAMENTO_REGRAS_S

    def __post_init__(self) -> None:
        valores = (
            self.max_nota_bytes,
            self.max_trechos,
            self.max_links,
            self.max_ocorrencias,
            self.max_titulo,
            self.max_trecho_fts,
            self.max_citado_em,
            self.orcamento_regras_s,
        )
        if not all(isfinite(v) and v > 0 for v in valores):
            raise ValueError("Todos os limites devem ser positivos e finitos.")
        if self.max_titulo < _MENOR_TITULO:
            raise ValueError("Os limites exigem max_titulo >= 2 (um caractere e a reticência).")


@dataclass(frozen=True, slots=True)
class Secao:
    id: str  # local à nota: "s-0001"
    nivel: int  # 1 a 6
    titulo: str
    pai: str | None  # id da seção que contém esta, ou None

    def __post_init__(self) -> None:
        if not 1 <= self.nivel <= _NIVEL_MAXIMO:
            raise ValueError("O nível da seção deve estar entre 1 e 6.")


@dataclass(frozen=True, slots=True)
class Trecho:
    ancora: str  # "p-0001" (da nota) ou "b-0007" (sintética, P3)
    bloco: str  # "paragrafo" | "tabela" | "item" | "titulo"
    texto: str  # texto plano: sem sintaxe e sem escape Markdown
    secao: str | None  # id local da seção ("s-0003")
    linha: int  # 1-based; só para diagnóstico

    def __post_init__(self) -> None:
        if self.bloco not in BLOCOS:
            raise ValueError("Tipo de bloco desconhecido no trecho.")
        if self.linha < 1:
            raise ValueError("A linha do trecho começa em 1.")


@dataclass(frozen=True, slots=True)
class Link:
    alvo: str  # como escrito, sem "|apelido"; nunca resolvido aqui
    ancora_alvo: str | None
    trecho: str  # âncora do trecho de origem
    inicio: int  # posição em code points dentro de Trecho.texto
    fim: int
    forma: str  # "wikilink" | "markdown" | "embed"

    def __post_init__(self) -> None:
        if self.forma not in FORMAS:
            raise ValueError("Forma de link desconhecida.")
        if not 0 <= self.inicio < self.fim:
            raise ValueError("Intervalo de link inválido: exige 0 <= inicio < fim.")


def _congelar(valor: object) -> object:
    if isinstance(valor, Mapping):
        return MappingProxyType({chave: _congelar(item) for chave, item in valor.items()})
    if isinstance(valor, (list, tuple)):
        return tuple(_congelar(item) for item in valor)
    return valor


@dataclass(frozen=True, slots=True)
class NotaLida:
    caminho: str  # relativo ao vault, "/", NFC
    sha256: str
    id: str  # id do nó documento (arquitetura 4.2)
    origem: Origem
    titulo: str
    frontmatter: Mapping[str, object] = field(hash=False)  # só chaves conhecidas e validadas
    tags: tuple[str, ...]
    secoes: tuple[Secao, ...]
    trechos: tuple[Trecho, ...]
    links: tuple[Link, ...]
    diagnosticos: tuple[Diagnostic, ...]

    def __post_init__(self) -> None:
        congelado = _congelar(self.frontmatter)
        assert isinstance(congelado, Mapping)
        object.__setattr__(self, "frontmatter", congelado)
        secoes = {secao.id for secao in self.secoes}
        if len(secoes) != len(self.secoes):
            raise ValueError("Id de seção repetido na nota.")
        if any(secao.pai is not None and secao.pai not in secoes for secao in self.secoes):
            raise ValueError("Seção pai inexistente na nota.")
        textos = {trecho.ancora: trecho.texto for trecho in self.trechos}
        if len(textos) != len(self.trechos):
            raise ValueError("Âncora de trecho repetida na nota.")
        if any(trecho.secao is not None and trecho.secao not in secoes for trecho in self.trechos):
            raise ValueError("Trecho aponta para seção inexistente.")
        for link in self.links:
            texto = textos.get(link.trecho)
            if texto is None:
                raise ValueError("Link aponta para trecho inexistente.")
            if link.fim > len(texto):
                raise ValueError("Link fora do texto do trecho: exige fim <= len(texto).")


# --- grafo (arquitetura 3.3) -------------------------------------------------------------------


class TipoNo(StrEnum):
    """Os 10 tipos de nó da ontologia (design, seção 7)."""

    DOCUMENTO = "documento"
    SECAO = "secao"
    TRECHO = "trecho"
    NORMA = "norma"
    JULGADO = "julgado"
    ORGAO = "orgao"
    OBRA = "obra"
    PESSOA = "pessoa"
    TAG = "tag"
    URL = "url"


class TipoAresta(StrEnum):
    """Os 10 tipos de aresta da ontologia (design, seção 7)."""

    CONTEM = "contem"
    CITA = "cita"
    PARTE_DE = "parte_de"
    LINKA = "linka"
    MENCIONA = "menciona"
    AUTOR_DE = "autor_de"
    MARCADO_COM = "marcado_com"
    JULGADO_POR = "julgado_por"
    EMITIDA_POR = "emitida_por"
    EXEMPLAR_DE = "exemplar_de"


@dataclass(frozen=True, slots=True)
class Evidencia:
    arquivo: str  # caminho relativo
    trecho: str  # id do nó trecho (ou "<doc>#@autores" para frontmatter)
    inicio: int  # code points dentro do texto plano do trecho
    fim: int
    regra: str
    regra_versao: int
    prometeu_versao: str

    def __post_init__(self) -> None:
        if not 0 <= self.inicio < self.fim:
            raise ValueError("Intervalo de evidência inválido: exige 0 <= inicio < fim.")


@dataclass(frozen=True, slots=True)
class No:
    id: str
    tipo: TipoNo
    titulo: str  # para entidades: derivado da chave canônica, nunca do texto
    arquivo: str | None  # None para entidade compartilhada
    ancora: str | None
    atributos: Mapping[str, str | int | tuple[str, ...]] = field(hash=False)

    def __post_init__(self) -> None:
        congelado = _congelar(self.atributos)
        assert isinstance(congelado, Mapping)
        object.__setattr__(self, "atributos", congelado)


@dataclass(frozen=True, slots=True)
class Aresta:
    """Uma OCORRÊNCIA: um fato rastreável, com a evidência completa."""

    origem: str
    destino: str
    tipo: TipoAresta
    evidencia: Evidencia


@dataclass(frozen=True, slots=True)
class Sinapse:
    """AGREGADO derivado das ocorrências (P1): o peso é ``ocorrencias``."""

    origem: str
    destino: str
    tipo: TipoAresta
    ocorrencias: int
    documentos: int  # notas distintas que sustentam a sinapse

    def __post_init__(self) -> None:
        if self.ocorrencias < 1 or self.documentos < 1:
            raise ValueError("Uma sinapse tem ocorrências e documentos positivos.")
