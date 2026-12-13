"""Escrita determinística de ZIP para os geradores sintéticos (só stdlib)."""

from __future__ import annotations

import zipfile
from collections.abc import Iterable
from pathlib import Path

ZIP_DATE = (1980, 1, 1, 0, 0, 0)
_BLOCK = 1024 * 1024
MIB = 1024 * 1024


def zip_info(name: str, compress_type: int = zipfile.ZIP_DEFLATED) -> zipfile.ZipInfo:
    """``ZipInfo`` com data, sistema e permissões fixos: o mesmo conteúdo gera os mesmos bytes."""
    info = zipfile.ZipInfo(name, ZIP_DATE)
    info.compress_type = compress_type
    info.create_system = 3
    info.external_attr = 0o644 << 16
    return info


def write_zip(
    path: Path,
    entries: Iterable[tuple[str, bytes]],
    *,
    stored: frozenset[str] = frozenset(),
) -> Path:
    """Grava as entradas na ordem dada; as de ``stored`` ficam sem compressão."""
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries:
            kind = zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED
            archive.writestr(zip_info(name, kind), data)
    return path


def add_zero_entry(archive: zipfile.ZipFile, name: str, size: int) -> None:
    """Entrada de ``size`` bytes zero em blocos: pequena em disco, grande ao descompactar."""
    block = bytes(_BLOCK)
    with archive.open(zip_info(name), "w", force_zip64=True) as stream:
        for _ in range(size // _BLOCK):
            stream.write(block)
        stream.write(bytes(size % _BLOCK))
