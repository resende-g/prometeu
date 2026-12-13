"""Fronteiras de filesystem e prazo global, sem parser PDF."""

import hashlib
import itertools
import os
import signal
import stat
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import FrameType

from prometeu.document.contracts import ConversionLimits, ExtractionError, InputError

# Windows: `output_directory` entrega um descritor sentinela negativo e único; este mapa
# lembra o diretório dele (e sua identidade no momento da fixação) para quem não passar
# `directory=` explicitamente. O sentinela começa longe de -1 e nunca chega a funções
# POSIX (os.close, dir_fd...), só serve de chave aqui.
_sentinels = itertools.count(-1_000_000, -1)
_windows_directories: dict[int, tuple[Path, os.stat_result]] = {}


@contextmanager
def output_directory(path: Path, input_path: Path) -> Iterator[tuple[Path, int]]:
    """Fixa o diretório de publicação e rejeita o caminho da entrada antes do parser."""
    try:
        target = path.parent.resolve(strict=True) / path.name
        if target == input_path.resolve(strict=True):
            raise InputError("OUTPUT_IS_INPUT", "A saída não pode substituir a entrada.")
        if sys.platform == "win32":
            # Windows não abre diretório como descritor: -1 é sentinela, o caminho vale.
            if not target.parent.is_dir():
                raise NotADirectoryError(target.parent)
            fd = next(_sentinels)
            _windows_directories[fd] = (target.parent, os.stat(target.parent))
        else:
            fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    except OSError as error:
        raise InputError("OUTPUT_DIRECTORY", "Diretório de saída indisponível.") from error
    try:
        yield target, fd
    finally:
        if fd >= 0:
            os.close(fd)
        else:
            _windows_directories.pop(fd, None)


@contextmanager
def deadline(seconds: float) -> Iterator[None]:
    if sys.platform == "win32":
        # Sem SIGALRM: o prazo é cooperativo e verificado entre etapas (`remaining`).
        yield
        return
    if threading.current_thread() is not threading.main_thread() or not hasattr(
        signal, "setitimer"
    ):
        raise InputError("EXECUTION_CONTEXT", "Use a CLI em macOS/Linux no processo principal.")

    def expired(signum: int, frame: FrameType | None) -> None:
        raise ExtractionError("TIME_LIMIT", "Tempo máximo de conversão excedido.")

    old_handler = signal.getsignal(signal.SIGALRM)
    old_timer = signal.getitimer(signal.ITIMER_REAL)
    # Do not supersede a caller's active timer (its handler may implement another invariant).
    if old_timer != (0.0, 0.0):
        raise InputError("EXECUTION_CONTEXT", "Já há um temporizador ativo neste processo.")
    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)


@contextmanager
def open_regular(
    path: Path, limits: ConversionLimits, *, too_large_code: str = "INPUT_SIZE"
) -> Iterator[int]:
    """Abre arquivo regular (sem seguir FIFO/dispositivo) dentro do limite de tamanho.

    Não confere o formato: quem chama decide. Vazio é sempre ``INPUT_SIZE``; acima do
    limite usa ``too_large_code``.
    """
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    except OSError as error:
        raise InputError("INPUT_UNAVAILABLE", "Não foi possível abrir a entrada.") from error
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise InputError("INPUT_NOT_FILE", "A entrada deve ser um arquivo regular.")
        if not 0 < info.st_size <= limits.max_input_bytes:
            code = "INPUT_SIZE" if info.st_size <= 0 else too_large_code
            raise InputError(code, "Entrada vazia ou acima do limite de tamanho.")
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_input(path: Path, limits: ConversionLimits) -> Iterator[int]:
    with open_regular(path, limits) as fd:
        if os.read(fd, 5) != b"%PDF-":
            raise InputError("INPUT_NOT_PDF", "Conteúdo da entrada não reconhecido como PDF.")
        os.lseek(fd, 0, os.SEEK_SET)
        yield fd


def snapshot(fd: int, destination: Path, limits: ConversionLimits) -> str:
    initial = os.fstat(fd)
    digest = hashlib.sha256()
    size = 0
    with destination.open("xb") as stream:
        while chunk := os.read(fd, 1024 * 1024):
            size += len(chunk)
            if size > limits.max_input_bytes:
                raise InputError("INPUT_SIZE", "Entrada excedeu limite durante a leitura.")
            stream.write(chunk)
            digest.update(chunk)
    final = os.fstat(fd)
    if (initial.st_size, initial.st_mtime_ns, initial.st_ctime_ns) != (
        final.st_size,
        final.st_mtime_ns,
        final.st_ctime_ns,
    ):
        raise InputError("INPUT_CHANGED", "A entrada foi alterada durante a leitura.")
    return digest.hexdigest()


def _same_directory(current: os.stat_result, pinned: os.stat_result) -> bool:
    if (current.st_dev, current.st_ino) != (pinned.st_dev, pinned.st_ino):
        return False
    if current.st_ino:
        return True
    # Sem índice de arquivo (st_ino == 0): o tempo de criação distingue o diretório
    # recriado com o mesmo nome. Limitação: não é identidade forte como (dev, ino).
    return current.st_ctime_ns == pinned.st_ctime_ns


def directory_unchanged(path: Path, fd: int) -> bool:
    """Confirma que `path` ainda é o diretório fixado por `fd`.

    Windows: compara com a identidade guardada em `output_directory` (sem handle aberto).
    """
    if sys.platform == "win32":
        pinned_entry = _windows_directories.get(fd)
        if pinned_entry is None:
            return False
        try:
            return _same_directory(os.stat(path), pinned_entry[1])
        except OSError:
            return False
    current = path.stat()
    pinned = os.fstat(fd)
    return (current.st_dev, current.st_ino) == (pinned.st_dev, pinned.st_ino)


def _same_file(existing: os.stat_result, original: os.stat_result) -> bool:
    if (existing.st_dev, existing.st_ino) != (original.st_dev, original.st_ino):
        return False
    if existing.st_ino:
        return True
    # Sem número de índice (Windows com Python 3.11): compara também tamanho e mtime.
    return (existing.st_size, existing.st_mtime_ns) == (original.st_size, original.st_mtime_ns)


def _require_directory(directory: Path | None, directory_fd: int) -> Path:
    if directory is not None:
        return directory
    pinned = _windows_directories.get(directory_fd)
    if pinned is None:
        raise ValueError("directory é obrigatório no Windows")
    return pinned[0]


def check_destination(
    name: str,
    directory_fd: int,
    input_fd: int,
    overwrite: bool,
    *,
    directory: Path | None = None,
) -> os.stat_result | None:
    try:
        if sys.platform == "win32":
            existing = os.stat(
                _require_directory(directory, directory_fd) / name, follow_symlinks=False
            )
        else:
            existing = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    original = os.fstat(input_fd)
    if _same_file(existing, original):
        raise InputError("OUTPUT_IS_INPUT", "A saída não pode substituir a entrada ou um hardlink.")
    if not stat.S_ISREG(existing.st_mode):
        raise InputError(
            "OUTPUT_NOT_FILE", "Destino existente não é arquivo regular (symlink rejeitado)."
        )
    if not overwrite:
        raise InputError(
            "OUTPUT_EXISTS", "Saída já existe; use --force para substituir somente a saída."
        )
    return existing


def publish(
    temporary: Path,
    name: str,
    directory_fd: int,
    input_fd: int,
    overwrite: bool,
    expected: os.stat_result | None = None,
    *,
    directory: Path | None = None,
) -> None:
    """Publica arquivo já validado e sincronizado; sem sobrescrita usa link atômico."""
    existing = check_destination(name, directory_fd, input_fd, overwrite, directory=directory)
    if _signature(existing) != _signature(expected):
        raise InputError(
            "OUTPUT_CHANGED", "Destino alterado durante a conversão; publicação cancelada."
        )
    if sys.platform == "win32":
        destination = _require_directory(directory, directory_fd) / name
        if existing is not None and overwrite:
            os.replace(temporary, destination)
        else:
            try:
                os.link(temporary, destination)
            except FileExistsError as error:
                raise InputError(
                    "OUTPUT_EXISTS", "Destino criado por outra operação; nada foi sobrescrito."
                ) from error
        return
    if existing is not None and overwrite:
        # rename não segue symlinks nem escreve no inode antigo ou em seus hardlinks.
        # ponytail: POSIX não fornece CAS; --force admite último escritor externo
        # entre check e rename. Use saída distinta para coordenação sem sobrescrita.
        os.replace(temporary, name, dst_dir_fd=directory_fd)
    else:
        try:
            os.link(temporary, name, dst_dir_fd=directory_fd, follow_symlinks=False)
        except FileExistsError as error:
            raise InputError(
                "OUTPUT_EXISTS", "Destino criado por outra operação; nada foi sobrescrito."
            ) from error


def _signature(info: os.stat_result | None) -> tuple[int, ...] | None:
    if info is None:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def remaining(started: float, limits: ConversionLimits) -> float:
    seconds = limits.timeout_seconds - (time.monotonic() - started)
    if seconds <= 0:
        raise ExtractionError("TIME_LIMIT", "Tempo máximo de conversão excedido.")
    return seconds
