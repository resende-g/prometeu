"""Publicação atômica de notas no vault, com proteção da edição do usuário (design, 6.6).

Garantias, em ordem de importância:

* **O texto do usuário nunca se perde.** Tudo da linha-sentinela para baixo e todas as chaves
  do frontmatter que o exportador não gera (``tags``, ``aliases``, ``cssclasses``...) são
  copiados do arquivo existente: a parte de baixo, byte a byte; as chaves, linha a linha
  (``tags`` escalar vira lista; qualquer valor que o leitor não entenda volta como estava).
  Se a parte gerada foi editada à mão (``gerado_sha256`` não confere), nada é escrito sem
  ``force`` (``VAULT_NOTE_EDITED``); nem com ``force`` quando faltam a sentinela ou o
  frontmatter, pois não haveria como preservar o que é do usuário. Com ``force`` e a parte
  gerada alterada, a nota antiga é copiada byte a byte para
  ``.prometeu/backup/<nome>.<AAAAMMDDTHHMMSSZ>.md`` **antes** de ser substituída: uma
  sentinela falsa (a real apagada e outra escrita adiante) nunca faz perder texto.
* **Nada é sobrescrito às cegas.** A nota nova entra por ``os.link`` (falha se já existe). A
  atualização prende o arquivo atual com um hardlink em ``.prometeu/``, confere que são os
  bytes que serviram de base, confere (a cada tentativa) que o nome ainda é o arquivo do
  hardlink — um editor que salva por ``rename`` força nova decisão —, faz o ``os.replace``
  e confere de novo, pelo hardlink (que segue apontando para o arquivo antigo), que ninguém
  gravou nele no meio: se gravou, o texto é copiado para ``.prometeu/backup/`` e o merge é
  refeito a partir dele. **Janelas que restam** (não há compare-and-swap de arquivo): um
  ``rename`` entre a última checagem de identidade e o ``replace``; uma gravação no lugar
  depois da releitura final.
* **Atômica.** O conteúdo vai para um temporário na mesma pasta, com ``fsync``, com o modo
  do arquivo antigo; o destino nunca fica pela metade. O temporário é sempre removido (uma
  falha ao removê-lo nunca esconde o erro de verdade) e os órfãos de processos mortos são
  varridos por ``VaultLayout.ensure``.
* **Diretório fixado.** No POSIX a pasta é aberta uma vez (sem seguir link) e todas as
  operações usam ``dir_fd``; no Windows a identidade da pasta é conferida antes de cada
  escrita. Ler ou escrever por link simbólico/junção é recusado, e uma pasta no lugar da
  nota também.
* **Bytes LF.** Tudo é escrito em bytes UTF-8, nunca no texto da plataforma.

Anexos são conferidos (existência, tamanho, SHA-256 e colisão com o que já está no vault)
**antes** de a nota ser publicada e gravados **depois** que ela é confirmada: uma falha da
nota não deixa anexo órfão, e republicar a mesma nota recria o anexo que o usuário apagou. O
existente igual é pulado e o diferente é ``VAULT_ID_COLLISION``.
"""

import errno
import hashlib
import os
import secrets
import stat
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from prometeu.document.contracts import ExportError, InputError, VaultConflictError
from prometeu.document.ingest import AttachmentRef, NotaMarkdown
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import SENTINEL, verify_generated_hash
from prometeu.vault.layout import INDEX_FOLDER, ROOT_FOLDER, VaultLayout, is_link

MAX_ATTACHMENT_BYTES = 64 * 1024 * 1024
MAX_NOTE_BYTES = 256 * 1024 * 1024
_MARKER = "\n" + SENTINEL + "\n"
_BINARY = getattr(os, "O_BINARY", 0)
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_WINDOWS = sys.platform == "win32"
# Respostas de quem não faz hardlink: sandbox, sistema de arquivos sem suporte ou outro volume.
_NO_HARDLINK = frozenset({errno.EPERM, errno.EACCES, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV})
_NO_FOLLOW = 1  # CLONE_NOFOLLOW
_REPLACE_ATTEMPTS = 8
_REPLACE_DELAY = 0.016  # dobra a cada tentativa: 7 esperas somam ~2 s
_ATTEMPTS = 2
_ROUNDS = 4
_BACKUP_FOLDER = "backup"
_WINDOWS_PATH_LIMIT = 259
_TAGS = "tags"
_EDITED = "VAULT_NOTE_EDITED"
_COLLISION = "VAULT_ID_COLLISION"
_ATTACHMENT = "VAULT_ATTACHMENT_INVALID"
_LOCKED = "VAULT_NOTE_LOCKED"
_UNSUPPORTED = "VAULT_FS_UNSUPPORTED"
_TOO_LONG = "VAULT_PATH_TOO_LONG"


class PublishStatus(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    UNCHANGED = "unchanged"


@dataclass(frozen=True, slots=True)
class PublishOutcome:
    status: PublishStatus
    relative_path: Path  # relativo à raiz do vault
    backups: tuple[Path, ...] = ()  # cópias gravadas em .prometeu/backup/, relativas à raiz

    @property
    def backup(self) -> Path | None:
        return self.backups[0] if self.backups else None

    @property
    def message(self) -> str:
        done = {
            PublishStatus.CREATED: "Nota criada",
            PublishStatus.UPDATED: "Nota atualizada",
            PublishStatus.UNCHANGED: "Nota já estava atualizada",
        }[self.status]
        text = f"{done}: {self.relative_path.as_posix()}."
        if self.backups:
            saved = ", ".join(path.as_posix() for path in self.backups)
            text += f" Backup da versão anterior em {saved}."
        return text


def _before_commit() -> None:
    """Somente testes: roda depois da decisão e antes da conferência final, para simular o
    usuário gravando no meio. Não faz nada em produção."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _outside(message: str = "Caminho fora do vault ou não permitido.") -> InputError:
    return InputError("VAULT_PATH_OUTSIDE", message)


def _conflict(code: str, message: str) -> VaultConflictError:
    return VaultConflictError(code, message)


def _is_too_long(error: OSError) -> bool:
    return getattr(error, "winerror", None) in (3, 206) or error.errno == errno.ENAMETOOLONG


def _too_long() -> InputError:
    return InputError(
        _TOO_LONG,
        "O caminho da nota ou do anexo é longo demais para o Windows; use uma pasta mais curta "
        "para o vault ou habilite LongPathsEnabled.",
    )


def _link_failure(error: OSError) -> InputError:
    if _is_too_long(error):
        return _too_long()
    return InputError(
        _UNSUPPORTED, "Este sistema de arquivos não permite publicar a nota de forma atômica."
    )


def _too_large() -> InputError:
    return InputError(
        "INPUT_TOO_LARGE",
        "A nota existente no vault excede o limite de leitura; nada foi lido nem sobrescrito.",
    )


def _long_paths_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem"
        ) as key:
            return bool(winreg.QueryValueEx(key, "LongPathsEnabled")[0])
    except (ImportError, OSError):
        return False


def _ensure_fits(paths: Iterable[Path], *, windows: bool | None = None) -> None:
    """No Windows sem ``LongPathsEnabled``, mais de 259 caracteres não abre."""
    if not (sys.platform == "win32" if windows is None else windows):
        return
    if all(len(str(path)) <= _WINDOWS_PATH_LIMIT for path in paths) or _long_paths_enabled():
        return
    raise _too_long()


def _clone(source_fd: int, source: str, target_fd: int, target: str) -> bool:
    """``clonefileat`` da Apple; ``False`` onde ele não existe ou a pasta também não o aceita."""
    if sys.platform not in ("darwin", "ios"):
        return False
    import ctypes

    function = ctypes.CDLL(None, use_errno=True).clonefileat
    function.argtypes = (
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint32,
    )
    if function(source_fd, os.fsencode(source), target_fd, os.fsencode(target), _NO_FOLLOW) == 0:
        return True
    code = ctypes.get_errno()
    if code in (errno.EEXIST, errno.ENOENT):
        raise OSError(code, os.strerror(code))
    return False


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

    def lstat(self, name: str) -> os.stat_result | None:
        try:
            if sys.platform == "win32":
                self._verify()
                return os.lstat(self.path / name)
            return os.lstat(name, dir_fd=self.fd)
        except FileNotFoundError:
            return None

    def is_read_only(self, name: str) -> bool:
        info = self.lstat(name)
        return info is not None and not info.st_mode & stat.S_IWRITE

    def _open_with_retry(self, name: str) -> int:
        """No Windows, abrir a nota enquanto outra publicação (ou o Obsidian) a troca dá
        ``PermissionError`` por alguns milissegundos (exclusão pendente): recua como
        ``_replace_with_retry``, ~2 s; se continua presa, ``VAULT_NOTE_LOCKED``."""
        for attempt in range(_REPLACE_ATTEMPTS):
            try:
                return self._open(name, os.O_RDONLY | _NONBLOCK)
            except PermissionError as error:
                if not _WINDOWS:
                    raise
                if attempt == _REPLACE_ATTEMPTS - 1:
                    raise _conflict(
                        _LOCKED, "A nota está aberta em outro programa; feche-a e tente de novo."
                    ) from error
                time.sleep(_REPLACE_DELAY * 2**attempt)
        raise AssertionError("inalcançável: a última tentativa devolve ou levanta")

    def _open_regular(self, name: str) -> int | None:
        """Descritor do arquivo regular ``name`` ou ``None`` se não existe."""
        info = self.lstat(name)
        if info is None:
            return None
        if is_link(info):
            raise _outside()
        if not stat.S_ISREG(info.st_mode):
            raise _outside(
                "O destino no vault não é um arquivo regular (é uma pasta ou outro tipo)."
            )
        try:
            fd = self._open_with_retry(name)
        except FileNotFoundError:
            return None
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.EMLINK):
                raise _outside() from error
            raise
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise _outside("O destino no vault não é um arquivo regular.")
        except BaseException:
            os.close(fd)
            raise
        return fd

    def read_with_mode(self, name: str, limit: int | None = None) -> tuple[bytes, int] | None:
        """Bytes e modo do arquivo ``name`` ou ``None``; acima de ``limit`` recusa."""
        cap = MAX_NOTE_BYTES if limit is None else limit
        fd = self._open_regular(name)
        if fd is None:
            return None
        try:
            info = os.fstat(fd)
            if info.st_size > cap:
                raise _too_large()
            chunks: list[bytes] = []
            total = 0
            while chunk := os.read(fd, 1024 * 1024):
                total += len(chunk)
                if total > cap:
                    raise _too_large()
                chunks.append(chunk)
            return b"".join(chunks), info.st_mode
        finally:
            os.close(fd)

    def read(self, name: str, limit: int | None = None) -> bytes | None:
        """Bytes do arquivo regular ``name`` ou ``None`` se não existe."""
        found = self.read_with_mode(name, limit)
        return None if found is None else found[0]

    def digest(self, name: str) -> str | None:
        """SHA-256 do arquivo regular ``name`` (lido em blocos) ou ``None`` se não existe."""
        fd = self._open_regular(name)
        if fd is None:
            return None
        try:
            digest = hashlib.sha256()
            while chunk := os.read(fd, 1024 * 1024):
                digest.update(chunk)
            return digest.hexdigest()
        finally:
            os.close(fd)

    def write_temporary(self, base: str, data: bytes, mode: int | None = None) -> str:
        """Grava ``data`` num temporário novo (``O_EXCL``) com ``fsync``; devolve o nome.

        ``mode`` (o do arquivo que será substituído) só vale onde existe ``fchmod``."""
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
            if mode is not None and hasattr(os, "fchmod"):
                os.fchmod(fd, stat.S_IMODE(mode))
            os.fsync(fd)
        except BaseException:
            os.close(fd)
            self.discard(name)
            raise
        os.close(fd)
        return name

    def link(self, source: str, destination: str, *, into: "_Pinned | None" = None) -> bool:
        """Hardlink de ``source`` (nesta pasta) para ``destination`` (em ``into``, se dado).

        ``False`` se virou um clone: nos sistemas da Apple, uma pasta que não aceita hardlink
        (como as de outro aplicativo no iPhone) recebe uma cópia feita pelo sistema de arquivos,
        também atômica e que também falha se o destino já existe, mas é outro arquivo."""
        target = into or self
        if sys.platform == "win32":
            self._verify()
            target._verify()
            os.link(self.path / source, target.path / destination)
        else:
            try:
                os.link(
                    source,
                    destination,
                    src_dir_fd=self.fd,
                    dst_dir_fd=target.fd,
                    follow_symlinks=False,
                )
            except OSError as error:
                if error.errno not in _NO_HARDLINK or self.fd is None or target.fd is None:
                    raise
                if not _clone(self.fd, source, target.fd, destination):
                    raise
                return False
        return True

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

    def discard(self, name: str) -> None:
        """Remove um temporário sem nunca levantar: a limpeza não esconde o erro de verdade."""
        with suppress(OSError):
            self.unlink(name)

    def sync(self) -> None:
        if self.fd is not None:
            with suppress(OSError):
                os.fsync(self.fd)  # alguns sistemas de arquivos não sincronizam diretório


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
        if _is_too_long(error):
            raise _too_long() from error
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
    backup: bool = False  # parte gerada editada (com ``force``) ou nota em CRLF/BOM


def _to_lf_until_user_section(text: str) -> str:
    """Sem BOM e com LF da primeira linha até a sentinela, inclusive; abaixo dela a seção do
    usuário fica byte a byte (CRLF dele inclusive). Sem sentinela, a nota toda."""
    lines = text.removeprefix("\ufeff").split("\n")
    end = next((i for i, line in enumerate(lines) if line.rstrip("\r") == SENTINEL), len(lines))
    head = [line.removesuffix("\r") for line in lines[: end + 1]]
    return "\n".join(head + lines[end + 1 :])


def _decide(existing: bytes | None, note: NotaMarkdown, force: bool) -> _Plan:
    new_bytes = note.text.encode("utf-8")
    if existing is None:
        return _Plan(PublishStatus.CREATED, None, new_bytes)
    try:
        raw_text = existing.decode("utf-8")
        # git autocrlf, OneDrive ou outro editor podem regravar com CRLF ou BOM: lê em LF;
        # se for preciso reescrever, o original vai antes para o backup
        old_text = _to_lf_until_user_section(raw_text)
        header = frontmatter.parse_tolerant(old_text)
    except (UnicodeDecodeError, ExportError):
        raise _conflict(
            _EDITED, "A nota existente não tem frontmatter legível; nada foi sobrescrito."
        ) from None
    new_meta, new_body = frontmatter.parse(note.text)
    generic = new_meta.get("tipo") != "documento"  # nota de entidade: identificada pelo id
    if generic:
        collides = header.data.get("tipo") != new_meta.get("tipo") or header.data.get(
            "id"
        ) != new_meta.get("id")
    else:
        collides = _nested(header.data, "origem", "sha256") != _nested(new_meta, "origem", "sha256")
    if collides:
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
    if generic:
        same_version = header.data.get("gerado_sha256") == new_meta.get("gerado_sha256")
    else:
        same_version = _nested(header.data, "conversor", "versao") == _nested(
            new_meta, "conversor", "versao"
        )
    if intact and same_version:
        return _Plan(PublishStatus.UNCHANGED, existing, existing)
    cut = header.body.find(_MARKER)
    if cut < 0:
        raise _conflict(
            _EDITED, "A nota existente não tem a sentinela da seção do usuário; nada foi escrito."
        )
    generated = new_body[: new_body.index(_MARKER) + len(_MARKER)]
    user_part = header.body[cut + len(_MARKER) :]
    merged = _merged_header(new_meta, header.user) + generated + user_part
    converted = old_text != raw_text
    return _Plan(
        PublishStatus.UPDATED, existing, merged.encode("utf-8"), backup=not intact or converted
    )


def _merged_header(new_meta: dict[str, Any], user: tuple[tuple[str, tuple[str, ...]], ...]) -> str:
    """Frontmatter novo + as chaves do usuário recolocadas linha a linha.

    ``tags``: lista fica lista, texto vira ``[texto]``; qualquer outra coisa (número,
    booleano, forma que o leitor não entende, chave repetida) volta exatamente como estava."""
    meta = dict(new_meta)
    entries = [lines for key, lines in user if key == _TAGS]
    raw = False
    if not entries:
        meta[_TAGS] = []
    elif len(entries) > 1:
        raw = True
    else:
        try:
            value = frontmatter.parse_value(entries[0], _TAGS)
        except ExportError:
            value = None
        if isinstance(value, str):
            meta[_TAGS] = [value]
        elif isinstance(value, list):
            meta[_TAGS] = value
        else:
            raw = True
    if raw:
        meta.pop(_TAGS, None)
    rendered = frontmatter.render(meta)
    extra = "".join(line + "\n" for key, lines in user if raw or key != _TAGS for line in lines)
    fence = "---\n"
    return rendered[: -len(fence)] + extra + fence


def _nested(meta: dict[str, Any], key: str, inner: str) -> object:
    value = meta.get(key)
    return value.get(inner) if isinstance(value, dict) else None


# --- anexos ------------------------------------------------------------------------------


def _read_staged(directory: Path, ref: AttachmentRef) -> bytes:
    path = directory / ref.name
    try:
        flags = os.O_RDONLY | _BINARY | _NOFOLLOW | _NONBLOCK
        fd = os.open(path, flags)
    except OSError as error:
        raise _conflict(_ATTACHMENT, "Anexo em preparo ausente ou ilegível.") from error
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_ATTACHMENT_BYTES:
            raise _conflict(_ATTACHMENT, "Anexo em preparo inválido ou grande demais.")
        chunks: list[bytes] = []
        total = 0
        while chunk := os.read(fd, 1024 * 1024):
            total += len(chunk)
            if total > MAX_ATTACHMENT_BYTES:
                raise _conflict(_ATTACHMENT, "Anexo em preparo inválido ou grande demais.")
            chunks.append(chunk)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if hashlib.sha256(data).hexdigest() != ref.sha256:
        raise _conflict(_ATTACHMENT, "Anexo em preparo não confere com o SHA-256 declarado.")
    return data


def _check_attachments(layout: VaultLayout, note: NotaMarkdown, staging: Path) -> None:
    """Antes de qualquer escrita: os anexos em preparo valem e não colidem com o vault."""
    for ref in note.attachments:
        _read_staged(staging, ref)
    stem = note.filename.removesuffix(".md")
    if not layout.directory(ROOT_FOLDER, "anexos", stem).is_dir():
        return
    with _pinned(layout, ROOT_FOLDER, "anexos", stem) as folder:
        for ref in note.attachments:
            found = folder.digest(ref.name)
            if found is not None and found != ref.sha256:
                raise _conflict(_COLLISION, "Já existe um anexo diferente com o mesmo nome.")


def _publish_attachments(layout: VaultLayout, note: NotaMarkdown, staging: Path) -> None:
    if not note.attachments:
        return
    stem = note.filename.removesuffix(".md")
    with _pinned(layout, ROOT_FOLDER, "anexos", stem, create=True) as folder:
        for ref in note.attachments:
            data = _read_staged(staging, ref)
            for _ in range(_ATTEMPTS):
                found = folder.digest(ref.name)
                if found is not None:
                    if found != ref.sha256:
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
                    raise _link_failure(error) from error
                finally:
                    folder.discard(temporary)
            else:
                raise _conflict(_COLLISION, "Anexo criado por outra operação durante a publicação.")
        folder.sync()


# --- nota --------------------------------------------------------------------------------


def _same_file(folder: _Pinned, name: str, index: _Pinned, held: str) -> bool:
    """``name`` ainda é o arquivo que o hardlink ``held`` guarda? Um editor que salva por
    rename troca o arquivo do nome; sem esta checagem a troca seguinte apagaria o texto.
    Sistema de arquivos sem identidade (``st_ino`` 0) não tem como responder: segue."""
    current, guarded = folder.lstat(name), index.lstat(held)
    if current is None or guarded is None:
        return False
    if not guarded.st_ino:
        return True
    return (current.st_dev, current.st_ino) == (guarded.st_dev, guarded.st_ino)


def _replace_with_retry(
    folder: _Pinned, temporary: str, name: str, unchanged: Callable[[], bool]
) -> bool:
    """No Windows o Obsidian pode estar com o arquivo aberto: recuo exponencial, ~2 s.
    ``False`` (nada trocado) se ``unchanged`` disser que o destino mudou antes da troca."""
    for attempt in range(_REPLACE_ATTEMPTS):
        if not unchanged():
            return False
        try:
            folder.replace(temporary, name)
            return True
        except PermissionError as error:
            if folder.is_read_only(name):
                raise _read_only() from error
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise _conflict(
                    _LOCKED, "A nota está aberta em outro programa; feche-a e tente de novo."
                ) from error
            time.sleep(_REPLACE_DELAY * 2**attempt)
    return False  # inalcançável: a última tentativa devolve ou levanta


def _read_only() -> VaultConflictError:
    return _conflict(_LOCKED, "A nota é somente leitura; remova esse atributo para atualizá-la.")


def _save_backup(layout: VaultLayout, name: str, data: bytes) -> Path:
    """Copia ``data`` para ``.prometeu/backup/<nome>.<UTC>.md``: atômico e sem sobrescrever."""
    stem = name.removesuffix(".md")
    with _pinned(layout, INDEX_FOLDER, _BACKUP_FOLDER, create=True) as folder:
        temporary = folder.write_temporary(name, data)
        try:
            stamp = _utcnow().strftime("%Y%m%dT%H%M%SZ")
            for number in range(1000):
                suffix = "" if number == 0 else f"-{number}"
                candidate = f"{stem}.{stamp}{suffix}.md"
                try:
                    folder.link(temporary, candidate)
                except FileExistsError:
                    continue
                except OSError as error:
                    raise _link_failure(error) from error
                folder.sync()
                return Path(INDEX_FOLDER) / _BACKUP_FOLDER / candidate
            raise _conflict(_EDITED, "Backups demais com o mesmo horário; nada foi sobrescrito.")
        finally:
            folder.discard(temporary)


def _longest_paths(layout: VaultLayout, note: NotaMarkdown, path: Path) -> list[Path]:
    token = "0" * 12
    stem = note.filename.removesuffix(".md")
    index = layout.root / INDEX_FOLDER
    found = [
        path.parent / f".{note.filename}.{token}.tmp",
        index / f".{note.filename}.{token}.tmp",
        index / _BACKUP_FOLDER / f".{note.filename}.{token}.tmp",
        index / _BACKUP_FOLDER / f"{stem}.{'0' * 16}-999.md",
    ]
    attachments = layout.root / ROOT_FOLDER / "anexos" / stem
    found += [attachments / f".{ref.name}.{token}.tmp" for ref in note.attachments]
    return found


def publish_document(
    layout: VaultLayout,
    note: NotaMarkdown,
    attachments_dir: Path | None,
    *,
    force: bool = False,
    subject: str | None = None,
) -> PublishOutcome:
    """Publica ``note`` em ``prometeu/documentos/`` ou ``prometeu/documentos/<subject>/``;
    ``attachments_dir`` é a pasta de preparo dos anexos citados (``None`` não publica anexos).

    Nota que já existe fica onde está (inclusive se o usuário a moveu de assunto): o
    ``subject`` só decide o lugar de uma nota nova.
    """
    where = layout.find_document(note.filename)
    if where is None:
        where = subject or ""
    return publish_note(
        layout, "documentos", note, attachments_dir, force=force, subfolder=where or None
    )


def publish_note(
    layout: VaultLayout,
    folder: str,
    note: NotaMarkdown,
    attachments_dir: Path | None = None,
    *,
    force: bool = False,
    subfolder: str | None = None,
) -> PublishOutcome:
    """Publica ``note`` em ``prometeu/<folder>/[<subfolder>/]`` com todas as garantias do módulo.

    ``folder`` é uma das pastas de ``VaultLayout`` (``documentos``, ``normas``...); quem
    chama decide quais lhe cabem (o indexador só usa as cinco de entidade). Uma nota de
    ``tipo: documento`` é decidida como sempre (mesma origem e mesma versão do conversor).
    Qualquer outro ``tipo`` (nota de entidade, gerada pelo indexador) é identificado pelo
    ``id``: outro ``id`` no mesmo nome é ``VAULT_ID_COLLISION`` e a nota só é reescrita se o
    ``gerado_sha256`` novo for diferente (a nota gerada não carrega versão do conversor).
    """
    # valida a pasta, a subpasta, o nome e o caminho
    path = layout.note_path(folder, note.filename, subfolder)
    parts = (folder,) if subfolder is None else (folder, subfolder)
    relative = Path(ROOT_FOLDER, *parts, note.filename)
    _ensure_fits([path, *_longest_paths(layout, note, path)])
    try:
        return _publish(layout, parts, note, attachments_dir, force, relative)
    except OSError as error:
        if _is_too_long(error):
            raise _too_long() from error
        raise


def _publish(
    layout: VaultLayout,
    parts: tuple[str, ...],
    note: NotaMarkdown,
    staging: Path | None,
    force: bool,
    relative: Path,
) -> PublishOutcome:
    name = note.filename
    backups: list[Path] = []
    # A subpasta de assunto é criada aqui; as pastas de ``FOLDERS`` já vêm de ``ensure``.
    with _pinned(layout, ROOT_FOLDER, *parts, create=len(parts) > 1) as folder:
        plan = _decide(folder.read(name), note, force)
        if staging is not None:
            _check_attachments(layout, note, staging)  # antes de qualquer escrita
        status = plan.status
        if status is not PublishStatus.UNCHANGED:
            status = _commit_rounds(layout, folder, note, plan, force, backups)
    if staging is not None:
        _publish_attachments(layout, note, staging)  # só depois de a nota estar confirmada
    return PublishOutcome(status, relative, tuple(backups))


def _commit_rounds(
    layout: VaultLayout,
    folder: _Pinned,
    note: NotaMarkdown,
    plan: _Plan,
    force: bool,
    backups: list[Path],
) -> PublishStatus:
    name = note.filename
    fresh = True
    with _pinned(layout, INDEX_FOLDER, create=True) as index:
        for _ in range(_ROUNDS):
            if not fresh:
                plan = _decide(folder.read(name), note, force)
                if plan.status is PublishStatus.UNCHANGED:
                    return plan.status
            fresh = False
            _before_commit()
            step = _commit(layout, folder, index, note, plan, force, backups)
            if step == "done":
                return plan.status
            if isinstance(step, _Plan):
                plan, fresh = step, True
    raise _conflict(_EDITED, "A nota foi alterada durante a publicação; nada foi sobrescrito.")


def _commit(
    layout: VaultLayout,
    folder: _Pinned,
    index: _Pinned,
    note: NotaMarkdown,
    plan: _Plan,
    force: bool,
    backups: list[Path],
) -> "_Plan | Literal['done', 'redecide']":
    """``'done'`` se publicou; ``'redecide'`` se o destino mudou e é preciso decidir de novo;
    um ``_Plan`` se o usuário gravou durante a troca e o merge foi refeito a partir do que ele
    escreveu."""
    name = note.filename
    if plan.existing is None:
        temporary = folder.write_temporary(name, plan.data)
        try:
            try:
                folder.link(temporary, name)
            except FileExistsError:
                return "redecide"
            except OSError as error:
                raise _link_failure(error) from error
            folder.sync()
            return "done"
        finally:
            folder.discard(temporary)
    if sys.platform == "win32" and folder.is_read_only(name):
        raise _read_only()  # o hardlink de um arquivo somente leitura nem poderia ser removido
    held = f".{name}.{secrets.token_hex(6)}.tmp"
    try:
        same = folder.link(name, held, into=index)
    except FileNotFoundError:
        return "redecide"
    except OSError as error:
        raise _link_failure(error) from error
    try:
        current = index.read_with_mode(held)
        if current is None or current[0] != plan.existing:
            return "redecide"
        base = hashlib.sha256(plan.existing).hexdigest()

        def unchanged() -> bool:
            # Um clone não tem a identidade do original: aí quem responde é o conteúdo.
            return _same_file(folder, name, index, held) if same else folder.digest(name) == base

        temporary = folder.write_temporary(name, plan.data, current[1])
        try:
            if plan.backup:
                backups.append(_save_backup(layout, name, plan.existing))
            if not _replace_with_retry(folder, temporary, name, unchanged):
                return "redecide"
        finally:
            folder.discard(temporary)
        folder.sync()
        after = index.read(held)  # o arquivo antigo, que o hardlink manteve vivo
        if after is None or after == plan.existing:
            return "done"
        saved = _save_backup(layout, name, after)  # o que o usuário gravou nunca se perde
        backups.append(saved)
        try:
            again = _decide(after, note, force)
        except VaultConflictError as error:
            raise _conflict(
                _EDITED,
                "O texto gravado durante a publicação não pôde ser mesclado; "
                f"a cópia está em {saved.as_posix()}.",
            ) from error
        if again.data == plan.data:
            return "done"
        return _Plan(PublishStatus.UPDATED, plan.data, again.data)
    finally:
        index.discard(held)


__all__ = ["PublishOutcome", "PublishStatus", "publish_document", "publish_note"]
