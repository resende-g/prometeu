"""Editor da interface: abrir, criar e salvar notas de texto e canvas em ``prometeu/notas/``.

O disco fica em ``vault/escritas.py``; aqui se traduz entre a nota e o que o editor mostra: título
(o nome do arquivo), pasta, tags, propriedades de uma linha e o corpo em Markdown.

* O corpo é gravado como veio. O servidor não interpreta Markdown nem HTML.
* O cabeçalho é refeito chave a chave: a que não mudou volta byte a byte, na mesma ordem; a que o
  editor não sabe mostrar (listas, mapas, comentários) é ``mantida`` e nunca é apagada.
* Trocar o título ou a pasta atualiza os links ``[[...]]`` das outras notas de ``prometeu/notas/``.
  As demais notas do vault nunca são alteradas.
"""

import json
import re
import threading
import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from prometeu.document.contracts import (
    ExportError,
    ExtractionError,
    GraphIndexError,
    InputError,
    VaultConflictError,
)
from prometeu.graph.consultas import ConsultasGrafo
from prometeu.graph.indexer import _chave_do_caminho, _normalizar_alvo, _sufixos
from prometeu.graph.modelo import LimitesIndice
from prometeu.graph.parser import _decodificar, _id_do_usuario, _separar_frontmatter
from prometeu.markdown import frontmatter
from prometeu.vault.escritas import NotaSalva, NotasEscritas
from prometeu.web.middleware import ErroWeb

__all__ = ["MAX_CORPO_BYTES", "Editor"]

MAX_NOTA_BYTES: Final = LimitesIndice().max_nota_bytes
MAX_CORPO_BYTES: Final = 2 * MAX_NOTA_BYTES + 64 * 1024  # o JSON escapa aspas e quebras de linha
_MAX_TAGS: Final = 50
_MAX_PROPRIEDADES: Final = 40
_MAX_VALOR: Final = 1000
_MAX_NOME: Final = 60
_MAX_SUGESTOES: Final = 20

_NOME: Final = re.compile(r"[^\W\d_](?:[\w -]*\w)?")
_TAG: Final = re.compile(r"(?=[\w/-]*[^\W\d_])[\w/-]{1,60}")
_CRUA: Final = re.compile(r"[^\s\[\]{}&*!|>'\"%@`#,?:-][^#]*")
_DATA: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NUMERO: Final = re.compile(r"0|-?[1-9][0-9]{0,17}")
_RESERVADAS: Final = frozenset(
    {
        "prometeu",
        "id",
        "titulo",
        "conversor",
        "ingerido_em",
        "gerado_sha256",
        "tags",
        "canvas",
        "acetes",
    }
)
_LINK: Final = re.compile(r"\[\[([^\[\]|#^\n]{1,400})(?=[\]|#^])")
_CERCA: Final = re.compile(r" {0,3}(`{3,}|~{3,})[ \t]*([^`\n]*)$")
_SEM_LINK: Final = frozenset("[]|#^")

Entrada = tuple[str, tuple[str, ...]]


def _invalido(mensagem: str = "Requisição inválida.") -> ErroWeb:
    return ErroWeb(400, "WEB_REQUEST_INVALID", mensagem)


@dataclass(frozen=True, slots=True)
class _Pedido:
    caminho: str | None
    versao: str
    titulo: str
    pasta: str
    tags: tuple[str, ...]
    propriedades: tuple[tuple[str, str], ...]
    texto: str
    canvas: bool
    forcar: bool


# --- entrada -----------------------------------------------------------------------------------


def _texto(dados: Mapping[str, Any], nome: str, limite: int) -> str:
    valor = dados.get(nome, "")
    if not isinstance(valor, str) or len(valor) > limite or "\x00" in valor:
        raise _invalido()
    try:
        valor.encode("utf-8")
    except UnicodeEncodeError:  # substituto isolado vindo do JSON
        raise _invalido() from None
    return valor


def _tags_do_pedido(valor: object) -> tuple[str, ...]:
    if not isinstance(valor, list) or len(valor) > _MAX_TAGS:
        raise _invalido(f"Use no máximo {_MAX_TAGS} tags.")
    tags: dict[str, None] = {}
    for item in valor:
        if not isinstance(item, str) or not _TAG.fullmatch(item):
            raise _invalido("Tag inválida: use letras, números, hífen, sublinhado e barra.")
        tags.setdefault(unicodedata.normalize("NFC", item))
    return tuple(tags)


def _propriedades_do_pedido(valor: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(valor, list) or len(valor) > _MAX_PROPRIEDADES:
        raise _invalido(f"Use no máximo {_MAX_PROPRIEDADES} propriedades.")
    saida: dict[str, str] = {}
    for item in valor:
        if not isinstance(item, dict):
            raise _invalido()
        nome = _texto(item, "nome", _MAX_NOME).strip()
        conteudo = " ".join(_texto(item, "valor", _MAX_VALOR).split())
        if not _NOME.fullmatch(nome) or nome in saida:
            raise _invalido("Nome de propriedade inválido ou repetido.")
        if nome.casefold() in _RESERVADAS:
            raise _invalido(f"“{nome}” é um nome reservado; escolha outro.")
        saida[nome] = conteudo
    return tuple(saida.items())


def _ler_pedido(corpo: bytes) -> _Pedido:
    try:
        dados = json.loads(corpo.decode("utf-8"))
    except (ValueError, RecursionError):
        raise _invalido() from None
    if not isinstance(dados, dict):
        raise _invalido()
    caminho = dados.get("caminho")
    if caminho is not None:
        caminho = _texto(dados, "caminho", 1000)
    canvas, forcar = dados.get("canvas", False), dados.get("forcar", False)
    if not isinstance(canvas, bool) or not isinstance(forcar, bool):
        raise _invalido()
    return _Pedido(
        caminho=caminho,
        versao=_texto(dados, "versao", 64),
        titulo=_texto(dados, "titulo", 300),
        pasta=_texto(dados, "pasta", 600),
        tags=_tags_do_pedido(dados.get("tags", [])),
        propriedades=_propriedades_do_pedido(dados.get("propriedades", [])),
        texto=_texto(dados, "texto", MAX_NOTA_BYTES).replace("\r\n", "\n").replace("\r", "\n"),
        canvas=canvas,
        forcar=forcar,
    )


# --- cabeçalho ---------------------------------------------------------------------------------


def _entradas(texto: str) -> tuple[list[Entrada], str]:
    """Chaves do cabeçalho na ordem do arquivo, com as linhas brutas, e o corpo."""
    _separar_frontmatter(texto)  # mesmas regras do índice; levanta se ele não leria a nota
    if not texto.startswith("---\n"):
        return [], texto
    fim = texto.find("\n---\n", 3)
    cabecalho, corpo = (texto[4:-4], "") if fim < 0 else (texto[4:fim], texto[fim + 5 :])
    entradas: list[tuple[str, list[str]]] = []
    for linha in cabecalho.split("\n") if fim != 3 else []:
        achado = None
        if linha[:1] not in (" ", "\t") and not linha.startswith("- ") and linha != "-":
            achado = frontmatter._USER_KEY.match(linha)
        if achado is None and entradas:
            entradas[-1][1].append(linha)
        elif achado is not None:
            chave = achado[1]
            entradas.append((chave[1:-1] if chave[:1] in ("'", '"') else chave, [linha]))
    return [(chave, tuple(linhas)) for chave, linhas in entradas], corpo


def _valor(linhas: tuple[str, ...]) -> str | None:
    """Valor de uma linha só, ou ``None`` se é lista, mapa ou tem comentário."""
    if any(linha.strip() for linha in linhas[1:]):
        return None
    achado = frontmatter._USER_KEY.match(linhas[0])
    bruto = "" if achado is None else linhas[0][achado.end() :].strip()
    if not bruto:
        return ""
    if bruto.startswith('"'):
        try:
            valor, fim = frontmatter._read_quoted(bruto, 0)
        except ExportError:
            return None
        return valor if fim == len(bruto) and "\n" not in valor else None
    if bruto.startswith("'"):
        meio = bruto[1:-1]
        simples = len(bruto) >= 2 and bruto.endswith("'") and "'" not in meio.replace("''", "")
        return meio.replace("''", "'") if simples else None
    if _NUMERO.fullmatch(bruto) or _DATA.fullmatch(bruto):
        return bruto
    return bruto if _CRUA.fullmatch(bruto) and ": " not in bruto and bruto[-1] != ":" else None


def _tags(linhas: tuple[str, ...]) -> tuple[str, ...] | None:
    try:
        valor = frontmatter.parse_value(linhas, "tags")
    except ExportError:
        valor = _valor(linhas)
    if valor is None or isinstance(valor, (int, dict)):
        return None
    itens = re.split(r"[,\s]+", valor) if isinstance(valor, str) else valor
    limpas = tuple(dict.fromkeys(i.strip().lstrip("#").replace(" ", "-") for i in itens if i))
    return limpas if all(_TAG.fullmatch(t) for t in limpas) else None


def _linha(nome: str, valor: str) -> str:
    if not valor:
        return f'{nome}: ""'
    if _NUMERO.fullmatch(valor) or valor in ("true", "false"):
        return f"{nome}: {valor}"
    if _DATA.fullmatch(valor) and nome not in frontmatter.GENERATED_KEYS:
        return f"{nome}: {valor}"
    return f"{nome}: {frontmatter._scalar(valor)}"


def _linha_de_tags(tags: tuple[str, ...]) -> str:
    return "tags: [" + ", ".join(frontmatter._scalar(t) for t in tags) + "]"


def _montar(pedido: _Pedido, antigas: list[Entrada]) -> str:
    novas = dict(pedido.propriedades)
    linhas: list[str] = []
    tem_tags = tem_canvas = False
    for chave, brutas in antigas:
        if chave == "tags":
            tem_tags = True
            atuais = _tags(brutas)
            if atuais == pedido.tags or (atuais is None and not pedido.tags):
                linhas.extend(brutas)
            elif pedido.tags:
                linhas.append(_linha_de_tags(pedido.tags))
        elif chave == "canvas":
            tem_canvas = True
            linhas.extend(brutas)
        elif chave.casefold() in _RESERVADAS or not _NOME.fullmatch(chave):
            linhas.extend(brutas)
        elif (valor := _valor(brutas)) is None:
            novas.pop(chave, None)  # mantida: o editor não a mostra, então não a substitui
            linhas.extend(brutas)
        elif chave in novas:
            novo = novas.pop(chave)
            linhas.extend(
                brutas if novo == " ".join(valor.split()) else (_linha(chave, novo), *brutas[1:])
            )
    inicio: list[str] = []
    if pedido.canvas and not tem_canvas:
        inicio.append("canvas: true")
    if pedido.tags and not tem_tags:
        inicio.append(_linha_de_tags(pedido.tags))
    linhas = [*inicio, *linhas, *(_linha(n, v) for n, v in novas.items())]
    corpo = pedido.texto.strip("\n")
    corpo = corpo + "\n" if corpo else ""
    if linhas:
        return "\n".join(["---", *linhas, "---", "", corpo])
    return "\n" + corpo if corpo.startswith("---\n") else corpo


# --- links -------------------------------------------------------------------------------------


class _Nomes:
    """Qual é o menor nome que, num ``[[link]]``, abre uma nota e nenhuma outra."""

    def __init__(self, caminhos: set[str]) -> None:
        chaves = {c: _chave_do_caminho(c) for c in caminhos}
        self._inteiros = Counter(chaves.values())
        self._sufixos = Counter(s for chave in chaves.values() for s in _sufixos(chave))

    def alvo(self, caminho: str) -> str | None:
        sem_extensao = caminho[:-3]
        if _SEM_LINK & set(sem_extensao):
            return None
        chave = _chave_do_caminho(caminho)
        partes = sem_extensao.split("/")
        for inicio in range(len(partes) - 1, -1, -1):
            curto = "/".join(partes[inicio:])
            chave_curta = _chave_do_caminho(curto)
            if self._sufixos[chave_curta] == 1 and self._inteiros[chave_curta] == (
                chave_curta == chave
            ):
                return curto
        return sem_extensao if self._inteiros[chave] == 1 else None

    def abre(self, alvo: str, chave: str) -> bool:
        """``alvo`` (já normalizado) abre exatamente a nota de ``chave``?"""
        if alvo == chave:
            return True
        return self._inteiros[alvo] == 0 and self._sufixos[alvo] == 1 and chave.endswith("/" + alvo)


def _trocar_links(texto: str, caminho: str, antigo: str, novo: str, nomes: _Nomes) -> str:
    """Troca ``[[antigo]]`` por ``[[novo]]``, menos dentro de bloco de código."""
    chave = _chave_do_caminho(antigo)

    def trocar(achado: re.Match[str]) -> str:
        alvo = _chave_do_caminho(_normalizar_alvo(achado[1], caminho))
        return f"[[{novo}" if nomes.abre(alvo, chave) else achado[0]

    linhas = texto.split("\n")
    cerca = ""
    codigo = False
    for i, linha in enumerate(linhas):
        marca = _CERCA.match(linha)
        if cerca:
            if marca and marca[1][0] == cerca[0] and len(marca[1]) >= len(cerca) and not marca[2]:
                cerca, codigo = "", False
                continue
        elif marca:
            cerca, codigo = marca[1], marca[2].strip() != "excalidraw"
            continue
        if not codigo:
            linhas[i] = _LINK.sub(trocar, linha)
    return "\n".join(linhas)


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c)
    )


# --- serviço -----------------------------------------------------------------------------------


class Editor:
    """Rotas ``/api/editor*`` de um servidor; uma gravação por vez."""

    def __init__(self, vault: Path, abrir_consultas: Callable[[], ConsultasGrafo]) -> None:
        self._notas = NotasEscritas(vault, max_bytes=MAX_NOTA_BYTES)
        self._consultas = abrir_consultas
        self._trava = threading.Lock()

    def pastas(self) -> dict[str, Any]:
        return self._traduzir(lambda: {"pastas": self._notas.pastas()})

    def abrir(self, caminho: str) -> dict[str, Any]:
        def acao() -> dict[str, Any]:
            nota = self._notas.ler(caminho)
            entradas, corpo = _entradas(_decodificar(nota.dados))
            propriedades: list[dict[str, str]] = []
            mantidas: list[str] = []
            tags: tuple[str, ...] = ()
            canvas = False
            for chave, linhas in entradas:
                valor = _valor(linhas)
                if chave == "tags":
                    tags = _tags(linhas) or ()
                elif chave == "canvas":
                    canvas = valor == "true"
                elif valor is None or chave.casefold() in _RESERVADAS or not _NOME.fullmatch(chave):
                    mantidas.append(chave)
                else:
                    propriedades.append({"nome": chave, "valor": " ".join(valor.split())})
            return {
                "caminho": nota.caminho,
                "versao": nota.versao,
                **self._lugar(nota.caminho),
                "tags": list(tags),
                "propriedades": propriedades,
                "mantidas": mantidas,
                "canvas": canvas,
                "texto": corpo.lstrip("\n"),
            }

        return self._traduzir(acao)

    def salvar(self, corpo: bytes) -> dict[str, Any]:
        pedido = _ler_pedido(corpo)

        def acao() -> dict[str, Any]:
            with self._trava:
                atualizadas = 0
                if pedido.caminho is None:
                    dados = self._bytes(_montar(pedido, []))
                    salva = self._notas.criar(pedido.pasta, pedido.titulo, dados)
                else:
                    atual = self._notas.ler(pedido.caminho)
                    entradas, _ = _entradas(_decodificar(atual.dados))
                    # Calculado antes de mover: depois, o nome antigo já não existe no disco.
                    nomes = _Nomes(self._caminhos())
                    salva = self._notas.salvar(
                        pedido.caminho,
                        pedido.versao,
                        self._bytes(_montar(pedido, entradas)),
                        pasta=pedido.pasta,
                        titulo=pedido.titulo,
                        forcar=pedido.forcar,
                    )
                    if salva.caminho != pedido.caminho:
                        atualizadas = self._religar(pedido.caminho, salva, nomes)
                        versao = self._notas.ler(salva.caminho).versao
                        salva = NotaSalva(salva.caminho, versao, salva.copia)
            return {
                "caminho": salva.caminho,
                "versao": salva.versao,
                **self._lugar(salva.caminho),
                "id": _id_do_usuario(salva.caminho),
                "copia": salva.copia,
                "links_atualizados": atualizadas,
            }

        return self._traduzir(acao)

    def ligar(self, busca: str) -> dict[str, Any]:
        """Notas do vault que casam com ``busca``, com o nome a escrever no ``[[link]]``."""
        if len(busca) > 200:
            raise _invalido()

        def acao() -> dict[str, Any]:
            titulos = {c: c.rsplit("/", 1)[-1][:-3] for c in self._notas.caminhos()}
            titulos.update(self._indexadas())
            nomes = _Nomes(set(titulos))
            termos = _sem_acento(busca).split()
            inteiro = " ".join(termos)
            achadas: list[tuple[int, str, str, str]] = []
            for caminho, titulo in titulos.items():
                limpo = _sem_acento(titulo)
                onde = f"{limpo} {_sem_acento(caminho)}"
                if not all(t in onde for t in termos):
                    continue
                ordem = 0 if limpo.startswith(inteiro) else 1 if inteiro in limpo else 2
                achadas.append((ordem, limpo, titulo, caminho))
            achadas.sort()
            notas: list[dict[str, str]] = []
            for _, _, titulo, caminho in achadas:
                alvo = nomes.alvo(caminho)
                if alvo is not None:
                    pasta = caminho.rsplit("/", 1)[0] if "/" in caminho else ""
                    notas.append({"alvo": alvo, "titulo": titulo, "pasta": pasta})
                if len(notas) >= _MAX_SUGESTOES:
                    break
            return {"notas": notas}

        return self._traduzir(acao)

    # --- apoio -------------------------------------------------------------------------------

    @staticmethod
    def _bytes(texto: str) -> bytes:
        dados = texto.encode("utf-8")
        if len(dados) > MAX_NOTA_BYTES:
            raise ErroWeb(413, "WEB_REQUEST_INVALID", "A nota passa do limite de 4 MiB.")
        _separar_frontmatter(texto)  # o que se grava, o índice tem de conseguir ler
        return dados

    @staticmethod
    def _lugar(caminho: str) -> dict[str, str]:
        partes = caminho.split("/")
        return {"titulo": partes[-1][:-3], "pasta": "/".join(partes[2:-1])}

    def _indexadas(self) -> dict[str, str]:
        try:
            return {n.caminho: n.titulo for n in self._consultas().notas_no_vault() if n.caminho}
        except GraphIndexError:  # sem índice (ou sendo refeito): só as notas de prometeu/notas/
            return {}

    def _caminhos(self) -> set[str]:
        return {*self._indexadas(), *self._notas.caminhos()}

    def _religar(self, antigo: str, salva: NotaSalva, nomes: _Nomes) -> int:
        """Atualiza os links das outras notas de ``prometeu/notas/`` depois de uma mudança."""
        depois = _Nomes((self._caminhos() - {antigo}) | {salva.caminho})
        novo = depois.alvo(salva.caminho)
        if novo is None:
            return 0
        feitas = 0
        for caminho in self._notas.caminhos():
            try:
                nota = self._notas.ler(caminho)
                texto = _decodificar(nota.dados)
                origem = antigo if caminho == salva.caminho else caminho
                trocado = _trocar_links(texto, origem, antigo, novo, nomes)
                if trocado == texto:
                    continue
                partes = self._lugar(caminho)
                self._notas.salvar(
                    caminho,
                    nota.versao,
                    trocado.encode("utf-8"),
                    pasta=partes["pasta"],
                    titulo=partes["titulo"],
                )
                feitas += caminho != salva.caminho
            except (InputError, VaultConflictError, ExtractionError, OSError):
                continue  # uma nota presa ou ilegível não desfaz o que já foi salvo
        return feitas

    @staticmethod
    def _traduzir(acao: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        try:
            return acao()
        except (ExtractionError, ExportError):
            raise ErroWeb(
                422, "NOTE_HEADER_INVALID", "O cabeçalho desta nota não pode ser lido pelo editor."
            ) from None
        except InputError as erro:
            status = 404 if erro.code == "NOTE_UNAVAILABLE" else 400
            raise ErroWeb(status, erro.code, str(erro)) from None
        except VaultConflictError as erro:
            raise ErroWeb(409, erro.code, str(erro)) from None
        except OSError:
            raise ErroWeb(
                500, "NOTE_NOT_SAVED", "O sistema não deixou ler ou gravar a nota."
            ) from None
