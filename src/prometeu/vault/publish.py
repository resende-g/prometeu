"""Publicação atômica de notas no vault, com proteção da edição do usuário (design, 6.6).

Garantias, em ordem de importância:

* **A nota do usuário nunca é perdida.** Tudo da linha-sentinela para baixo e o campo
  ``tags`` do frontmatter são copiados do arquivo existente, byte a byte. Se a parte gerada
  foi editada à mão (``gerado_sha256`` não confere), nada é escrito sem ``force``
  (``VAULT_NOTE_EDITED``); nem com ``force`` quando faltam a sentinela ou o frontmatter, pois
  não haveria como preservar o que é do usuário.
* **Nada é sobrescrito às cegas.** A nota nova entra por ``os.link`` (falha se já existe); a
  atualização confere, imediatamente antes de ``os.replace``, que o arquivo continua com
  os bytes que serviram de base e, se mudou, decide de novo uma vez. Sobra a janela mínima
  entre a conferência e o ``rename`` (o POSIX não tem compare-and-swap).
* **Atômica.** O conteúdo vai para um temporário na mesma pasta, com ``fsync``; o destino
  nunca fica pela metade. O temporário é sempre removido.
* **Diretório fixado.** No POSIX a pasta é aberta uma vez (sem seguir link) e todas as
  operações usam ``dir_fd``; no Windows a identidade da pasta é conferida antes de cada
  escrita. Ler ou escrever por link simbólico/junção é recusado.
* **Bytes LF.** Tudo é escrito em bytes UTF-8, nunca no texto da plataforma.

Anexos são publicados antes da nota, com conferência de SHA-256: o existente igual é
pulado e o diferente é ``VAULT_ID_COLLISION``.
"""

import errno
import hashlib
import os
import secrets
import stat
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from prometeu.document.contracts import ExportError, InputError, VaultConflictError
from prometeu.document.ingest import AttachmentRef, NotaMarkdown
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import SENTINEL, verify_generated_hash
from prometeu.vault.layout import ROOT_FOLDER, VaultLayout, is_link

MAX_ATTACHMENT_BYTES = 64 * 1024 * 1024
_MARKER = "\n" + SENTINEL + "\n"
_BINARY = getattr(os, "O_BINARY", 0)
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_REPLACE_ATTEMPTS = 3
_ATTEMPTS = 2
_EDITED = "VAULT_NOTE_EDITED"
_COLLISION = "VAULT_ID_COLLISION"


class PublishStatus(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    UNCHANGED = "unchanged"


@dataclass(frozen=True, slots=True)
class PublishOutcome:
    status: PublishStatus
    relative_path: Path  # relativo à raiz do vault


def _before_commit() -> None:
    """Ponto de teste: roda depois da decisão e antes da conferência final."""


def _outside(message: str = "Caminho fora do vault ou não permitido.") -> InputError:
    return InputError("VAULT_PATH_OUTSIDE", message)


class _Pinned:
    """Pasta do vault com identidade fixada; todas as operações passam por ela."""

    def __init__(self, path: Path, fd: int | None, info: os.stat_result) -> None:
        self.path = path
        self.fd = fd
        self._info = info

    def _verify(self) -> None:
        if sys.platform != "win32":
            return
        try:
            current = os.stat(self.path)
        except OSError as error:
            raise _outside("A pasta do vault mudou durante a publicação.") from error
        if (current.st_dev, current.st_ino) != (self._info.st_dev, self._info.st_ino) or (
            not current.st_ino and current.st_ctime_ns != self._info.st_ctime_ns
        ):
            raise _outside("A pasta do vault mudou durante a publicação.")

    def _open(self, name: str, flags: int, mode: int = 0o644) -> int:
        if sys.platform == "win32":
            self._verify()
            return os.open(self.path / name, flags | _BINARY, mode)
        return os.open(name, flags | _NOFOLLOW, mode, dir_fd=self.fd)

    def read(self, name: str) -> bytes | None:
        """Bytes do arquivo regular ``name`` ou ``None`` se não existe."""
        if sys.platform == "win32":
            try:
                if is_link(os.lstat(self.path / name)):
                    raise _outside()
            except FileNotFoundError:
                return None
        try:
            fd = self._open(name, os.O_RDONLY)
        except FileNotFoundError:
            return None
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.EMLINK):
                raise _outside() from error
            raise
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise _outside("O destino no vault não é um arquivo regular.")
            chunks: list[bytes] = []
            while chunk := os.read(fd, 1024 * 1024):
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)

    def write_temporary(self, base: str, data: bytes) -> str:
        """Grava ``data`` num temporário novo (``O_EXCL``) com ``fsync``; devolve o nome."""
        while True:
            name = f".{base}.{secrets.token_hex(6)}.tmp"
            try:
                fd = self._open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            except FileExistsError:
                continue
            break
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
        except BaseException:
            os.close(fd)
            self.unlink(name)
            raise
        os.close(fd)
        return name

    def link(self, source: str, destination: str) -> None:
        if sys.platform == "win32":
            self._verify()
            os.link(self.path / source, self.path / destination)
        else:
            os.link(
                source, destination, src_dir_fd=self.fd, dst_dir_fd=self.fd, follow_symlinks=False
            )

    def replace(self, source: str, destination: str) -> None:
        if sys.platform == "win32":
            self._verify()
            os.replace(self.path / source, self.path / destination)
        else:
            os.replace(source, destination, src_dir_fd=self.fd, dst_dir_fd=self.fd)

    def unlink(self, name: str) -> None:
        try:
            if sys.platform == "win32":
                os.unlink(self.path / name)
            else:
                os.unlink(name, dir_fd=self.fd)
        except FileNotFoundError:
            pass

    def sync(self) -> None:
        if self.fd is not None:
            try:
                os.fsync(self.fd)
            except OSError:
                pass  # alguns sistemas de arquivos não sincronizam diretório


@contextmanager
def _pinned(layout: VaultLayout, *parts: str, create: bool = False) -> Iterator[_Pinned]:
    path = layout.directory(*parts, create=create)
    fd: int | None = None
    try:
        if sys.platform != "win32":
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | _NOFOLLOW)
        # Confere de novo depois de fixar: o que foi aberto é a pasta validada.
        checked = layout.directory(*parts)
        info = os.stat(path)
        opened = os.fstat(fd) if fd is not None else info
        if checked != path or (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise _outside("A pasta do vault mudou durante a publicação.")
    except InputError:
        if fd is not None:
            os.close(fd)
        raise
    except OSError as error:
        if fd is not None:
            os.close(fd)
        raise _outside("Pasta do vault indisponível.") from error
    try:
        yield _Pinned(path, fd, info)
    finally:
        if fd is not None:
            os.close(fd)


# --- decisão -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Plan:
    status: PublishStatus
    existing: bytes | None
    data: bytes


def _conflict(code: str, message: str) -> VaultConflictError:
    return VaultConflictError(code, message)


def _decide(existing: bytes | None, note: NotaMarkdown, force: bool) -> _Plan:
    new_bytes = note.text.encode("utf-8")
    if existing is None:
        return _Plan(PublishStatus.CREATED, None, new_bytes)
    try:
        old_text = existing.decode("utf-8")
        old_meta, old_body = frontmatter.parse(old_text)
    except (UnicodeDecodeError, ExportError):
        raise _conflict(
            _EDITED, "A nota existente não tem frontmatter legível; nada foi sobrescrito."
        ) from None
    new_meta, new_body = frontmatter.parse(note.text)
    if _nested(old_meta, "origem", "sha256") != _nested(new_meta, "origem", "sha256"):
        raise _conflict(
            _COLLISION, "Outro documento já usa este identificador de nota; nada foi sobrescrito."
        )
    try:
        intact = verify_generated_hash(old_text)
    except ExportError:
        intact = False
    if not intact and not force:
        raise _conflict(
            _EDITED, "A parte gerada da nota foi editada; use --force para regenerá-la."
        )
    same_version = _nested(old_meta, "conversor", "versao") == _nested(
        new_meta, "conversor", "versao"
    )
    if intact and same_version:
        return _Plan(PublishStatus.UNCHANGED, existing, existing)
    cut = old_body.find(_MARKER)
    if cut < 0:
        raise _conflict(
            _EDITED, "A nota existente não tem a sentinela da seção do usuário; nada foi escrito."
        )
    tags = old_meta.get("tags")
    meta = {**new_meta, "tags": tags if isinstance(tags, list) else []}
    generated = new_body[: new_body.index(_MARKER) + len(_MARKER)]
    user_part = old_body[cut + len(_MARKER) :]
    merged = frontmatter.render(meta) + generated + user_part
    return _Plan(PublishStatus.UPDATED, existing, merged.encode("utf-8"))


def _nested(meta: dict[str, Any], key: str, inner: str) -> object:
    value = meta.get(key)
    return value.get(inner) if isinstance(value, dict) else None


# --- anexos ------------------------------------------------------------------------------


def _read_staged(directory: Path, ref: AttachmentRef) -> bytes:
    path = directory / ref.name
    try:
        flags = os.O_RDONLY | _BINARY | _NOFOLLOW
        fd = os.open(path, flags)
    except OSError as error:
        raise _conflict(_COLLISION, "Anexo em preparo ausente ou ilegível.") from error
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_ATTACHMENT_BYTES:
            raise _conflict(_COLLISION, "Anexo em preparo inválido ou grande demais.")
        data = b""
        while chunk := os.read(fd, 1024 * 1024):
            data += chunk
            if len(data) > MAX_ATTACHMENT_BYTES:
                raise _conflict(_COLLISION, "Anexo em preparo inválido ou grande demais.")
    finally:
        os.close(fd)
    if hashlib.sha256(data).hexdigest() != ref.sha256:
        raise _conflict(_COLLISION, "Anexo em preparo não confere com o SHA-256 declarado.")
    return data


def _publish_attachments(layout: VaultLayout, note: NotaMarkdown, staging: Path) -> None:
    if not note.attachments:
        return
    stem = note.filename.removesuffix(".md")
    with _pinned(layout, ROOT_FOLDER, "anexos", stem, create=True) as folder:
        for ref in note.attachments:
            data = _read_staged(staging, ref)
            for _ in range(_ATTEMPTS):
                existing = folder.read(ref.name)
                if existing is not None:
                    if hashlib.sha256(existing).hexdigest() != ref.sha256:
                        raise _conflict(
                            _COLLISION, "Já existe um anexo diferente com o mesmo nome."
                        )
                    break
                temporary = folder.write_temporary(ref.name, data)
                try:
                    folder.link(temporary, ref.name)
                    break
                except FileExistsError:
                    continue
                except OSError as error:
                    raise _atomic_unavailable() from error
                finally:
                    folder.unlink(temporary)
            else:
                raise _conflict(_COLLISION, "Anexo criado por outra operação durante a publicação.")
        folder.sync()


def _atomic_unavailable() -> VaultConflictError:
    return _conflict(
        _EDITED, "Este sistema de arquivos não permite publicar a nota de forma atômica."
    )


# --- nota --------------------------------------------------------------------------------


def _replace_with_retry(folder: _Pinned, temporary: str, name: str) -> None:
    """No Windows o Obsidian pode estar com o arquivo aberto: poucas tentativas curtas."""
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            folder.replace(temporary, name)
            return
        except PermissionError as error:
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise _conflict(
                    _EDITED, "A nota está aberta em outro programa; feche-a e tente de novo."
                ) from error
            time.sleep(0.05 * (attempt + 1))


def publish_document(
    layout: VaultLayout,
    note: NotaMarkdown,
    attachments_dir: Path | None,
    *,
    force: bool = False,
) -> PublishOutcome:
    """Publica ``note`` em ``prometeu/documentos/``; ``attachments_dir`` é a pasta de
    preparo dos anexos citados (``None`` não publica anexos)."""
    name = note.filename
    layout.note_path("documentos", name)  # valida o nome e o caminho
    relative = Path(ROOT_FOLDER) / "documentos" / name
    with _pinned(layout, ROOT_FOLDER, "documentos") as folder:
        plan = _decide(folder.read(name), note, force)
        if plan.status is PublishStatus.UNCHANGED:
            return PublishOutcome(plan.status, relative)
        if attachments_dir is not None:
            _publish_attachments(layout, note, attachments_dir)
        for attempt in range(_ATTEMPTS):
            if attempt:
                plan = _decide(folder.read(name), note, force)
                if plan.status is PublishStatus.UNCHANGED:
                    return PublishOutcome(plan.status, relative)
            _before_commit()
            if _commit(folder, name, plan):
                return PublishOutcome(plan.status, relative)
    raise _conflict(_EDITED, "A nota foi alterada durante a publicação; nada foi sobrescrito.")


def _commit(folder: _Pinned, name: str, plan: _Plan) -> bool:
    """``True`` se publicou; ``False`` se o destino mudou e é preciso decidir de novo."""
    temporary = folder.write_temporary(name, plan.data)
    try:
        if plan.existing is None:
            try:
                folder.link(temporary, name)
            except FileExistsError:
                return False
            except OSError as error:
                raise _atomic_unavailable() from error
        else:
            if folder.read(name) != plan.existing:
                return False
            _replace_with_retry(folder, temporary, name)
        folder.sync()
        return True
    finally:
        folder.unlink(temporary)


__all__ = ["PublishOutcome", "PublishStatus", "publish_document"]
