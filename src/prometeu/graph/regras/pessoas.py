"""Regra de pessoas: ``autor_de`` do frontmatter (``autores``) e das referências; sem fusão.

Puro: sem E/S, sem rede e sem estado entre notas. ``autores`` continua texto no frontmatter
(decisão Q4): a regra só lê, nunca reescreve.

**Homônimos (decisão Q2).** Pessoas só se fundem com obra ou ISBN em comum; sem isso, uma
pessoa por documento. Como a regra é pura e vê uma nota por vez, ela **nunca funde entre
documentos**: o id é ``pessoa-<slug>-<8 hex>`` com o hex do SHA-256 de
``<id do documento>\\n<chave do nome>``, então "Maria Souza" em dois documentos são duas
pessoas, e "M. Souza" (abreviado) nunca é "Maria Souza" (a chave é o nome normalizado, sem
expandir iniciais). A fusão por evidência fica possível depois (G10/G11) **sem mudar o id**:
o nó leva em ``atributos`` a ``chave`` do nome e o ``documento``, e a evidência de obra em
comum é a própria aresta ``autor_de`` pessoa → ``obra-isbn-<13 dígitos>`` (id estável da
arquitetura 4.2). Duas pessoas com a mesma chave que apontem para a mesma obra podem ser
tratadas como uma só pelo indexador (agrupando por ``chave`` e obra), sem regravar nenhum id.

Decisões onde a arquitetura não fixa (na dúvida, não liga):

* **Frontmatter** (só notas PROMETEU; nota do usuário tem ``NotaLida.frontmatter`` vazio):
  cada entrada de ``autores`` (lista ou texto) pode levar vários nomes separados por ``;``.
  Aresta ``autor_de`` pessoa → documento. A evidência usa o pseudotrecho ``<doc>#@autores``,
  cujo texto é as entradas juntas por ``\\n``; ``inicio``/``fim`` cobrem o nome nesse texto.
* **O que é nome de pessoa**: 2 a ~200 caracteres, pelo menos duas palavras só de letras
  (apóstrofo, hífen e ponto de inicial permitidos), sem dígito, controle, ``@``, ``/``,
  colchete ou ``&``, e sobrenome (última palavra) com 2+ letras. Fora: ``[[link]]``, palavra
  só, ``et al.``, ``e``/``and`` entre nomes (a entrada é ambígua, mesmo que "Silva e Souza"
  seja um sobrenome), ``Nome, Nome`` (ambíguo; só ``Sobrenome, Nome`` com o sobrenome numa
  palavra ou com partícula ``da``, ``de``...), e uma lista curta de palavras que indicam
  ferramenta ou órgão (``Microsoft``, ``Word``, ``Presidência``...). É mais conservadora do
  que completa: nome que cai nessas regras fica de fora.
* **Referências**: só trechos (parágrafo ou item) em seção cujo título, ou o de um ancestral,
  é ``Referências``, ``Referências Bibliográficas``, ``Bibliografia`` ou ``Obras Citadas``
  (sem distinguir caixa e acento), e só quando o trecho tem **exatamente um ISBN válido**
  (ISBN-10 ou ISBN-13 com dígito verificador) e começa com autores ABNT
  (``SOBRENOME, Nome; SOBRENOME, N. N. Título``). Cada autor vira ``autor_de`` pessoa →
  ``obra-isbn-<13>`` (ISBN-10 convertido). Referência sem ISBN não liga: o id de obra sem
  ISBN depende da chave ABNT da regra de obras, e ligar o autor ao documento seria dizer que
  ele escreveu o documento. A evidência cobre o nome do autor no trecho.
* O nó ``obra`` **não** sai daqui (é da regra de obras); a aresta guarda só o id estável.
* Pessoa repetida na nota é um nó só; a aresta repetida no mesmo trecho conta uma vez, e
  ocorrências em trechos diferentes ficam todas (P1: a agregação é do indexador).

As expressões são lineares (classes repetidas limitadas, sem quantificador aninhado) e a
leitura de autores olha no máximo as primeiras 80 palavras do trecho.
"""

import hashlib
import re
import unicodedata
from collections.abc import Callable, Mapping
from itertools import islice

from prometeu.graph.modelo import (
    Aresta,
    LimitesIndice,
    No,
    NotaLida,
    Origem,
    Secao,
    TipoAresta,
    TipoNo,
)
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import cortar, evidencia, id_do_trecho, limitar, nfc

_MAX_NOME = 200
_MAX_SLUG = 64
_MAX_PALAVRAS = 80
_MAX_SOBRENOME = 4
_MAX_PRENOMES = 6
_PALAVRA = re.compile(r"[^\W\d_](?:[^\W\d_]|['’\-])*")
_NAO_PALAVRA = re.compile(r"\S+")
_FORA_DO_SLUG = re.compile(r"[^a-z0-9]+")
_ISBN = re.compile(r"ISBN(?:-1[03])?:?\s?([0-9][0-9\-]{8,16}[0-9Xx])(?![0-9A-Za-z])", re.IGNORECASE)
_PARTICULAS = frozenset({"da", "das", "de", "di", "do", "dos", "del", "van", "von"})
_NAO_PESSOA = frozenset(
    {
        "microsoft", "word", "adobe", "acrobat", "libreoffice", "openoffice", "admin",
        "administrador", "user", "usuario", "unknown", "desconhecido", "anonimo",
        "anonymous", "autor", "author", "editora", "editor", "universidade", "faculdade",
        "ministerio", "tribunal", "presidencia", "congresso", "camara", "senado",
        "secretaria", "conselho", "governo", "brasil", "republica", "federal", "nacional",
        "instituto", "departamento", "empresa", "ltda",
    }
)  # fmt: skip
_Somar = Callable[[No, str, str, int, int], None]
_SECOES_DE_REFERENCIAS = frozenset(
    {"referencias", "referencias bibliograficas", "bibliografia", "obras citadas"}
)


def _sem_marcas(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _tem_controle(texto: str) -> bool:
    return any(unicodedata.category(c)[0] == "C" for c in texto)


def _sobrenome_primeiro(texto: str) -> str | None:
    """``Souza, Maria`` → ``Maria Souza``; sem vírgula, devolve o texto; ambíguo, ``None``."""
    if "," not in texto:
        return texto
    partes = texto.split(",")
    if len(partes) != 2:  # noqa: PLR2004
        return None
    sobrenome, prenome = partes[0].strip(), partes[1].strip()
    palavras = sobrenome.split()
    if not palavras or not prenome:
        return None
    if len(palavras) > 1 and not any(p.lower() in _PARTICULAS for p in palavras):
        return None  # "Maria Souza, João Lima": duas pessoas, não "Sobrenome, Nome"
    return f"{prenome} {sobrenome}"


def _normalizar_nome(bruto: str) -> tuple[str, str] | None:
    """``(título, chave)`` do nome, ou ``None`` se não é com segurança nome de pessoa."""
    texto = nfc(bruto).strip()
    if not texto or len(texto) > _MAX_NOME or _tem_controle(texto):
        return None
    texto = _sobrenome_primeiro(texto) or ""
    palavras = texto.split()
    if len(palavras) < 2:  # noqa: PLR2004
        return None
    miolo: list[str] = []
    for palavra in palavras:
        nucleo = palavra[:-1] if palavra.endswith(".") else palavra
        if not _PALAVRA.fullmatch(nucleo):
            return None
        chave = _sem_marcas(nucleo).casefold()
        if chave in _NAO_PESSOA or chave in {"e", "and", "et"}:
            return None
        miolo.append(nucleo)
    if len(miolo[-1]) < 2 or miolo[-1].casefold() == "al":  # noqa: PLR2004
        return None
    titulo = " ".join(
        _titulo_da_palavra(p, i, o) for i, (p, o) in enumerate(zip(miolo, palavras, strict=True))
    )
    chave_nome = " ".join(_sem_marcas(p).casefold() for p in miolo)
    return titulo, chave_nome


def _titulo_da_palavra(nucleo: str, posicao: int, original: str) -> str:
    ponto = "." if original.endswith(".") else ""
    if len(nucleo) > 1 and nucleo.isupper():
        minuscula = nucleo.lower()
        return (minuscula if minuscula in _PARTICULAS and posicao > 0 else nucleo.title()) + ponto
    return nucleo + ponto


def id_da_pessoa(documento: str, chave: str, titulo: str) -> str:
    """Id estável do nó ``pessoa`` (arquitetura 4.2, Q2): leva o documento, nunca funde nomes."""
    slug = _FORA_DO_SLUG.sub("-", _sem_marcas(chave).lower()).strip("-")[:_MAX_SLUG].strip("-")
    resumo = hashlib.sha256(f"{documento}\n{chave}".encode("utf-8", "backslashreplace"))
    return f"pessoa-{slug or 'x'}-{resumo.hexdigest()[:8]}"


# --- ISBN (só o necessário para o id da obra; a regra de obras tem a sua leitura) -----------


def _isbn13(candidato: str) -> str | None:
    digitos = candidato.replace("-", "").upper()
    if len(digitos) == 13 and digitos.isdigit():  # noqa: PLR2004
        soma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digitos))
        return digitos if soma % 10 == 0 else None
    if len(digitos) == 10 and digitos[:9].isdigit() and (digitos[9].isdigit() or digitos[9] == "X"):  # noqa: PLR2004
        valores = [int(d) for d in digitos[:9]] + [10 if digitos[9] == "X" else int(digitos[9])]
        if sum((10 - i) * v for i, v in enumerate(valores)) % 11 != 0:
            return None
        base = "978" + digitos[:9]
        soma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(base))
        return base + str((10 - soma % 10) % 10)
    return None


def _isbn_unico(texto: str) -> str | None:
    """O único ISBN válido (em 13 dígitos) do trecho; zero ou mais de um: ``None``."""
    achados = {isbn for m in _ISBN.finditer(texto) if (isbn := _isbn13(m.group(1)))}
    return next(iter(achados)) if len(achados) == 1 else None


# --- autores ABNT ----------------------------------------------------------------------------


def _palavra_de_prenome(nucleo: str) -> bool:
    return bool(_PALAVRA.fullmatch(nucleo)) and (nucleo[0].isupper() or nucleo in _PARTICULAS)


def _autores_abnt(texto: str) -> list[tuple[str, int, int]]:
    """``(nome "Prenome Sobrenome", início, fim)`` dos autores no começo da referência."""
    palavras = [
        (m.group(), m.start(), m.end()) for m in islice(_NAO_PALAVRA.finditer(texto), _MAX_PALAVRAS)
    ]
    autores: list[tuple[str, int, int]] = []
    i = 0
    while i < len(palavras):
        sobrenome: list[str] = []
        j, fechou = i, False
        while j < len(palavras) and len(sobrenome) < _MAX_SOBRENOME:
            palavra = palavras[j][0]
            nucleo = palavra[:-1] if palavra.endswith(",") else palavra
            if not (_PALAVRA.fullmatch(nucleo) and nucleo.isupper()):
                return autores
            sobrenome.append(nucleo)
            j += 1
            if palavra.endswith(","):
                fechou = True
                break
        if not fechou:
            return autores
        prenomes: list[str] = []
        k, fim, depois_de_inicial, encerrou = j, palavras[j - 1][2], False, ""
        while k < len(palavras) and len(prenomes) < _MAX_PRENOMES:
            palavra, _, fim_palavra = palavras[k]
            separador = palavra.endswith(";")
            bruto = palavra[:-1] if separador else palavra
            ponto = bruto.endswith(".")
            nucleo = bruto[:-1] if ponto else bruto
            inicial = len(nucleo) == 1  # noqa: PLR2004
            if not _palavra_de_prenome(nucleo) or (inicial and not ponto):
                break
            if depois_de_inicial and not inicial:
                break
            prenomes.append(nucleo + ("." if inicial else ""))
            fim = fim_palavra - (1 if separador else 0) - (1 if ponto and not inicial else 0)
            k += 1
            depois_de_inicial = depois_de_inicial or inicial
            if separador:
                encerrou = "sep"
                break
            if ponto and not inicial:
                encerrou = "fim"
                break
        if not prenomes or not (encerrou or depois_de_inicial):
            return autores
        autores.append((" ".join([*prenomes, *sobrenome]), palavras[i][1], fim))
        if encerrou != "sep":
            return autores
        i = k
    return autores


# --- seções de referências -------------------------------------------------------------------


def _titulo_de_referencias(titulo: str) -> bool:
    limpo = re.sub(r"[^a-z0-9]+", " ", _sem_marcas(titulo).casefold()).strip()
    return limpo in _SECOES_DE_REFERENCIAS


def _secoes_de_referencias(nota: NotaLida) -> frozenset[str]:
    por_id: Mapping[str, Secao] = {s.id: s for s in nota.secoes}
    dentro: set[str] = set()
    for secao in nota.secoes:
        atual: Secao | None = secao
        passos = 0
        while atual is not None and passos <= len(por_id):
            if _titulo_de_referencias(atual.titulo):
                dentro.add(secao.id)
                break
            atual = por_id.get(atual.pai) if atual.pai else None
            passos += 1
    return frozenset(dentro)


# --- a regra ---------------------------------------------------------------------------------


def _entradas_de_autores(nota: NotaLida) -> list[str]:
    bruto = nota.frontmatter.get("autores")
    if isinstance(bruto, str):
        return [bruto]
    if isinstance(bruto, (list, tuple)):
        return [item for item in bruto if isinstance(item, str)]
    return []


class RegraPessoas:
    """``autor_de``: pessoa → documento (frontmatter) e pessoa → obra (referências com ISBN)."""

    __slots__ = ("_limites",)

    nome: str = "pessoas"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def _no(self, nota: NotaLida, titulo: str, chave: str) -> No:
        return No(
            id_da_pessoa(nota.id, chave, titulo),
            TipoNo.PESSOA,
            cortar(titulo, self._limites.max_titulo),
            None,
            None,
            {"chave": chave, "documento": nota.id},
        )

    def extrair(self, nota: NotaLida) -> Extracao:
        achadas: list[tuple[Aresta, No]] = []
        vistas: set[tuple[str, str, str]] = set()

        def somar(no: No, destino: str, trecho: str, inicio: int, fim: int) -> None:
            chave = (no.id, destino, trecho)
            if chave in vistas or not 0 <= inicio < fim:
                return
            vistas.add(chave)
            ev = evidencia(nota, trecho, inicio, fim, self.nome, self.versao)
            achadas.append((Aresta(no.id, destino, TipoAresta.AUTOR_DE, ev), no))

        self._do_frontmatter(nota, somar)
        if nota.origem is not Origem.ENTIDADE:
            self._das_referencias(nota, somar)
        mantidas, avisos = limitar(self.nome, achadas, self._limites.max_ocorrencias)
        nos = {no.id: no for _, no in mantidas}  # dict mantém a ordem da primeira aparição
        return Extracao(tuple(nos.values()), tuple(aresta for aresta, _ in mantidas), avisos)

    def _do_frontmatter(self, nota: NotaLida, somar: _Somar) -> None:
        entradas = _entradas_de_autores(nota)
        pseudotrecho = f"{nota.id}#@autores"
        base = 0
        for entrada in entradas:
            deslocamento = 0
            for pedaco in entrada.split(";"):
                nome = _normalizar_nome(pedaco)
                if nome is not None:
                    titulo, chave = nome
                    espacos = len(pedaco) - len(pedaco.lstrip())
                    inicio = base + deslocamento + espacos
                    somar(
                        self._no(nota, titulo, chave),
                        nota.id,
                        pseudotrecho,
                        inicio,
                        inicio + len(pedaco.strip()),
                    )
                deslocamento += len(pedaco) + 1
            base += len(entrada) + 1

    def _das_referencias(self, nota: NotaLida, somar: _Somar) -> None:
        secoes = _secoes_de_referencias(nota)
        if not secoes:
            return
        for trecho in nota.trechos:
            if trecho.secao not in secoes or trecho.bloco not in {"paragrafo", "item"}:
                continue
            isbn = _isbn_unico(trecho.texto)
            if isbn is None:
                continue
            for nome_abnt, inicio, fim in _autores_abnt(trecho.texto):
                nome = _normalizar_nome(nome_abnt)
                if nome is None:
                    continue
                titulo, chave = nome
                somar(
                    self._no(nota, titulo, chave),
                    f"obra-isbn-{isbn}",
                    id_do_trecho(nota.id, trecho.ancora),
                    inicio,
                    fim,
                )
