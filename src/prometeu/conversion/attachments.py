"""Gravação atômica e idempotente de anexos (imagens extraídas de EPUB e DOCX).

O nome do anexo é ``<sha256>.<extensão>`` (extensão de uma lista fechada): o mesmo
conteúdo em caminhos diferentes do documento vira um só arquivo. A gravação usa um
temporário de nome aleatório no mesmo diretório, ``fsync`` e ``os.link`` (que nunca
sobrescreve); um temporário que sobre de uma execução interrompida nunca bloqueia a
seguinte, porque cada execução usa outro nome.

Quem chama é dono do diretório: ele deve ser privado (criado para esta conversão) e,
se a conversão falhar, quem chama o descarta junto com os anexos órfãos. As mensagens
de erro são fixas: nunca citam caminho nem conteúdo.

Contrato: quem chama garante que nenhum diretório acima de ``attachments_dir`` é link.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import stat
from pathlib import Path

from prometeu.document.contracts import ExtractionError

EXTENSIONS = frozenset({".png", ".jpg", ".gif", ".webp"})
_MAX_EXISTING_BYTES = 10 * 1024 * 1024
_CHUNK = 1024 * 1024
_O_BINARY = getattr(os, "O_BINARY", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def store_attachment(
    directory: Path, data: bytes, extension: str, *, error_code: str
) -> tuple[str, str]:
    """Grava ``data`` em ``directory`` e devolve ``(nome, sha256)``.

    ``error_code`` é o código do erro do formato (``EPUB_MALFORMED``, ``DOCX_MALFORMED``).
    """
    if extension not in EXTENSIONS:
        raise ValueError("Extensão de anexo fora da lista permitida.")
    digest = hashlib.sha256(data).hexdigest()
    name = f"{digest}{extension}"
    _prepare(directory, error_code)
    target = directory / name
    temporary = directory / f".{secrets.token_hex(16)}.tmp"
    try:
        _write_temporary(temporary, data)
        try:
            os.link(temporary, target)
        except FileExistsError:
            _verify_existing(target, digest, len(data), error_code)
    except OSError:
        raise _failure(error_code, "Falha ao gravar anexo.") from None
    finally:
        try:
            os.unlink(temporary)
        except OSError:
            pass
    return name, digest


def _failure(code: str, message: str) -> ExtractionError:
    return ExtractionError(code, message)


def _prepare(directory: Path, code: str) -> None:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        info = os.lstat(directory)
    except OSError:
        raise _failure(code, "Diretório de anexos inválido.") from None
    is_junction = getattr(os.path, "isjunction", None)
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISDIR(info.st_mode)
        or (is_junction is not None and is_junction(directory))
    ):
        raise _failure(code, "Diretório de anexos inválido.")


def _write_temporary(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_BINARY | _O_NOFOLLOW
    descriptor = os.open(path, flags, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(descriptor, view) :]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _verify_existing(target: Path, digest: str, size: int, code: str) -> None:
    """Aceita o destino só se for arquivo regular (não link) com o mesmo SHA-256."""
    conflict = _failure(code, "Conflito ao gravar anexo.")
    info = os.lstat(target)
    if not stat.S_ISREG(info.st_mode) or info.st_size != size or size > _MAX_EXISTING_BYTES:
        raise conflict
    descriptor = os.open(target, os.O_RDONLY | _O_BINARY | _O_NOFOLLOW)
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or opened.st_size != size:
            raise conflict
        hasher = hashlib.sha256()
        remaining = size + 1  # um byte além do esperado denuncia arquivo que cresceu
        while remaining > 0:
            chunk = os.read(descriptor, min(_CHUNK, remaining))
            if not chunk:
                break
            hasher.update(chunk)
            remaining -= len(chunk)
    finally:
        os.close(descriptor)
    if remaining != 1 or hasher.hexdigest() != digest:
        raise conflict
