"""Sinais de tabela na geometria dos caracteres de uma página.

O texto do PDF não diz onde há tabela. O sinal é o alinhamento: linhas seguidas com
vãos largos na mesma posição horizontal e trechos curtos entre eles.
"""

import math
import re
from collections.abc import Iterable
from statistics import median
from typing import Any, NamedTuple

_CELL_GAP = 1.5  # vão entre células, em corpos de letra
_MIN_ROWS = 3
_MIN_ROWS_ONE_GAP = 4  # com um vão só: três linhas são comuns em assinaturas lado a lado
_MAX_PARTIAL_ROWS = 3
_MAX_CELL_WORDS = 3
_LIST_MARK = re.compile(r"\W|\w{1,4}[.)\]:–—-]+")

_Gap = tuple[float, float]


class _Cell(NamedTuple):
    x0: float
    x1: float
    text: str


def _cells(row: Iterable[dict[str, Any]]) -> list[_Cell]:
    cells: list[_Cell] = []
    letters: list[str] = []
    x0 = x1 = size = 0.0
    for char in row:
        if not char["text"].strip():
            continue
        gap = char["x0"] - x1
        if letters and gap <= _CELL_GAP * min(size, char["size"]):
            letters.append(f" {char['text']}" if gap > 0.15 * char["size"] else char["text"])
            x1 = max(x1, char["x1"])
            continue
        if letters:
            cells.append(_Cell(x0, x1, "".join(letters)))
        letters, x0, x1, size = [char["text"]], char["x0"], char["x1"], char["size"]
    if letters:
        cells.append(_Cell(x0, x1, "".join(letters)))
    return cells


def _inner_gaps(row: list[_Cell]) -> list[_Gap]:
    return [(left.x1, right.x0) for left, right in zip(row, row[1:], strict=False)]


def _common(first: list[_Gap], second: list[_Gap]) -> list[_Gap]:
    """Interseções com mais de 1 ponto de largura; as duas listas vêm em ordem."""
    result: list[_Gap] = []
    i = j = 0
    while i < len(first) and j < len(second):
        start, end = max(first[i][0], second[j][0]), min(first[i][1], second[j][1])
        if end - start > 1:
            result.append((start, end))
        if first[i][1] < second[j][1]:
            i += 1
        else:
            j += 1
    return result


def _is_table(rows: list[list[_Cell]], gaps: int, has_columns: bool) -> bool:
    values = [cell.text for row in rows for cell in row[1:]]
    if median(len(value.split()) for value in values) > _MAX_CELL_WORDS:
        return False  # colunas de texto corrido
    if all(_LIST_MARK.fullmatch(row[0].text) for row in rows):
        return False  # lista com marcador afastado
    last = [row[-1].text for row in rows]
    if gaps == 1 and all(re.fullmatch(r"[0-9]{1,5}", text) for text in last):
        numbers = [int(text) for text in last]
        if numbers == sorted(numbers):
            return False  # sumário: título e número de página
    if has_columns:
        # Índice remissivo e versos em colunas também têm trechos curtos.
        without_letters = sum(not any(c.isalpha() for c in value) for value in values)
        return without_letters * 2 > len(values)
    return True


def has_table(rows: list[list[dict[str, Any]]], has_columns: bool) -> bool:
    """Diz se há sinais de tabela; ``rows`` são as linhas de caracteres da página.

    Uma linha que só ocupa parte das células (texto quebrado dentro da célula) não
    encerra a tabela, mas também não conta. Uma linha que cruza todos os vãos encerra.
    """
    lines = [cells for row in rows if (cells := _cells(row))]
    index = 0
    while index < len(lines):
        gaps = _inner_gaps(lines[index])
        table, last, partial = [lines[index]], index, 0
        for position in range(index + 1, len(lines)):
            if not gaps or partial > _MAX_PARTIAL_ROWS:
                break
            line = lines[position]
            inner = _inner_gaps(line)
            margins = [(-math.inf, line[0].x0), *inner, (line[-1].x1, math.inf)]
            common = _common(gaps, margins)
            if not common:
                break
            gaps = common
            if _common(gaps, inner):
                table.append(line)
                last, partial = position, 0
            else:
                partial += 1
        if len(table) < (_MIN_ROWS if len(gaps) > 1 else _MIN_ROWS_ONE_GAP):
            index += 1
            continue
        if _is_table(table, len(gaps), has_columns):
            return True
        index = last + 1
    return False
