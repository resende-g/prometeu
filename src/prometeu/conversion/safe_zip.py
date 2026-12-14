"""Leitura defensiva de ZIP: valida a central directory e lê com teto de bytes reais.

Todo erro vira ``ExtractionError("ZIP_LIMIT", ...)`` com mensagem fixa: nomes de entrada
e conteúdo do arquivo nunca entram nas mensagens.
"""

from __future__ import annotations

import re
import stat
import struct
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import IO

from prometeu.document.contracts import ExtractionError

_CHUNK = 64 * 1024
_CENTRAL_SIGNATURE = b"PK\x01\x02"
_CENTRAL_HEADER = struct.Struct("<4s6H3L5H2L")  # 46 bytes
_UTF8_FLAG = 0x800
_ENCRYPTED_FLAG = 0x1
_DRIVE = re.compile(r"^[A-Za-z]:")
_RESERVED = re.compile(
    r"^(?:con|prn|aux|nul|com[1-9\u00b9\u00b2\u00b3]|lpt[1-9\u00b9\u00b2\u00b3])$"
)
_UNICODE_PATH_EXTRA = 0x7075  # Info-ZIP Unicode Path: outros extratores usam este nome
_EXTRA_HEADER = struct.Struct("<HH")
_RATIO_FLOOR = 4096  # abaixo disso a razão não tem relevância (e evita divisão por zero)


@dataclass(frozen=True, slots=True)
class ZipLimits:
    max_entries: int = 2000
    max_total_bytes: int = 200 * 1024 * 1024
    max_entry_bytes: int = 50 * 1024 * 1024
    max_ratio: int = 100


def _refuse(message: str) -> ExtractionError:
    return ExtractionError("ZIP_LIMIT", message)


def _raw_names(handle: IO[bytes], archive: zipfile.ZipFile) -> list[str]:
    """Lê os nomes direto da central directory.

    O ``zipfile`` normaliza ``\\`` (no Windows) e trunca no NUL, o que esconderia nomes
    hostis; por isso a validação usa os bytes originais.
    """
    names: list[str] = []
    handle.seek(archive.start_dir)
    for _ in range(len(archive.infolist())):
        header = handle.read(_CENTRAL_HEADER.size)
        if len(header) != _CENTRAL_HEADER.size:
            raise _refuse("Diretório central do ZIP inconsistente.")
        fields = _CENTRAL_HEADER.unpack(header)
        if fields[0] != _CENTRAL_SIGNATURE:
            raise _refuse("Diretório central do ZIP inconsistente.")
        flags, name_length, extra_length, comment_length = (
            fields[3],
            fields[10],
            fields[11],
            fields[12],
        )
        raw = handle.read(name_length)
        if len(raw) != name_length:
            raise _refuse("Diretório central do ZIP inconsistente.")
        extra = handle.read(extra_length)
        if len(extra) != extra_length:
            raise _refuse("Diretório central do ZIP inconsistente.")
        handle.seek(comment_length, 1)
        encoding = "utf-8" if flags & _UTF8_FLAG else "cp437"
        try:
            name = raw.decode(encoding)
        except UnicodeDecodeError:
            raise _refuse("Entrada do ZIP com nome inválido.") from None
        _check_unicode_path(name, extra)
        names.append(name)
    return names


def _check_unicode_path(name: str, extra: bytes) -> None:
    """Recusa a entrada cujo extra Unicode Path (0x7075) aponta para outro nome.

    O ``zipfile`` só aplica esse extra a partir do Python 3.12; 7-Zip e Info-ZIP o
    aplicam sempre. A checagem é própria para não depender da versão do Python.
    """
    offset = 0
    while offset + _EXTRA_HEADER.size <= len(extra):
        header_id, size = _EXTRA_HEADER.unpack_from(extra, offset)
        offset += _EXTRA_HEADER.size
        data = extra[offset : offset + size]
        offset += size
        if header_id != _UNICODE_PATH_EXTRA:
            continue
        if len(data) != size or size < 5:
            raise _refuse("Entrada do ZIP com nome divergente.")
        try:
            alias = data[5:].decode("utf-8")
        except UnicodeDecodeError:
            raise _refuse("Entrada do ZIP com nome divergente.") from None
        if alias != name:
            raise _refuse("Entrada do ZIP com nome divergente.")


def _check_name(name: str) -> None:
    if (
        not name
        or "\x00" in name
        or "\\" in name
        or ":" in name
        or name.startswith("/")
        or _DRIVE.match(name)
    ):
        raise _refuse("Entrada do ZIP com caminho inseguro.")
    # diretório: uma única barra final é permitida
    segments = name.removesuffix("/").split("/")
    for segment in segments:
        stem = segment.split(".", 1)[0].casefold()
        if segment in ("", ".", "..") or segment.endswith((".", " ")) or _RESERVED.match(stem):
            raise _refuse("Entrada do ZIP com caminho inseguro.")


def _dedup_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


class SafeZip:
    def __init__(self, source: str | Path | IO[bytes], limits: ZipLimits) -> None:
        """``source``: caminho ou arquivo binário já aberto e posicionável (o chamador o fecha)."""
        self._source = Path(source) if isinstance(source, (str, Path)) else source
        self._limits = limits
        self._owns_handle = isinstance(self._source, Path)
        self._handle: IO[bytes] | None = None
        self._archive: zipfile.ZipFile | None = None
        self._infos: dict[str, zipfile.ZipInfo] = {}
        self._names: tuple[str, ...] = ()
        self._read_total = 0

    def __enter__(self) -> SafeZip:
        try:
            self._open()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        if self._archive is not None:
            self._archive.close()
            self._archive = None
        if self._handle is not None:
            if self._owns_handle:
                self._handle.close()
            self._handle = None

    def names(self) -> tuple[str, ...]:
        return self._names

    def _open(self) -> None:
        try:
            source = self._source
            self._handle = source.open("rb") if isinstance(source, Path) else source
            self._archive = zipfile.ZipFile(self._handle)
            self._validate(self._handle, self._archive)
        except ExtractionError:
            raise
        except (zipfile.BadZipFile, OSError, EOFError, ValueError, zlib.error, struct.error):
            raise _refuse("Arquivo ZIP inválido ou ilegível.") from None

    def _validate(self, handle: IO[bytes], archive: zipfile.ZipFile) -> None:
        limits = self._limits
        infos = archive.infolist()
        if len(infos) > limits.max_entries:
            raise _refuse("ZIP com entradas demais.")
        raw_names = _raw_names(handle, archive)
        total = 0
        seen: set[str] = set()
        by_name: dict[str, zipfile.ZipInfo] = {}
        for raw, info in zip(raw_names, infos, strict=True):
            _check_name(raw)
            _check_name(info.filename)
            if raw != info.filename:
                # o ``zipfile`` trocou o nome (extra Unicode Path 0x7075, por exemplo):
                # outro extrator veria um nome diferente do validado
                raise _refuse("Entrada do ZIP com nome divergente.")
            key = _dedup_key(raw)
            if key in seen:
                raise _refuse("ZIP com entradas duplicadas.")
            seen.add(key)
            if info.flag_bits & _ENCRYPTED_FLAG:
                raise _refuse("ZIP criptografado não é suportado.")
            if info.create_system == 3 and stat.S_ISLNK(info.external_attr >> 16):
                raise _refuse("ZIP com link simbólico não é suportado.")
            if info.file_size > limits.max_entry_bytes:
                raise _refuse("Entrada do ZIP excede o tamanho máximo.")
            if info.file_size >= _RATIO_FLOOR and (
                info.compress_size == 0 or info.file_size / info.compress_size > limits.max_ratio
            ):
                raise _refuse("Taxa de compressão do ZIP suspeita.")
            total += info.file_size
            if total > limits.max_total_bytes:
                raise _refuse("ZIP excede o tamanho descompactado máximo.")
            by_name[info.filename] = info
        self._infos = by_name
        self._names = tuple(sorted(by_name))

    def read(self, name: str, *, max_bytes: int) -> bytes:
        """Lê a entrada contando os bytes realmente descompactados (não o cabeçalho)."""
        archive = self._archive
        info = self._infos.get(name)
        if archive is None or info is None:
            raise _refuse("Entrada do ZIP inexistente.")
        remaining = max(self._limits.max_total_bytes - self._read_total, 0)
        ceiling = min(max_bytes, self._limits.max_entry_bytes, remaining)
        chunks: list[bytes] = []
        count = 0
        try:
            with archive.open(info) as stream:
                while True:
                    chunk = stream.read(min(_CHUNK, ceiling - count + 1))
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > ceiling:
                        if ceiling == remaining:
                            raise _refuse("Leituras do ZIP excedem o tamanho descompactado máximo.")
                        raise _refuse("Entrada do ZIP excede o tamanho máximo.")
                    chunks.append(chunk)
        except ExtractionError:
            raise
        except (
            zipfile.BadZipFile,
            OSError,
            EOFError,
            ValueError,
            zlib.error,
            RuntimeError,
            NotImplementedError,
        ):
            raise _refuse("Entrada do ZIP corrompida ou inconsistente.") from None
        self._read_total += count
        return b"".join(chunks)
