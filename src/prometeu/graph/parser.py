"""Leitor de nota Markdown do grafo (arquitetura, seção 3.2): bytes → ``NotaLida``.

Recebe **bytes já lidos** e nunca abre arquivo, nunca resolve link e nunca acessa rede. O
Markdown do vault é entrada hostil (zona Z2): o leitor é próprio, de uma passada por linha e
sem biblioteca, e toda expressão regular daqui é linear (T19): nenhuma tem quantificador
aninhado, toda classe repetida exclui o delimitador que a fecha e toda repetição é limitada.
Os trechos de código que poderiam ser quadráticos (``[[``/``]]`` sem par, crases, âncoras)
usam busca por posição ou índice de corridas, nunca nova varredura por abertura.

Decisões onde a arquitetura não fixa (revisadas pelo orquestrador):

* **Falha de nota inteira vira ``ExtractionError``** com código estável: ``INDEX_LIMIT``
  (bytes ou trechos acima do teto) e ``INDEX_NOTE_SKIPPED`` (não é UTF-8 nem texto,
  frontmatter ilegível ou fora dos limites, âncora repetida na parte gerada). O indexador
  captura e registra o aviso. Só o que é parcial (links e tags acima do teto) vai em
  ``NotaLida.diagnosticos``, como ``INDEX_LIMIT``.
* **BOM e CRLF** são normalizados (BOM removido, CRLF e CR viram LF) antes de ler; o
  ``sha256`` é dos bytes originais. ``parse_tolerant`` só vê LF.
* **Origem**: ``prometeu: 1`` (inteiro) com ``tipo: documento`` e ``id: doc-<8 hex>`` é
  ``PROMETEU``; com ``tipo`` de entidade (``norma``, ``julgado``, ``orgao``, ``obra``,
  ``pessoa``) e ``id`` começando por ``<tipo>-`` é ``ENTIDADE``. Qualquer outra coisa,
  inclusive id malformado, é ``USUARIO``.
* **Trechos**: cada bloco com texto vira um trecho (título também, bloco ``titulo``). A
  âncora ``p-``/``i-``/``t-`` só vale na parte gerada de ``PROMETEU`` e se a letra confere
  com o bloco; o resto (títulos, notas de rodapé, embeds, seção do usuário, notas do
  usuário) recebe ``b-NNNN`` pela ordem dos blocos sem âncora. Bloco sem texto não é trecho.
  ``^id`` de bloco no fim da linha não faz parte do texto plano. Nota de entidade: só o que
  vem depois da sentinela; sem sentinela, nada.
* **Texto plano**: sem marcas de ênfase, código, HTML inline, referências de nota nem
  escape; entidades numéricas e as cinco nomeadas são decodificadas; quebra de linha dentro
  do bloco fica ``\\n``; célula de tabela separada por ``\\t`` e linha por ``\\n``. O texto
  visível de um link é o apelido (ou o alvo, com ``#âncora``, se não há apelido).
* **Frontmatter**: cabeçalho acima de 64 KiB ou com corrida de mais de 1024 espaços é
  recusado antes de ``parse_tolerant`` (a expressão ``_USER_KEY`` dele é quadrática em
  corridas de espaços). ``NotaLida.frontmatter`` guarda as chaves geradas só para notas
  ``PROMETEU``/``ENTIDADE``; ``tags`` vem de qualquer nota (mais que ``max_links`` é cortado
  com aviso).

Diagnósticos e exceções têm mensagem fixa: só código e contagens, nunca texto da nota.
"""

import hashlib
import re
import unicodedata
from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol, runtime_checkable

from prometeu.document.contracts import Diagnostic, ExportError, ExtractionError, Severity
from prometeu.graph.modelo import LimitesIndice, Link, NotaLida, Origem, Secao, Trecho
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import FORMAT_VERSION, SENTINEL

_LIMIT = "INDEX_LIMIT"
_SKIPPED = "INDEX_NOTE_SKIPPED"

_MAX_FRONTMATTER = 64 * 1024
_CORRIDA_DE_ESPACOS = " " * 1025
_ENTIDADES = frozenset({"norma", "julgado", "orgao", "obra", "pessoa"})
_DOC_ID = re.compile(r"doc-[0-9a-f]{8}")
_ENTIDADE_ID = re.compile(r"[a-z]+-[a-z0-9][a-z0-9-]{0,200}")
_ANCORA_DO_BLOCO = {
    "paragrafo": re.compile(r"p-[0-9]{4,9}"),
    "item": re.compile(r"i-[0-9]{4,9}"),
    "tabela": re.compile(r"t-[0-9]{4,9}"),
}
_TIPO_DO_TRECHO = {
    "titulo": "titulo",
    "paragrafo": "paragrafo",
    "codigo": "paragrafo",
    "item": "item",
    "tabela": "tabela",
    "html": "tabela",
}

# --- blocos -------------------------------------------------------------------------------

_ITEM = re.compile(r"(?:[-+*]|[0-9]{1,9}[.)])(?:[ \t]+|$)")
# Bloco de código com o desenho (JSON) de um canvas; os textos e os links dele vêm fora do bloco.
LINGUAGEM_DO_DESENHO = "excalidraw"
_ITEM_INICIO = frozenset("-+*0123456789")
_TAREFA = re.compile(r"\[[ xX-]\][ \t]+")
_DEFINICAO_DE_NOTA = re.compile(r"\[\^[^\[\]\s]{1,50}\]:[ \t]*")
_CALLOUT = re.compile(r"\[![A-Za-z0-9_-]{1,30}\][+-]?[ \t]*")
_SO_ANCORA = re.compile(r"\^[A-Za-z0-9-]{1,64}")
_TOKEN_ANCORA = re.compile(r"[A-Za-z0-9-]{1,64}")
_PIPE = re.compile(r"(?<!\\)\|")
_SEPARADOR = re.compile(r":?-+:?")


@dataclass(slots=True)
class _Bloco:
    tipo: str  # titulo | paragrafo | item | tabela | html | codigo | desenho
    linha: int  # 1-based, no arquivo
    linhas: list[str]
    nivel: int = 0
    ancora: str | None = None


def _quebra_tematica(t: str) -> bool:
    if t[0] not in "-*_" or len(t) < 3:
        return False
    compacto = t.replace(" ", "").replace("\t", "")
    return len(compacto) >= 3 and not compacto.strip(t[0])


def _fechar_titulo(resto: str) -> str:
    texto = resto.strip(" \t")
    sem_marcas = texto.rstrip("#")
    if sem_marcas != texto and (not sem_marcas or sem_marcas[-1] in " \t"):
        return sem_marcas.rstrip(" \t")
    return texto


class _Escaner:
    """Divide as linhas de um trecho do arquivo em blocos, na ordem, sem olhar para trás.

    A âncora ``^t-NNNN`` da tabela gerada vem **depois** dela (``\\n\\n^t-0001``): a tabela
    espera o próximo bloco antes de ser entregue.
    """

    def __init__(self, *, ancoras: bool) -> None:
        self._ancoras = ancoras
        self._atual: _Bloco | None = None
        self._pendente: _Bloco | None = None
        self._fila: list[_Bloco] = []
        self._cerca: tuple[str, int] | None = None
        self._cerca_bloco: _Bloco | None = None
        self._citacao = False

    def varrer(self, linhas: list[str], inicio: int, fim: int, primeira: int) -> Iterator[_Bloco]:
        for indice in range(inicio, fim):
            self._linha(linhas[indice], primeira + indice)
            if self._fila:
                yield from self._fila
                self._fila.clear()
        if self._cerca_bloco is not None:
            bloco, self._cerca_bloco, self._cerca = self._cerca_bloco, None, None
            self._entregar(bloco)
        self._soltar()
        if self._pendente is not None:
            self._fila.append(self._pendente)
            self._pendente = None
        yield from self._fila
        self._fila.clear()

    # entrega ----------------------------------------------------------------------------

    def _entregar(self, bloco: _Bloco) -> None:
        if bloco.tipo == "desenho":  # coordenadas do canvas não são texto da nota
            return
        if self._pendente is not None:
            self._fila.append(self._pendente)
            self._pendente = None
        if bloco.tipo in ("tabela", "html"):
            self._pendente = bloco
        else:
            self._fila.append(bloco)

    def _soltar(self) -> None:
        bloco, self._atual = self._atual, None
        if bloco is not None:
            self._entregar(bloco)

    def _ancora_solta(self, token: str) -> None:
        pendente, self._pendente = self._pendente, None
        if pendente is not None:
            if (
                self._ancoras
                and pendente.ancora is None
                and _ANCORA_DO_BLOCO["tabela"].fullmatch(token)
            ):
                pendente.ancora = token
            self._fila.append(pendente)

    # linha a linha ----------------------------------------------------------------------

    def _linha(self, bruto: str, numero: int) -> None:
        if self._cerca is not None:
            self._dentro_da_cerca(bruto, numero)
            return
        t = bruto.lstrip(" \t")
        if not t or bruto == SENTINEL:
            self._soltar()
            self._citacao = False
            return
        if self._atual is not None and self._atual.tipo == "html":
            self._atual.linhas.append(t.rstrip())
            return
        citacao = t[0] == ">"
        if citacao:
            t = t.lstrip("> \t")
            if t.startswith("[!"):
                callout = _CALLOUT.match(t)
                if callout is not None:
                    t = t[callout.end() :]
            if not t:
                self._soltar()
                self._citacao = False
                return
        if citacao != self._citacao:
            self._soltar()
        self._citacao = citacao
        c = t[0]
        if c in "`~" and t.startswith(c * 3):
            n = len(t) - len(t.lstrip(c))
            if c == "~" or "`" not in t[n:]:
                self._soltar()
                self._cerca = (c, n)
                tipo = "desenho" if t[n:].strip() == LINGUAGEM_DO_DESENHO else "codigo"
                self._cerca_bloco = _Bloco(tipo, numero, [])
                return
        if c == "#":
            n = len(t) - len(t.lstrip("#"))
            if n <= 6 and (n == len(t) or t[n] in " \t"):
                self._soltar()
                titulo = _fechar_titulo(t[n:])
                if titulo:
                    self._entregar(_Bloco("titulo", numero, [titulo], nivel=n))
                return
        if c in "-*_" and _quebra_tematica(t):
            self._soltar()
            return
        if c == "^" and _SO_ANCORA.fullmatch(t.rstrip()):
            self._soltar()
            self._ancora_solta(t.rstrip()[1:])
            return
        if c == "[" and t.startswith("[^"):
            definicao = _DEFINICAO_DE_NOTA.match(t)
            if definicao is not None:
                self._soltar()
                self._atual = _Bloco("paragrafo", numero, [t[definicao.end() :].rstrip()])
                return
        if c == "|":
            if self._atual is not None and self._atual.tipo == "tabela":
                self._atual.linhas.append(t.rstrip())
            else:
                self._soltar()
                self._atual = _Bloco("tabela", numero, [t.rstrip()])
            return
        if self._atual is not None and self._atual.tipo == "tabela":
            self._soltar()
        if c == "<" and t[:6].lower() == "<table":
            self._soltar()
            self._atual = _Bloco("html", numero, [t.rstrip()])
            return
        if c in _ITEM_INICIO:
            item = _ITEM.match(t)
            if item is not None:
                conteudo = t[item.end() :]
                tarefa = _TAREFA.match(conteudo)
                if tarefa is not None:
                    conteudo = conteudo[tarefa.end() :]
                self._soltar()
                self._atual = _Bloco("item", numero, [conteudo.strip()])
                return
        atual = self._atual
        if atual is not None and atual.tipo in ("paragrafo", "item"):
            atual.linhas.append(t.rstrip())
        else:
            self._soltar()
            self._atual = _Bloco("paragrafo", numero, [t.rstrip()])

    def _dentro_da_cerca(self, bruto: str, numero: int) -> None:
        assert self._cerca is not None and self._cerca_bloco is not None
        simbolo, tamanho = self._cerca
        t = bruto.strip()
        if len(t) >= tamanho and not t.strip(simbolo):
            bloco, self._cerca_bloco, self._cerca = self._cerca_bloco, None, None
            self._entregar(bloco)
        else:
            self._cerca_bloco.linhas.append(bruto)


# --- inline: texto plano e links ---------------------------------------------------------

_ENTIDADE_TEXTO = r"&(?:#[0-9]{1,7}|#[xX][0-9A-Fa-f]{1,6}|[A-Za-z]{2,6});"
_TOKEN = re.compile(
    r"(?P<esc>\\[!-/:-@\[-`{-~])"
    r"|(?P<cod>`+)"
    r"|(?P<nota>\[\^[^\[\]\s]{1,50}\])"
    r"|(?P<col>!?\[+)"
    r"|(?P<enf>\*+|_+|~~+|==+)"
    r"|(?P<tag><[^<>\n]{1,600}>)"
    rf"|(?P<ent>{_ENTIDADE_TEXTO})"
)
_ENTIDADE = re.compile(_ENTIDADE_TEXTO)
_CRASES = re.compile(r"`+")
_WIKI = re.compile(r"\[\[([^\[\]\n]{1,1000})\]\]")
_MARKDOWN = re.compile(
    r"\[((?:[^\[\]\\\n]|\\.){0,1000})\]\("
    r"(?:<([^<>\n]{0,2000})>|([^()\s<>]{0,2000}))"
    r"(?:[ \t]+(?:\"(?:[^\"\\\n]|\\.){0,500}\"|'(?:[^'\\\n]|\\.){0,500}'))?"
    r"[ \t]*\)"
)
_TAG_HTML = re.compile(r"/?([A-Za-z][A-Za-z0-9-]{0,20})(?:[ \t][^<>\n]*)?/?")
_AUTOLINK = re.compile(r"[A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*")
_ESQUEMA = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_TAMANHO = re.compile(r"[0-9]+(?:x[0-9]+)?")
_NOMES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'", "nbsp": " "}
_HTML = re.compile(
    r"<(?P<nome>/?[A-Za-z][A-Za-z0-9-]{0,20})(?P<attrs>(?:[ \t][^<>\n]{0,600})?)/?>"
    rf"|(?P<ent>{_ENTIDADE_TEXTO})"
    r"|(?P<txt>[^<&]+)"
    r"|(?P<outro>[<&])"
)
_HREF = re.compile(r'href\s*=\s*"([^"]{0,2000})"', re.IGNORECASE)
_ESPACOS = re.compile(r"[ \t\n]+")

_LinkBruto = tuple[int, int, str, str | None, str]  # inicio, fim, alvo, âncora, forma


class _Convertido(NamedTuple):
    texto: str
    links: list[_LinkBruto]
    ancora: str | None


def _entidade(token: str) -> str:
    corpo = token[1:-1]
    if corpo[0] != "#":
        return _NOMES.get(corpo, token)
    try:
        codigo = int(corpo[2:], 16) if corpo[1] in "xX" else int(corpo[1:])
    except ValueError:
        return token
    if 0x20 <= codigo <= 0x10FFFF and not 0x7F <= codigo <= 0x9F and not 0xD800 <= codigo <= 0xDFFF:
        return chr(codigo)
    return token


def _separar_destino(destino: str) -> tuple[str, str | None]:
    """Alvo e âncora de um destino de link Markdown; URL com esquema fica inteira."""
    if _ESQUEMA.match(destino):
        return destino, None
    alvo, _, ancora = destino.partition("#")
    return alvo.strip(), ancora.strip() or None


def _corridas(texto: str) -> dict[int, list[int]]:
    """Posição de cada corrida de crases, por tamanho (para achar o fecho de um código)."""
    achadas: dict[int, list[int]] = {}
    for corrida in _CRASES.finditer(texto):
        achadas.setdefault(corrida.end() - corrida.start(), []).append(corrida.start())
    return achadas


class _Texto:
    """Acumula o texto plano de um trecho e as posições dos links dentro dele."""

    __slots__ = ("links", "partes", "tam")

    def __init__(self) -> None:
        self.partes: list[str] = []
        self.tam = 0
        self.links: list[_LinkBruto] = []

    def literal(self, texto: str) -> None:
        if texto:
            self.partes.append(texto)
            self.tam += len(texto)

    def texto(self) -> str:
        return "".join(self.partes)

    def registrar(self, visivel: str, alvo: str, ancora: str | None, forma: str) -> None:
        inicio = self.tam
        self.literal(visivel)
        self.links.append((inicio, self.tam, alvo, ancora, forma))

    def alimentar(self, bruto: str, *, links: bool = True) -> None:
        """Acrescenta uma linha de Markdown em linha; não cruza fim de linha."""
        pos = 0
        corridas: dict[int, list[int]] | None = None
        while (achado := _TOKEN.search(bruto, pos)) is not None:
            inicio, fim = achado.start(), achado.end()
            self.literal(bruto[pos:inicio])
            pos = fim
            tipo = achado.lastgroup
            if tipo == "esc":
                self.literal(bruto[inicio + 1])
            elif tipo == "cod":
                if corridas is None:
                    corridas = _corridas(bruto)
                tamanho = fim - inicio
                posicoes = corridas.get(tamanho, [])
                k = bisect_left(posicoes, fim)
                if k < len(posicoes):
                    self.literal(bruto[fim : posicoes[k]])
                    pos = posicoes[k] + tamanho
                else:
                    self.literal(achado.group())
            elif tipo == "col":
                pos = self._colchetes(bruto, inicio, fim, links=links)
            elif tipo == "enf":
                antes = bruto[inicio - 1] if inicio else " "
                depois = bruto[fim] if fim < len(bruto) else " "
                simbolo = bruto[inicio]
                solto = antes.isspace() and depois.isspace()
                no_meio = simbolo != "*" and antes.isalnum() and depois.isalnum()
                if solto or no_meio:
                    self.literal(achado.group())
            elif tipo == "tag":
                interno = bruto[inicio + 1 : fim - 1]
                html = _TAG_HTML.fullmatch(interno)
                if html is not None:
                    if html.group(1).lower() == "br":
                        self.literal(" ")
                elif _AUTOLINK.fullmatch(interno):
                    self.literal(interno)
                else:
                    self.literal("<")
                    pos = inicio + 1
            elif tipo == "ent":
                self.literal(_entidade(achado.group()))
            # tipo == "nota": referência de nota de rodapé, sem texto
        self.literal(bruto[pos:])

    def _colchetes(self, bruto: str, inicio: int, fim: int, *, links: bool) -> int:
        """Corrida de ``[`` (com ``!`` opcional antes); devolve a posição seguinte."""
        imagem = bruto[inicio] == "!"
        candidato = inicio
        if fim - inicio - imagem > 2:  # só os dois últimos podem abrir um link
            candidato = fim - 2
            self.literal(bruto[inicio:candidato])
            imagem = False
        abre = candidato + imagem
        if links:
            if bruto.startswith("[[", abre):
                wiki = _WIKI.match(bruto, abre)
                if wiki is not None and self._wikilink(wiki.group(1), imagem=imagem):
                    return wiki.end()
            else:
                comum = _MARKDOWN.match(bruto, abre)
                if comum is not None and self._link_markdown(comum, imagem=imagem):
                    return comum.end()
        self.literal(bruto[candidato : abre + 1])
        return abre + 1

    def _wikilink(self, interno: str, *, imagem: bool) -> bool:
        destino, _, apelido = interno.replace("\\|", "|").partition("|")
        alvo, _, ancora_crua = destino.partition("#")
        alvo, ancora, apelido = alvo.strip(), ancora_crua.strip() or None, apelido.strip()
        if not alvo and ancora is None:
            return False
        visivel = destino.strip()
        if apelido and not (imagem and _TAMANHO.fullmatch(apelido)):
            visivel = apelido
        self.registrar(visivel, alvo, ancora, "embed" if imagem else "wikilink")
        return True

    def _link_markdown(self, achado: re.Match[str], *, imagem: bool) -> bool:
        destino = achado.group(2) if achado.group(2) is not None else achado.group(3)
        destino = destino.strip()
        alvo, ancora = _separar_destino(destino)
        if not alvo and ancora is None:
            return False
        interno = _Texto()
        interno.alimentar(achado.group(1), links=False)
        visivel = interno.texto()
        self.registrar(
            visivel if visivel.strip() else destino, alvo, ancora, "embed" if imagem else "markdown"
        )
        return True


def _separar_ancora_de_bloco(linha: str) -> tuple[str, str | None]:
    """``texto ^token`` → ``(texto, token)``; ``^id`` só vale no fim, depois de espaço."""
    corpo = linha.rstrip()
    i = corpo.rfind("^")
    if i < 0 or (i > 0 and corpo[i - 1] not in " \t"):
        return corpo, None
    token = corpo[i + 1 :]
    if not _TOKEN_ANCORA.fullmatch(token):
        return corpo, None
    return corpo[:i].rstrip(), token


def _celulas(linha: str) -> list[str]:
    interno = linha.strip()
    if interno.startswith("|"):
        interno = interno[1:]
    if interno.endswith("|") and not interno.endswith("\\|"):
        interno = interno[:-1]
    return [celula.replace("\\|", "|") for celula in _PIPE.split(interno)]


def _tabela(bloco: _Bloco) -> _Convertido:
    texto = _Texto()
    linhas = 0
    for linha in bloco.linhas:
        celulas = [c.strip() for c in _celulas(linha)]
        cheias = [c for c in celulas if c]
        if not cheias or all(_SEPARADOR.fullmatch(c) for c in cheias):
            continue
        if linhas:
            texto.literal("\n")
        linhas += 1
        for numero, celula in enumerate(cheias):
            if numero:
                texto.literal("\t")
            texto.alimentar(celula)
    return _Convertido(texto.texto(), texto.links, bloco.ancora)


def _tabela_html(bloco: _Bloco) -> _Convertido:
    texto = _Texto()
    em_celula = em_sup = False
    linhas = celulas = 0
    inicio_link = -1
    alvo_link: tuple[str, str | None] | None = None
    for achado in _HTML.finditer("\n".join(bloco.linhas)):
        nome = achado.group("nome")
        if nome is not None:
            nome = nome.lower()
            if nome == "tr":
                if linhas:
                    texto.literal("\n")
                linhas, celulas = linhas + 1, 0
            elif nome in ("td", "th"):
                if celulas:
                    texto.literal("\t")
                celulas, em_celula = celulas + 1, True
            elif nome in ("/td", "/th"):
                em_celula = False
            elif nome == "a" and em_celula:
                href = _HREF.search(achado.group("attrs"))
                if href is not None:
                    destino = _ENTIDADE.sub(lambda m: _entidade(m.group()), href.group(1)).strip()
                    alvo, ancora = _separar_destino(destino)
                    if alvo or ancora is not None:
                        inicio_link, alvo_link = texto.tam, (alvo, ancora)
            elif nome == "/a":
                if alvo_link is not None and texto.tam > inicio_link:
                    texto.links.append((inicio_link, texto.tam, *alvo_link, "markdown"))
                alvo_link = None
            elif nome == "sup":
                em_sup = True
            elif nome == "/sup":
                em_sup = False
            elif nome == "br" and em_celula:
                texto.literal(" ")
        elif em_celula and not em_sup:
            if achado.group("ent") is not None:
                texto.literal(_entidade(achado.group("ent")))
            else:
                texto.literal(_ESPACOS.sub(" ", achado.group()))
    return _Convertido(texto.texto(), texto.links, bloco.ancora)


def _converter(bloco: _Bloco, *, ancoras: bool) -> _Convertido:
    if bloco.tipo == "codigo":
        return _Convertido("\n".join(bloco.linhas).strip("\n"), [], None)
    if bloco.tipo == "tabela":
        return _tabela(bloco)
    if bloco.tipo == "html":
        return _tabela_html(bloco)
    texto = _Texto()
    if bloco.tipo == "titulo":
        texto.alimentar(bloco.linhas[0])
        return _Convertido(texto.texto(), texto.links, None)
    linhas = list(bloco.linhas)
    linhas[-1], token = _separar_ancora_de_bloco(linhas[-1])
    if len(linhas) > 1 and not linhas[-1]:
        linhas.pop()
    for numero, linha in enumerate(linhas):
        if numero:
            texto.literal("\n")
        texto.alimentar(linha)
    ancora = token if ancoras and token and _ANCORA_DO_BLOCO[bloco.tipo].fullmatch(token) else None
    return _Convertido(texto.texto(), texto.links, ancora)


# --- nota ---------------------------------------------------------------------------------


@runtime_checkable
class LeitorNota(Protocol):
    def ler(self, caminho: str, dados: bytes, limites: LimitesIndice) -> NotaLida: ...


def _pular(mensagem: str) -> ExtractionError:
    return ExtractionError(_SKIPPED, mensagem)


def _decodificar(dados: bytes) -> str:
    try:
        texto = dados.decode("utf-8")
    except UnicodeDecodeError:
        raise _pular("A nota não é UTF-8 válido.") from None
    if "\x00" in texto:
        raise _pular("A nota contém byte nulo; não é texto.")
    if texto.startswith("\ufeff"):
        texto = texto[1:]
    if "\r" in texto:
        texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return texto


def _separar_frontmatter(
    texto: str,
) -> tuple[dict[str, Any], tuple[tuple[str, tuple[str, ...]], ...], str, int]:
    """``(chaves geradas, linhas de usuário, corpo, linhas antes do corpo)``."""
    if not texto.startswith("---\n"):
        return {}, (), texto, 0
    fim = texto.find("\n---\n", 3)
    if fim < 0 and texto.endswith("\n---"):
        fim = len(texto) - 4
    if fim < 0:
        raise _pular("Frontmatter sem linha de fechamento.")
    cabecalho = texto[4:fim]
    if len(cabecalho) > _MAX_FRONTMATTER or _CORRIDA_DE_ESPACOS in cabecalho:
        raise _pular("Frontmatter fora dos limites de leitura.")
    try:
        lido = frontmatter.parse_tolerant(texto)
    except ExportError:
        raise _pular("Frontmatter fora do subconjunto aceito.") from None
    return lido.data, lido.user, lido.body, texto.count("\n", 0, len(texto) - len(lido.body))


def _classificar(dados: dict[str, Any]) -> Origem:
    versao, tipo, ident = dados.get("prometeu"), dados.get("tipo"), dados.get("id")
    if type(versao) is not int or versao != FORMAT_VERSION or not isinstance(ident, str):
        return Origem.USUARIO
    if tipo == "documento" and _DOC_ID.fullmatch(ident):
        return Origem.PROMETEU
    if tipo in _ENTIDADES and _ENTIDADE_ID.fullmatch(ident) and ident.startswith(f"{tipo}-"):
        return Origem.ENTIDADE
    return Origem.USUARIO


def _tem_controle(texto: str) -> bool:
    return any(unicodedata.category(c)[0] == "C" for c in texto)


def _ler_tags(
    usuario: tuple[tuple[str, tuple[str, ...]], ...],
    limites: LimitesIndice,
    avisos: list[Diagnostic],
) -> tuple[str, ...]:
    entradas = [linhas for chave, linhas in usuario if chave == "tags"]
    if len(entradas) != 1:
        return ()
    try:
        valor = frontmatter.parse_value(entradas[0], "tags")
    except ExportError:
        return ()
    itens = [valor] if isinstance(valor, str) else valor if isinstance(valor, list) else []
    vistas: dict[str, None] = {}
    for item in itens:
        tag = item.strip().lstrip("#").strip() if isinstance(item, str) else ""
        if tag and len(tag) <= limites.max_titulo and not _tem_controle(tag):
            vistas.setdefault(tag)
    tags = tuple(vistas)
    if len(tags) > limites.max_links:
        mensagem = f"A nota tem {len(tags)} tags; indexadas as primeiras {limites.max_links}."
        avisos.append(
            Diagnostic(_LIMIT, mensagem, Severity.WARNING, count=len(tags) - limites.max_links)
        )
        tags = tags[: limites.max_links]
    return tags


def _cortar(texto: str, maximo: int) -> str:
    return texto if len(texto) <= maximo else texto[: maximo - 1] + "…"


def _nome_sem_extensao(caminho: str) -> str:
    nome = caminho.rsplit("/", 1)[-1]
    return nome[:-3] if nome.lower().endswith(".md") else nome


def _segmentos(
    origem: Origem, linhas: list[str]
) -> list[tuple[int, int, bool]]:  # (início, fim, âncoras valem)
    try:
        corte = linhas.index(SENTINEL)
    except ValueError:
        corte = -1
    if origem is Origem.USUARIO:
        return [(0, len(linhas), False)]
    if origem is Origem.ENTIDADE:
        return [(corte + 1, len(linhas), False)] if corte >= 0 else []
    if corte < 0:
        return [(0, len(linhas), True)]
    return [(0, corte, True), (corte + 1, len(linhas), False)]


class LeitorMarkdown:
    """Implementa o Protocol ``LeitorNota``; sem estado entre notas."""

    __slots__ = ()

    def ler(self, caminho: str, dados: bytes, limites: LimitesIndice) -> NotaLida:
        if len(dados) > limites.max_nota_bytes:
            raise ExtractionError(
                _LIMIT, f"Nota com {len(dados)} bytes; o limite é {limites.max_nota_bytes}."
            )
        chaves, usuario, corpo, antes = _separar_frontmatter(_decodificar(dados))
        origem = _classificar(chaves)
        avisos: list[Diagnostic] = []
        tags = _ler_tags(usuario, limites, avisos)
        secoes, trechos, links, descartados = self._corpo(origem, corpo, antes, limites)
        if descartados:
            total = len(links) + descartados
            mensagem = f"A nota tem {total} links; indexados os primeiros {limites.max_links}."
            avisos.append(Diagnostic(_LIMIT, mensagem, Severity.WARNING, count=descartados))
        titulo = chaves.get("titulo") if origem is not Origem.USUARIO else None
        if not isinstance(titulo, str) or not titulo.strip():
            titulo = _nome_sem_extensao(caminho)
            if origem is not Origem.USUARIO:
                titulo = next((s.titulo for s in secoes if s.nivel == 1), titulo)
        identificador = chaves["id"] if origem is not Origem.USUARIO else _id_do_usuario(caminho)
        return NotaLida(
            caminho=caminho,
            sha256=hashlib.sha256(dados).hexdigest(),
            id=identificador,
            origem=origem,
            titulo=_cortar(titulo.strip(), limites.max_titulo),
            frontmatter=dict(chaves) if origem is not Origem.USUARIO else {},
            tags=tags,
            secoes=tuple(secoes),
            trechos=tuple(trechos),
            links=tuple(links),
            diagnosticos=tuple(avisos),
        )

    @staticmethod
    def _corpo(
        origem: Origem, corpo: str, antes: int, limites: LimitesIndice
    ) -> tuple[list[Secao], list[Trecho], list[Link], int]:
        linhas = corpo.split("\n")
        secoes: list[Secao] = []
        trechos: list[Trecho] = []
        links: list[Link] = []
        pilha: list[tuple[int, str]] = []
        vistas: set[str] = set()
        secao_atual: str | None = None
        sinteticas = descartados = 0
        for inicio, fim, ancoras in _segmentos(origem, linhas):
            for bloco in _Escaner(ancoras=ancoras).varrer(linhas, inicio, fim, antes + 1):
                convertido = _converter(bloco, ancoras=ancoras)
                if not convertido.texto.strip():
                    continue
                if len(trechos) >= limites.max_trechos:
                    raise ExtractionError(
                        _LIMIT, f"Nota com mais de {limites.max_trechos} trechos; não indexada."
                    )
                ancora = convertido.ancora
                if ancora is None:
                    sinteticas += 1
                    ancora = f"b-{sinteticas:04d}"
                elif ancora in vistas:
                    raise _pular("Âncora repetida na parte gerada da nota.")
                vistas.add(ancora)
                if bloco.tipo == "titulo":
                    while pilha and pilha[-1][0] >= bloco.nivel:
                        pilha.pop()
                    secao_atual = f"s-{len(secoes) + 1:04d}"
                    titulo = _cortar(convertido.texto, limites.max_titulo)
                    secoes.append(
                        Secao(secao_atual, bloco.nivel, titulo, pilha[-1][1] if pilha else None)
                    )
                    pilha.append((bloco.nivel, secao_atual))
                trechos.append(
                    Trecho(
                        ancora,
                        _TIPO_DO_TRECHO[bloco.tipo],
                        convertido.texto,
                        secao_atual,
                        bloco.linha,
                    )
                )
                for ini, fim_link, alvo, ancora_alvo, forma in convertido.links:
                    if len(links) < limites.max_links:
                        links.append(Link(alvo, ancora_alvo, ancora, ini, fim_link, forma))
                    else:
                        descartados += 1
        return secoes, trechos, links, descartados


def _id_do_usuario(caminho: str) -> str:
    normalizado = unicodedata.normalize("NFC", caminho).encode("utf-8", "backslashreplace")
    return "nota-" + hashlib.sha256(normalizado).hexdigest()[:16]
