"""Gerador de EPUB 2/3 sintético e determinístico, só com a stdlib.

Também produz variantes hostis para os testes de segurança. Nenhum documento real.
"""

from __future__ import annotations

import stat
import warnings
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

from tests.support.archive import MIB, add_zero_entry, write_zip, zip_info

HostileKind = Literal[
    "zip_bomb",
    "path_traversal",
    "absolute_path",
    "dtd",
    "external_entity",
    "no_container",
    "encryption",
    "fixed_layout",
    "oversized_entry",
    "encrypted_entry",
    "symlink",
    "duplicate_name",
    "stylesheet_pi",
    "deep_xml",
]

_XHTML_NS = "http://www.w3.org/1999/xhtml"
_OPF_NS = "http://www.idpf.org/2007/opf"
_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}
_CONTAINER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="EPUB/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>'
)
_DRM = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
    'xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
    '<enc:EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc"/>'
    '<enc:CipherData><enc:CipherReference URI="EPUB/c1.xhtml"/></enc:CipherData>'
    "</enc:EncryptedData></encryption>"
)


@dataclass(frozen=True)
class EpubChapter:
    filename: str  # "c1.xhtml"
    body: str  # XHTML dentro de <body>


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="http://www.idpf.org/2007/ops">'
        f"<head><title>{escape(title)}</title></head><body>{body}</body></html>"
    )


def _media_type(name: str) -> str:
    return _MEDIA_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")


def _opf(
    chapters: Sequence[EpubChapter],
    images: Mapping[str, bytes],
    *,
    title: str,
    language: str,
    author: str | None,
    version: str,
    fixed_layout: bool,
) -> str:
    epub3 = version.startswith("3")
    meta = [
        f"<dc:title>{escape(title)}</dc:title>",
        f"<dc:language>{escape(language)}</dc:language>",
        '<dc:identifier id="uid">urn:uuid:00000000-0000-4000-8000-000000000000</dc:identifier>',
    ]
    if author is not None:
        meta.append(f"<dc:creator>{escape(author)}</dc:creator>")
    if epub3:
        meta.append('<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>')
        if fixed_layout:
            meta.append('<meta property="rendition:layout">pre-paginated</meta>')
    items = (
        ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>']
        if epub3
        else ['<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>']
    )
    spine = []
    for index, chapter in enumerate(chapters, start=1):
        items.append(
            f'<item id="c{index}" href="{escape(chapter.filename)}" '
            'media-type="application/xhtml+xml"/>'
        )
        spine.append(f'<itemref idref="c{index}"/>')
    for index, name in enumerate(images, start=1):
        items.append(
            f'<item id="img{index}" href="{escape(name)}" media-type="{_media_type(name)}"/>'
        )
    toc = ' toc="ncx"' if not epub3 else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<package xmlns="{_OPF_NS}" version="{version}" unique-identifier="uid">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">{"".join(meta)}</metadata>'
        f"<manifest>{''.join(items)}</manifest><spine{toc}>{''.join(spine)}</spine></package>"
    )


def _nav(chapters: Sequence[EpubChapter]) -> str:
    entries = "".join(
        f'<li><a href="{escape(c.filename)}">Capítulo {i}</a></li>'
        for i, c in enumerate(chapters, start=1)
    )
    return _xhtml("Sumário", f'<nav epub:type="toc"><ol>{entries}</ol></nav>')


def _ncx(chapters: Sequence[EpubChapter], title: str) -> str:
    points = "".join(
        f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>Capítulo {i}</text></navLabel>'
        f'<content src="{escape(c.filename)}"/></navPoint>'
        for i, c in enumerate(chapters, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        '<head><meta name="dtb:uid" content="urn:uuid:00000000-0000-4000-8000-000000000000"/>'
        f"</head><docTitle><text>{escape(title)}</text></docTitle><navMap>{points}</navMap></ncx>"
    )


def _entries(
    chapters: Sequence[EpubChapter],
    *,
    title: str,
    language: str,
    author: str | None,
    version: str,
    fixed_layout: bool,
    encryption_xml: str | None,
    images: Mapping[str, bytes],
    container: str | None = _CONTAINER,
) -> list[tuple[str, bytes]]:
    epub3 = version.startswith("3")
    entries: list[tuple[str, bytes]] = [("mimetype", b"application/epub+zip")]
    if container is not None:
        entries.append(("META-INF/container.xml", container.encode()))
    if encryption_xml is not None:
        entries.append(("META-INF/encryption.xml", encryption_xml.encode()))
    opf = _opf(
        chapters,
        images,
        title=title,
        language=language,
        author=author,
        version=version,
        fixed_layout=fixed_layout,
    )
    entries.append(("EPUB/content.opf", opf.encode()))
    if epub3:
        entries.append(("EPUB/nav.xhtml", _nav(chapters).encode()))
    else:
        entries.append(("EPUB/toc.ncx", _ncx(chapters, title).encode()))
    for index, chapter in enumerate(chapters, start=1):
        entries.append(
            (f"EPUB/{chapter.filename}", _xhtml(f"Capítulo {index}", chapter.body).encode())
        )
    entries.extend((f"EPUB/{name}", data) for name, data in images.items())
    return entries


def write_epub(
    path: Path,
    chapters: Sequence[EpubChapter],
    *,
    title: str = "Livro sintético",
    language: str = "pt-BR",
    author: str | None = "Autora fictícia",
    version: str = "3.0",
    fixed_layout: bool = False,
    encryption_xml: str | None = None,
    images: Mapping[str, bytes] | None = None,
) -> Path:
    """EPUB válido: ``mimetype`` primeiro e sem compressão; mesmos argumentos, mesmos bytes."""
    entries = _entries(
        chapters,
        title=title,
        language=language,
        author=author,
        version=version,
        fixed_layout=fixed_layout,
        encryption_xml=encryption_xml,
        images=images or {},
    )
    return write_zip(path, entries, stored=frozenset({"mimetype"}))


_BASE = (EpubChapter("c1.xhtml", "<h1>Título</h1><p>Texto sintético.</p>"),)
_BOMB_SIZE = 60 * MIB
_OVERSIZED = 51 * MIB  # acima do limite padrão de 50 MiB por entrada


def _defaults(**overrides: object) -> dict[str, object]:
    options: dict[str, object] = {
        "title": "Livro sintético",
        "language": "pt-BR",
        "author": "Autora fictícia",
        "version": "3.0",
        "fixed_layout": False,
        "encryption_xml": None,
        "images": {},
    }
    options.update(overrides)
    return options


def _replace_chapter(
    entries: Sequence[tuple[str, bytes]], prefix: bytes | None, *, depth: int = 0
) -> list[tuple[str, bytes]]:
    """Reescreve ``EPUB/c1.xhtml``: instrução antes da raiz, ou ``depth`` divs aninhados."""
    result: list[tuple[str, bytes]] = []
    for name, data in entries:
        if name == "EPUB/c1.xhtml":
            if prefix is not None:
                _, body = data.split(b"\n", 1)
                data = data.split(b"\n", 1)[0] + b"\n" + prefix + body
            else:
                data = data.replace(b"<p>", b"<div>" * depth + b"<p>", 1)
                data = data.replace(b"</p>", b"</p>" + b"</div>" * depth, 1)
        result.append((name, data))
    return result


def _write_with_extra(
    path: Path,
    entries: Sequence[tuple[str, bytes]],
    *,
    zero_entry: tuple[str, int] | None = None,
    flag_bits: int = 0,
    symlink: tuple[str, bytes] | None = None,
) -> Path:
    with warnings.catch_warnings(), zipfile.ZipFile(path, "w") as archive:
        warnings.simplefilter("ignore", UserWarning)  # nome duplicado é de propósito
        for name, data in entries:
            kind = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            archive.writestr(zip_info(name, kind), data)
        if symlink is not None:
            link = zip_info(symlink[0])
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, symlink[1])
        if zero_entry is not None:
            add_zero_entry(archive, *zero_entry)
    if flag_bits:
        _set_flag_bits(path, b"EPUB/c1.xhtml", flag_bits)
    return path


def _set_flag_bits(path: Path, name: bytes, bits: int) -> None:
    """Liga ``bits`` nos cabeçalhos local e central da entrada (o ``zipfile`` os zera)."""
    raw = bytearray(path.read_bytes())
    for signature, name_offset, flags_offset in ((b"PK\x03\x04", 30, 6), (b"PK\x01\x02", 46, 8)):
        at = raw.rfind(signature + b"")
        while at != -1:
            if bytes(raw[at + name_offset : at + name_offset + len(name)]) == name:
                raw[at + flags_offset] |= bits
                break
            at = raw.rfind(signature, 0, at)
    path.write_bytes(raw)


def write_hostile_epub(path: Path, kind: HostileKind) -> Path:
    """EPUB estruturalmente válido com UMA característica hostil (ver ``HostileKind``).

    ``zip_bomb`` (60 MiB) e ``oversized_entry`` (51 MiB, acima do limite padrão de
    50 MiB por entrada) são entradas de zeros: pequenas em disco, mas também acima da
    razão de compressão padrão. O arquivo nunca passa de poucas dezenas de KiB.
    """
    valid = _entries(_BASE, **_defaults())
    if kind == "zip_bomb":
        return _write_with_extra(path, valid, zero_entry=("EPUB/bomb.bin", _BOMB_SIZE))
    if kind == "oversized_entry":
        return _write_with_extra(path, valid, zero_entry=("EPUB/grande.bin", _OVERSIZED))
    if kind == "path_traversal":
        return _write_with_extra(path, [*valid, ("../evil.txt", b"fora do destino")])
    if kind == "absolute_path":
        return _write_with_extra(path, [*valid, ("/abs/evil.txt", b"fora do destino")])
    if kind == "dtd":
        _, body = _CONTAINER.split("\n", 1)
        container = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<!DOCTYPE container [<!ENTITY e "expandida">]>\n{body}'
        )
        entries = _entries(_BASE, **_defaults(container=container))
        return _write_with_extra(path, entries)
    if kind == "external_entity":
        doctype = b'<!DOCTYPE html [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        chapter = EpubChapter("c1.xhtml", "<p>&xxe;</p>")
        entries = [
            (
                name,
                data.replace(b"<html ", doctype + b"<html ", 1)
                if name == "EPUB/c1.xhtml"
                else data,
            )
            for name, data in _entries((chapter,), **_defaults())
        ]
        return _write_with_extra(path, entries)
    if kind == "encrypted_entry":
        return _write_with_extra(path, valid, flag_bits=0x1)
    if kind == "symlink":
        return _write_with_extra(path, valid, symlink=("EPUB/atalho", b"/etc/passwd"))
    if kind == "duplicate_name":
        return _write_with_extra(path, [*valid, ("EPUB/c1.xhtml", b"<html/>")])
    if kind == "stylesheet_pi":
        return _write_with_extra(path, _replace_chapter(valid, b"<?xml-stylesheet href='x'?>"))
    if kind == "deep_xml":
        return _write_with_extra(path, _replace_chapter(valid, None, depth=200))
    if kind == "no_container":
        return _write_with_extra(path, _entries(_BASE, **_defaults(container=None)))
    if kind == "encryption":
        entries = _entries(_BASE, **_defaults(encryption_xml=_DRM))
        return _write_with_extra(path, entries)
    if kind == "fixed_layout":
        return _write_with_extra(path, _entries(_BASE, **_defaults(fixed_layout=True)))
    raise ValueError(f"variante hostil desconhecida: {kind}")
