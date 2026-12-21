"""``prometeu organizar``: leva para ``documentos/<assunto>/`` as notas já ingeridas (gate J, J6).

A ingestão já põe as notas novas na subpasta do assunto; este caso de uso arruma as que
estão soltas em ``prometeu/documentos/``. Sem ``aplicar`` só planeja. Regras:

- só notas de documento geradas pelo Prometeu (frontmatter ``tipo: documento``) e soltas em
  ``documentos/``; o que está numa subpasta já foi organizado (ou movido pelo usuário) e fica;
- nota que o classificador não reconhece fica onde está;
- mover nunca sobrescreve: se o destino existe, a nota é mantida e reportada;
- a nota é ligada no destino (hardlink) e só então removida da origem, então nunca some;
- os anexos continuam em ``prometeu/anexos/<nota>/`` (a nota os cita pelo caminho a partir da
  raiz do vault, que não muda) e os links ``[[nota]]`` do Obsidian não dependem da pasta.
"""

import os
import stat
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Final

from prometeu.application.assuntos import ASSUNTOS_EMBUTIDOS, Area, carregar_areas, classificar
from prometeu.document.contracts import Diagnostic, InputError, PrometeuError
from prometeu.markdown import frontmatter
from prometeu.vault.layout import (
    DOCUMENTS_FOLDER,
    INDEX_FOLDER,
    ROOT_FOLDER,
    VaultLayout,
    check_name,
    is_link,
)

__all__ = ["EstadoMovimento", "Movimento", "organizar"]

_MAX_NOTA_BYTES: Final = 4 * 1024 * 1024


class EstadoMovimento(StrEnum):
    PLANEJADO = "planejado"
    MOVIDO = "movido"
    MANTIDO = "mantido"  # o destino já existe: nada foi tocado
    FALHOU = "falhou"


@dataclass(frozen=True, slots=True)
class Movimento:
    nota: str
    assunto: str
    origem: PurePosixPath
    destino: PurePosixPath
    estado: EstadoMovimento


def _texto(dados: bytes) -> str | None:
    """UTF-8 com BOM opcional e quebras CRLF (nota salva no Windows) viram LF."""
    try:
        return dados.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


def _eh_documento(texto: str) -> bool:
    try:
        cabecalho = frontmatter.parse_tolerant(texto)
    except (PrometeuError, ValueError):
        return False
    return cabecalho.data.get("tipo") == "documento" and "prometeu" in cabecalho.data


def _soltas(base: Path) -> list[str]:
    with os.scandir(base) as entradas:
        nomes = sorted(
            e.name
            for e in entradas
            if e.name.endswith(".md") and e.is_file(follow_symlinks=False) and not e.is_symlink()
        )
    validos = []
    for nome in nomes:
        try:
            check_name(nome, ".md")
        except InputError:
            continue
        validos.append(nome)
    return validos


def _ler(caminho: Path) -> bytes | None:
    try:
        info = os.lstat(caminho)
        if is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_NOTA_BYTES:
            return None
        return caminho.read_bytes()
    except OSError:
        return None


def _mover(origem: Path, destino: Path) -> EstadoMovimento:
    try:
        os.link(origem, destino)
    except FileExistsError:
        return EstadoMovimento.MANTIDO
    except OSError:
        # Sistema sem hardlink: renomeia só se o destino continua livre.
        if os.path.lexists(destino):
            return EstadoMovimento.MANTIDO
        try:
            os.rename(origem, destino)
        except OSError:
            return EstadoMovimento.FALHOU
        return EstadoMovimento.MOVIDO
    try:
        os.unlink(origem)
    except OSError:
        os.unlink(destino)  # desfaz: a nota continua só na origem
        return EstadoMovimento.FALHOU
    return EstadoMovimento.MOVIDO


def _areas(layout: VaultLayout) -> tuple[tuple[Area, ...], Diagnostic | None]:
    try:
        return carregar_areas(layout.directory(INDEX_FOLDER))
    except PrometeuError:
        return ASSUNTOS_EMBUTIDOS, None


def organizar(
    vault: Path, *, aplicar: bool = False
) -> tuple[tuple[Movimento, ...], Diagnostic | None]:
    """Planeja (e, com ``aplicar``, faz) a mudança das notas soltas para a pasta do assunto."""
    layout = VaultLayout(vault)
    base = layout.directory(ROOT_FOLDER, DOCUMENTS_FOLDER)
    if not base.is_dir():
        return (), None
    areas, aviso = _areas(layout)
    movimentos: list[Movimento] = []
    for nome in _soltas(base):
        dados = _ler(base / nome)
        texto = None if dados is None else _texto(dados)
        if texto is None or not _eh_documento(texto):
            continue
        assunto = classificar(texto, areas).assunto
        if assunto is None:
            continue
        origem = PurePosixPath(ROOT_FOLDER, DOCUMENTS_FOLDER, nome)
        destino = PurePosixPath(ROOT_FOLDER, DOCUMENTS_FOLDER, assunto, nome)
        estado = EstadoMovimento.PLANEJADO
        if aplicar:
            pasta = layout.directory(ROOT_FOLDER, DOCUMENTS_FOLDER, assunto, create=True)
            estado = _mover(base / nome, pasta / nome)
        movimentos.append(Movimento(nome, assunto, origem, destino, estado))
    return tuple(movimentos), aviso
