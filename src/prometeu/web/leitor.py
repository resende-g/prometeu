"""Nota inteira para o leitor da interface: o Markdown original do arquivo, só leitura.

``/api/no/<id>`` devolve o texto plano do índice, em páginas, para busca e agentes. O leitor
precisa do Markdown (títulos, tabelas, links), então ``/api/nota/<id>`` abre o arquivo da nota.

O pedido só leva o id; o caminho vem do índice e ainda assim é conferido: relativo ao vault,
``.md``, sem ``..`` nem pasta oculta, e nenhum nível pode ser link simbólico ou junção. O texto é
dado: quem o transforma em elementos, sem HTML, é o front (``PainelMarkdown.tsx``).
"""

import os
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from prometeu.document.contracts import ExtractionError
from prometeu.graph.consultas import ConsultasGrafo, NotaNoVault
from prometeu.graph.entidades import caminho_da_entidade, id_da_entidade_pelo_caminho
from prometeu.graph.indexer import (
    _ArquivoGrande,
    _ArquivoIlegivel,
    _ArquivoMudou,
    _chave_do_caminho,
    _ler_arquivo,
    _normalizar_alvo,
    _sufixos,
)
from prometeu.graph.modelo import LimitesIndice
from prometeu.graph.parser import _decodificar, _separar_frontmatter
from prometeu.markdown.exporter import SENTINEL, USER_HEADING
from prometeu.vault.layout import caminho_real
from prometeu.web.middleware import ErroWeb

__all__ = ["LinkDaNota", "NotaAberta", "Propriedade", "abrir_nota"]

MAX_TEXTO: Final = 1_000_000
_MAX_PROPRIEDADES: Final = 12
_MAX_VALOR: Final = 300
_MAX_LINKS: Final = 2_000
_ALVO_WIKI: Final = re.compile(r"\[\[([^\[\]|#^\n]{1,400})")
_ALVO_MARKDOWN: Final = re.compile(r"\]\(([^()\s<>\"#]{1,400}\.md)[)#]")
_CHAVE_VALOR: Final = re.compile(r"([^:\n]{1,80}):(?: (.*))?")
# Tags já vêm do índice; as outras são de aparência ou de controle e não dizem nada a quem lê.
_SEM_EXIBIR: Final = frozenset(
    {"tags", "tag", "cssclasses", "cssclass", "publish", "titulo", "canvas", "acetes"}
)

_NOMES: Final = {"aliases": "Outros nomes", "alias": "Outros nomes"}


@dataclass(frozen=True, slots=True)
class Propriedade:
    nome: str
    valor: str


@dataclass(frozen=True, slots=True)
class LinkDaNota:
    """``alvo`` como está escrito na nota e o nó que ele abre."""

    alvo: str
    id: str
    titulo: str


@dataclass(frozen=True, slots=True)
class NotaAberta:
    id: str
    titulo: str
    tipo: str
    caminho: str | None
    tags: tuple[str, ...]
    propriedades: tuple[Propriedade, ...]
    texto: str
    links: tuple[LinkDaNota, ...]
    cortada: bool


def _indisponivel() -> ErroWeb:
    return ErroWeb(
        404, "NOTE_UNAVAILABLE", "O arquivo desta nota mudou de lugar ou não pode ser lido."
    )


def _eh_link(caminho: Path) -> bool:
    junction: Callable[[str], bool] | None = getattr(os.path, "isjunction", None)
    return caminho.is_symlink() or (junction is not None and junction(str(caminho)))


def _arquivo_seguro(vault: Path, caminho: str) -> Path:
    partes = caminho.split("/")
    if (
        not caminho.casefold().endswith(".md")
        or any(not p or p.startswith(".") for p in partes)
        or any(c in caminho for c in "\\:\x00")
    ):
        raise _indisponivel()
    atual = vault
    for parte in partes:
        atual = atual / parte
        if _eh_link(atual):
            raise _indisponivel()
    try:
        if not caminho_real(atual).is_relative_to(caminho_real(vault)):
            raise _indisponivel()
    except OSError:
        raise _indisponivel() from None
    return atual


def _ler(vault: Path, caminho: str) -> str:
    try:
        arquivo = _arquivo_seguro(vault, caminho)
        return _decodificar(_ler_arquivo(arquivo, LimitesIndice().max_nota_bytes)[0])
    except (_ArquivoIlegivel, _ArquivoMudou, _ArquivoGrande, ExtractionError):
        raise _indisponivel() from None


# --- cabeçalho ---------------------------------------------------------------------------------


def _limpo(valor: str) -> str:
    valor = " ".join(valor.split())
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
        valor = valor[1:-1]
    return valor[:_MAX_VALOR]


def _valor_do_usuario(linhas: tuple[str, ...]) -> tuple[str, str]:
    achado = _CHAVE_VALOR.fullmatch(linhas[0])
    if achado is None:
        return "", ""
    nome, valor = _limpo(achado[1]), (achado[2] or "").strip()
    if valor.startswith("[") and valor.endswith("]"):
        itens = valor[1:-1].split(",")
    elif valor:
        itens = [valor]
    else:
        itens = [linha.strip()[2:] for linha in linhas[1:] if linha.strip().startswith("- ")]
    nome = _NOMES.get(nome, nome[:1].upper() + nome[1:])
    return nome, ", ".join(v for v in map(_limpo, itens) if v)[:_MAX_VALOR]


def _propriedades(
    dados: dict[str, Any], usuario: tuple[tuple[str, tuple[str, ...]], ...]
) -> tuple[Propriedade, ...]:
    pares: list[tuple[str, str]] = []
    if "prometeu" not in dados:  # nota da pessoa: estas chaves são metadados dela
        pares.extend(
            (chave[:1].upper() + chave[1:], _limpo(str(valor)))
            for chave, valor in dados.items()
            if chave not in _SEM_EXIBIR and isinstance(valor, (str, int))
        )
    autores = dados.get("autores")
    if isinstance(autores, (list, tuple)):
        pares.append(("Autores", ", ".join(_limpo(str(a)) for a in autores)))
    origem = dados.get("origem")
    if isinstance(origem, dict):
        pares.append(("Arquivo original", _limpo(str(origem.get("arquivo") or ""))))
        pares.append(("Páginas", _limpo(str(origem.get("paginas") or ""))))
    pares.extend(_valor_do_usuario(linhas) for chave, linhas in usuario if chave not in _SEM_EXIBIR)
    return tuple(Propriedade(n, v[:_MAX_VALOR]) for n, v in pares if n and v)[:_MAX_PROPRIEDADES]


def _separar(texto: str) -> tuple[tuple[Propriedade, ...], str]:
    try:
        dados, usuario, corpo, _linhas = _separar_frontmatter(texto)
    except ExtractionError:  # cabeçalho fora do padrão: mostra a nota sem as propriedades
        return (), texto
    return _propriedades(dados, usuario), corpo


def _sem_marcas(corpo: str, *, entidade: bool) -> str:
    """Tira a linha-sentinela e a seção "Notas" vazia. Na nota de entidade, também a lista
    "Citado em" gerada: o leitor mostra as mesmas ligações, com o título de cada nota."""
    gerado, marca, do_usuario = corpo.partition(f"\n{SENTINEL}\n")
    if not marca:
        return corpo.strip("\n")
    do_usuario = do_usuario.strip("\n")
    if do_usuario.strip() == USER_HEADING:
        do_usuario = ""
    partes = ("" if entidade else gerado.strip("\n"), do_usuario)
    return "\n\n".join(p for p in partes if p)


# --- links -------------------------------------------------------------------------------------


def _resolver(
    texto: str, caminho: str, notas: Callable[[], tuple[NotaNoVault, ...]]
) -> tuple[LinkDaNota, ...]:
    """Mesma regra do índice: caminho inteiro primeiro, depois o fim dele; ambíguo não abre."""
    achados = [*_ALVO_WIKI.findall(texto), *_ALVO_MARKDOWN.findall(texto)]
    alvos = list(dict.fromkeys(a.strip() for a in achados))[:_MAX_LINKS]
    if not alvos:
        return ()
    inteiros: dict[str, list[NotaNoVault]] = defaultdict(list)
    sufixos: dict[str, list[NotaNoVault]] = defaultdict(list)
    for nota in notas():
        chave = _chave_do_caminho(nota.caminho or "")
        inteiros[chave].append(nota)
        for sufixo in _sufixos(chave):
            sufixos[sufixo].append(nota)
    links: list[LinkDaNota] = []
    for alvo in alvos:
        chave = _chave_do_caminho(_normalizar_alvo(alvo, caminho))
        candidatas = inteiros.get(chave) or sufixos.get(chave) or []
        if len(candidatas) == 1:
            nota = candidatas[0]
            id_no = id_da_entidade_pelo_caminho(nota.caminho or "") or nota.id
            links.append(LinkDaNota(alvo, id_no, nota.titulo))
    return tuple(links)


def abrir_nota(vault: Path, consultas: ConsultasGrafo, id_no: str) -> NotaAberta:
    """A nota de ``id_no`` como está no disco. Nó sem arquivo (tag, URL) vem com texto vazio."""
    nota = consultas.localizar_nota(id_no)
    caminho = nota.caminho
    entidade = False
    if caminho is None:
        caminho = caminho_da_entidade(nota.id)
        entidade = caminho is not None
        if caminho is not None and not (vault / caminho).is_file():
            caminho = None  # a nota da entidade ainda não foi gerada
    elif id_da_entidade_pelo_caminho(caminho) is not None:
        entidade = True
    propriedades: tuple[Propriedade, ...] = ()
    texto = ""
    if caminho is not None:
        propriedades, corpo = _separar(_ler(vault, caminho))
        texto = _sem_marcas(corpo, entidade=entidade)
    # Cortar um canvas ao meio estragaria o desenho; o arquivo já tem o teto do índice (4 MiB).
    cortada = len(texto) > MAX_TEXTO and "\n```excalidraw\n" not in f"\n{texto[:4096]}"
    if cortada:
        texto = texto[: texto.rfind("\n\n", 0, MAX_TEXTO)] if "\n\n" in texto else texto[:MAX_TEXTO]
    return NotaAberta(
        id=nota.id,
        titulo=nota.titulo,
        tipo=nota.tipo.value,
        caminho=caminho,
        tags=nota.tags,
        propriedades=propriedades,
        texto=texto,
        links=_resolver(texto, caminho or "", consultas.notas_no_vault),
        cortada=cortada,
    )
