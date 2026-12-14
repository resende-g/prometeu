"""Subconjunto restrito de YAML para o frontmatter das notas, sem dependência nova.

O escritor só emite o que o leitor aceita, e o leitor recusa todo o resto (âncoras,
tags YAML ``!``, blocos, mapas em fluxo, TAB, chave repetida, segundo documento).
Valores: ``str``, ``int``, ``bool``, lista em fluxo de ``str`` e mapa de um único
nível. Única exceção de leitura: a chave ``tags`` também aceita lista de bloco
(``tags:`` + ``  - a``), que é como o Obsidian a grava, e itens Unicode sem aspas;
ela fica fora do ``gerado_sha256`` justamente porque o usuário a edita.

Uma ``str`` sai sem aspas só quando é "segura": **ASCII** puro, começa por letra
(logo, valores que começam por dígito, como ``ingerido_em`` e ``sha256``, saem entre
aspas), sem pontuação de YAML e que não seja palavra reservada. Tudo que não é ASCII
vai entre aspas duplas: a classe ``\\w`` do Unicode muda entre versões do Python e,
com ela, os mesmos bytes deixariam de ser gerados. Entre aspas só escapam ``"``,
``\\``, controles C0/C1, U+2028/2029, substitutos, caracteres de formatação (``Cf``),
uso privado e não-caracteres, por tabela fixa e não por ``unicodedata`` (um ponto não
atribuído continua cru, atribuído ou não). O texto entre aspas nunca contém quebra de
linha, controle nem ``%%`` literais (``%`` seguido de ``%`` sai como ``\\u0025``), de
modo que um valor hostil não fecha o frontmatter nem imita a sentinela da seção do
usuário.

As mensagens de erro são fixas: nunca citam o conteúdo da entrada.

``parse_tolerant`` serve à republicação: lê com o rigor de ``parse`` só as chaves que o
exportador gera (``GENERATED_KEYS``) e guarda as **linhas brutas** de qualquer outra chave
(``aliases``, ``cssclasses``, ``tags`` etc.), que são do usuário, para recolocá-las
byte a byte.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from prometeu.document.contracts import ExportError

_CODE = "MARKDOWN_FRONTMATTER_INVALID"
_KEY = re.compile(r"[a-z_][a-z0-9_]*")
_PLAIN = re.compile(r"[A-Za-z][A-Za-z0-9_./-]*(?: [A-Za-z0-9_./-]+)*")
_TAG = re.compile(r"(?=[\w/-]*[^\W\d_])[\w/-]+(?: [\w/-]+)*")  # só para ler `tags`
_INT = re.compile(r"0|-?[1-9][0-9]{0,17}")
_RESERVED = frozenset({"true", "false", "null", "yes", "no", "on", "off", "y", "n"})
_FENCE = "---"
_MAX_INT = 10**18
_TAGS_KEY = "tags"

# Caracteres de formatação (categoria Cf), tabela fixa do Unicode 15.1. Fica aqui, e não
# em ``unicodedata``, para a saída não depender da versão do Python. O exportador remove
# esses caracteres do texto do documento.
FORMAT_CHARS = (
    r"\u00ad\u0600-\u0605\u061c\u06dd\u070f\u0890\u0891\u08e2\u180e\u200b-\u200f"
    r"\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb\U000110bd\U000110cd"
    r"\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0001"
    r"\U000e0020-\U000e007f"
)
_FORMAT = re.compile(f"[{FORMAT_CHARS}]")

Scalar = str | int | bool

# As chaves que o exportador gera (e só elas) fazem parte da parte gerada da nota; ``tags`` e
# qualquer outra chave são do usuário.
GENERATED_KEYS = frozenset(
    {
        "prometeu",
        "tipo",
        "id",
        "titulo",
        "autores",
        "idioma",
        "origem",
        "conversor",
        "ingerido_em",
        "gerado_sha256",
    }
)
_USER_KEY = re.compile(r"""("[^"\n]*"|'[^'\n]*'|[^\s#\-\[\]{}&*!|>'"%@`:][^:\n]*?)[ ]*:(?:[ ]|$)""")
_NEUTRAL = re.compile(r"\s*(?:#.*)?")


def _invalid(message: str = "Frontmatter fora do subconjunto aceito.") -> ExportError:
    return ExportError(_CODE, message)


def _is_plain(value: str) -> bool:
    return bool(_PLAIN.fullmatch(value)) and value.lower() not in _RESERVED


def _needs_escape(char: str) -> bool:
    code = ord(char)
    return (
        char in '"\\'
        or code < 0x20
        or 0x7F <= code <= 0x9F  # C0 e C1
        or code in (0x2028, 0x2029)
        or 0xD800 <= code <= 0xDFFF
        or 0xE000 <= code <= 0xF8FF  # uso privado, BMP
        or code >= 0xF0000  # uso privado, planos 15 e 16
        or 0xFDD0 <= code <= 0xFDEF
        or code & 0xFFFE == 0xFFFE  # não-caracteres
        or _FORMAT.fullmatch(char) is not None
    )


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


def _parse_list(text: str, token: re.Pattern[str] = _PLAIN) -> list[str]:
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
            match = token.match(inner, i)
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


def _parse_value(text: str, key: str) -> Scalar | list[str]:
    if text.startswith("["):
        return _parse_list(text, _TAG if key == _TAGS_KEY else _PLAIN)
    return _parse_scalar(text)


def _parse_tag_block(header: list[str], index: int) -> tuple[list[str], int]:
    """Itens ``  - tag`` logo após ``tags:``; sem itens, a lista é vazia."""
    tags: list[str] = []
    while index < len(header) and header[index].startswith("  - "):
        raw = header[index][4:]
        index += 1
        if raw.startswith('"'):
            value, end = _read_quoted(raw, 0)
            if end != len(raw):
                raise _invalid()
        elif _TAG.fullmatch(raw) and raw.lower() not in _RESERVED:
            value = raw
        else:
            raise _invalid()
        tags.append(value)
    return tags, index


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
            data[key] = _parse_value(rest, key)
            continue
        if key == _TAGS_KEY:
            data[key], index = _parse_tag_block(header, index)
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


@dataclass(frozen=True, slots=True)
class Header:
    """Frontmatter lido com tolerância: ``data`` só tem chaves geradas; ``user`` guarda, na
    ordem do arquivo, ``(chave, linhas brutas)`` de tudo o mais, linha da chave incluída."""

    data: dict[str, Any]
    body: str
    user: tuple[tuple[str, tuple[str, ...]], ...]


def parse_tolerant(text: str) -> Header:
    """Como ``parse``, mas só as chaves de ``GENERATED_KEYS`` são lidas com rigor.

    Chave de outro nome, com qualquer valor YAML, é do usuário: as linhas dela (a da chave e
    as de continuação, recuadas, de bloco ``-``, em branco ou comentário) vão para
    ``user``. Falha (``ExportError``) se o cabeçalho não puder ser dividido em chaves.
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
    entries: list[tuple[str, list[str]]] = []
    for line in lines[1:close]:
        continuation = (
            line[:1] in (" ", "\t")
            or line == "-"
            or line.startswith("- ")
            or _NEUTRAL.fullmatch(line) is not None
        )
        if continuation:
            if not entries:
                raise _invalid()
            entries[-1][1].append(line)
            continue
        match = _USER_KEY.match(line)
        if match is None:
            raise _invalid()
        key = match.group(1)
        if key[:1] in ("'", '"'):
            key = key[1:-1]  # "tags" e tags são a mesma chave para o YAML
        entries.append((key, [line]))
    generated: list[str] = []
    user: list[tuple[str, tuple[str, ...]]] = []
    for key, entry in entries:
        if key in GENERATED_KEYS:
            # linha em branco ou comentário depois de uma chave gerada é do usuário
            neutral = tuple(line for line in entry[1:] if _NEUTRAL.fullmatch(line))
            generated.extend(line for line in entry if not _NEUTRAL.fullmatch(line))
            if neutral:
                user.append(("", neutral))
        else:
            user.append((key, tuple(entry)))
    data, _ = parse(_FENCE + "\n" + "\n".join([*generated, _FENCE]) + "\n")
    return Header(data, body, tuple(user))


def parse_value(lines: tuple[str, ...], key: str) -> Any:
    """Valor de uma entrada de usuário pelo leitor estrito; ``ExportError`` se não couber."""
    data, _ = parse(_FENCE + "\n" + "\n".join([*lines, _FENCE]) + "\n")
    if set(data) != {key}:
        raise _invalid()
    return data[key]
