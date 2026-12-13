"""Subconjunto restrito de YAML para o frontmatter das notas, sem dependência nova.

O escritor só emite o que o leitor aceita, e o leitor recusa todo o resto (âncoras,
tags, blocos, mapas em fluxo, TAB, chave repetida, segundo documento). Valores:
``str``, ``int``, ``bool``, lista em fluxo de ``str`` e mapa de um único nível.

Uma ``str`` sai sem aspas só quando é "segura" (começa por letra, sem pontuação de
YAML e não é palavra reservada nem número); caso contrário vai entre aspas duplas
com escapes. O texto entre aspas nunca contém quebra de linha, controle nem ``%%``
literais (``%`` seguido de ``%`` sai como ``\\u0025``), de modo que um valor hostil
não fecha o frontmatter nem imita a sentinela da seção do usuário.

As mensagens de erro são fixas: nunca citam o conteúdo da entrada.
"""

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

from prometeu.document.contracts import ExportError

_CODE = "MARKDOWN_FRONTMATTER_INVALID"
_KEY = re.compile(r"[a-z_][a-z0-9_]*")
_PLAIN = re.compile(r"[^\W\d_](?:[\w./-]*)(?: [\w./-]+)*")
_INT = re.compile(r"0|-?[1-9][0-9]{0,17}")
_RESERVED = frozenset({"true", "false", "null", "yes", "no", "on", "off", "y", "n"})
_FENCE = "---"
_MAX_INT = 10**18

Scalar = str | int | bool


def _invalid(message: str = "Frontmatter fora do subconjunto aceito.") -> ExportError:
    return ExportError(_CODE, message)


def _is_plain(value: str) -> bool:
    return bool(_PLAIN.fullmatch(value)) and value.lower() not in _RESERVED


def _needs_escape(char: str) -> bool:
    return char in '"\\' or unicodedata.category(char) in ("Cc", "Cf", "Cs", "Zl", "Zp", "Co", "Cn")


def _quote(value: str) -> str:
    out: list[str] = []
    for char in value:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            raise _invalid("Texto com substituto Unicode isolado.")
        if char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        elif _needs_escape(char):
            out.append(f"\\u{code:04X}" if code <= 0xFFFF else f"\\U{code:08X}")
        else:
            out.append(char)
    return '"' + "".join(out).replace("%%", "%\\u0025") + '"'


def _scalar(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if abs(value) >= _MAX_INT:
            raise _invalid("Inteiro fora do intervalo aceito.")
        return str(value)
    if isinstance(value, str):
        return value if _is_plain(value) else _quote(value)
    raise _invalid("Tipo de valor fora do subconjunto aceito.")


def _check_key(key: object) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise _invalid("Chave fora do subconjunto aceito.")
    return key


def render(data: Mapping[str, Any]) -> str:
    """Devolve ``---\\n...\\n---\\n``; a ordem das chaves é a do mapa."""
    lines = [_FENCE]
    for key, value in data.items():
        name = _check_key(key)
        if isinstance(value, Mapping):
            if not value:
                raise _invalid("Mapa vazio fora do subconjunto aceito.")
            lines.append(f"{name}:")
            for inner_key, inner in value.items():
                lines.append(f"  {_check_key(inner_key)}: {_scalar(inner)}")
        elif isinstance(value, (list, tuple)):
            items = ", ".join(_scalar_str(item) for item in value)
            lines.append(f"{name}: [{items}]")
        else:
            lines.append(f"{name}: {_scalar(value)}")
    lines.append(_FENCE)
    return "\n".join(lines) + "\n"


def _scalar_str(value: object) -> str:
    if not isinstance(value, str):
        raise _invalid("Lista aceita apenas texto.")
    return _scalar(value)


_ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "r": "\r", "t": "\t"}


def _read_quoted(text: str, start: int) -> tuple[str, int]:
    """Lê uma string entre aspas a partir de ``text[start] == '"'``; devolve (valor, fim)."""
    out: list[str] = []
    i = start + 1
    while i < len(text):
        char = text[i]
        if char == '"':
            return "".join(out), i + 1
        if char != "\\":
            if unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp"):
                raise _invalid()
            out.append(char)
            i += 1
            continue
        i += 1
        if i >= len(text):
            break
        marker = text[i]
        if marker in _ESCAPES:
            out.append(_ESCAPES[marker])
            i += 1
        elif marker in "uU":
            width = 4 if marker == "u" else 8
            digits = text[i + 1 : i + 1 + width]
            if len(digits) != width or not re.fullmatch(r"[0-9A-Fa-f]+", digits):
                raise _invalid()
            code = int(digits, 16)
            if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                raise _invalid()
            out.append(chr(code))
            i += 1 + width
        else:
            raise _invalid()
    raise _invalid()


def _parse_scalar(text: str) -> Scalar:
    if text.startswith('"'):
        value, end = _read_quoted(text, 0)
        if end != len(text):
            raise _invalid()
        return value
    if _INT.fullmatch(text):
        return int(text)
    if text in ("true", "false"):
        return text == "true"
    if _is_plain(text):
        return text
    raise _invalid()


def _parse_list(text: str) -> list[str]:
    if not text.endswith("]"):
        raise _invalid()
    inner = text[1:-1]
    if not inner:
        return []
    items: list[str] = []
    i = 0
    while True:
        if inner.startswith('"', i):
            value, i = _read_quoted(inner, i)
        else:
            match = _PLAIN.match(inner, i)
            if match is None:
                raise _invalid()
            value, i = match.group(), match.end()
            if value.lower() in _RESERVED:
                raise _invalid()
        items.append(value)
        if i == len(inner):
            return items
        if not inner.startswith(", ", i):
            raise _invalid()
        i += 2


def _parse_value(text: str) -> Scalar | list[str]:
    return _parse_list(text) if text.startswith("[") else _parse_scalar(text)


def _split_pair(line: str, indent: int) -> tuple[str, str]:
    body = line[indent:]
    key, separator, rest = body.partition(":")
    if not separator or not _KEY.fullmatch(key):
        raise _invalid()
    if rest == "":
        return key, ""
    if not rest.startswith(" ") or rest.startswith("  ") or rest == " ":
        raise _invalid()
    return key, rest[1:]


def parse(text: str) -> tuple[dict[str, Any], str]:
    """Lê o frontmatter no início de ``text``; devolve ``(dados, corpo)``.

    O corpo é tudo o que vem depois da linha de fechamento, byte a byte.
    """
    if not text.startswith(_FENCE + "\n"):
        raise _invalid()
    lines = text.split("\n")
    try:
        close = lines.index(_FENCE, 1)
    except ValueError:
        raise _invalid() from None
    body = "\n".join(lines[close + 1 :])
    if body.split("\n", 1)[0] == _FENCE:
        raise _invalid("Mais de um documento YAML.")
    header = lines[1:close]
    if any("\r" in line or "\t" in line for line in header):
        raise _invalid()
    data: dict[str, Any] = {}
    index = 0
    while index < len(header):
        line = header[index]
        index += 1
        if line.startswith(" "):
            raise _invalid()
        key, rest = _split_pair(line, 0)
        if key in data:
            raise _invalid("Chave repetida.")
        if rest:
            data[key] = _parse_value(rest)
            continue
        mapping: dict[str, Scalar] = {}
        while index < len(header) and header[index].startswith("  "):
            inner = header[index]
            index += 1
            if inner.startswith("   "):
                raise _invalid()
            inner_key, inner_rest = _split_pair(inner, 2)
            if inner_key in mapping or not inner_rest:
                raise _invalid()
            value = _parse_scalar(inner_rest)
            mapping[inner_key] = value
        if not mapping:
            raise _invalid()
        data[key] = mapping
    return data, body
