"""Indícios de conteúdo que a reconstrução não preserva: notas, colunas e tabelas.

Só avisa. O texto segue como foi extraído, e o aviso nunca inclui texto do documento.
"""

import re
from collections.abc import Iterable, Iterator

from prometeu.document.contracts import Diagnostic
from prometeu.document.model import PhysicalDocument, PhysicalLine

_ROMAN = {
    numeral: value
    for value, numeral in enumerate(
        "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX".split(), 1
    )
}
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
# "palavra12" ou "palavra”,12": número colado no fim da palavra ou na pontuação dela.
_GLUED = re.compile(r"(?<![^\W\d_])([^\W\d_]{2,})[.,;:!?…”\"’'»)\]]{0,3}([0-9]{1,3})(?![\w%/⁄])")
_MIN_RAISED_CALLS = 3
_MIN_GLUED_WORDS = 5
_MAX_NUMBER_GAP = 3
_MAX_PAGE_GAP = 5
_LISTED_PAGES = 5


def _raised_calls(line: PhysicalLine) -> Iterator[tuple[str, int]]:
    """Numeração e número das marcas menores que o texto anterior e acima da base dele."""
    spans = [span for span in line.spans if span.text.strip()]
    for index, span in enumerate(spans):
        text = span.text.strip()
        for match in re.finditer(r"(?<=[^\W\d_]|[.,;:!?…”\"’'»)\]])[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,3}", span.text):
            yield "arabic", int(match[0].translate(_SUPERSCRIPTS))
        previous = spans[index - 1] if index else None
        if (
            previous is not None
            and span.style.size <= previous.style.size * 0.8
            and previous.bbox.bottom - span.bbox.bottom >= previous.style.size * 0.15
            and not previous.text.rstrip()[-1].isdigit()
        ):
            if re.fullmatch(r"[0-9]{1,3}", text):
                yield "arabic", int(text)
            elif text.upper() in _ROMAN and text in (text.upper(), text.lower()):
                yield "upper" if text.isupper() else "lower", _ROMAN[text.upper()]


def _raised_pages(calls: Iterable[tuple[int, int]], distinct: int) -> set[int]:
    """Páginas das chamadas em ordem; a contagem pode recomeçar (nota por página).

    Expoentes não contam: em "m²" o 2 aparece sem um 1 antes.
    """
    found: list[tuple[int, int]] = []
    expected = 1
    for page, number in calls:
        if number in (1, expected):
            found.append((page, number))
            expected = number + 1
    enough = len(found) >= _MIN_RAISED_CALLS and len({n for _, n in found}) >= distinct
    return {page for page, _ in found} if enough else set()


def _glued_pages(calls: Iterable[tuple[int, int, str]]) -> set[int]:
    """Páginas em que os números colados formam uma sequência a partir de 1.

    As palavras precisam variar: "teste1, teste2, teste3" é nome, não chamada de nota.
    """
    pages: set[int] = set()
    sequence: list[tuple[int, int, str]] = []

    def close() -> None:
        if len({word for _, _, word in sequence}) >= _MIN_GLUED_WORDS:
            pages.update(page for page, _, _ in sequence)
        sequence.clear()

    for call in calls:
        page, number, _ = call
        if (
            sequence
            and 0 < number - sequence[-1][1] <= _MAX_NUMBER_GAP
            and page - sequence[-1][0] <= _MAX_PAGE_GAP
        ):
            sequence.append(call)
        elif number == 1:
            close()
            sequence.append(call)
    close()
    return pages


def _listed(pages: set[int]) -> str:
    """Primeiras páginas, com intervalos: "3, 5–9, 12…"."""
    ranges: list[list[int]] = []
    for page in sorted(pages):
        if ranges and page == ranges[-1][1] + 1:
            ranges[-1][1] = page
        else:
            ranges.append([page, page])
    shown = [str(a) if a == b else f"{a}–{b}" for a, b in ranges[:_LISTED_PAGES]]
    return ", ".join(shown) + ("…" if len(ranges) > _LISTED_PAGES else "")


def layout_warnings(physical: PhysicalDocument) -> tuple[Diagnostic, ...]:
    lines = [line for page in physical.pages for line in page.lines]
    raised = [(kind, line.page, number) for line in lines for kind, number in _raised_calls(line)]
    notes = _glued_pages(
        (line.page, int(match[2]), match[1].casefold())
        for line in lines
        for match in _GLUED.finditer(line.text)
    )
    # Um "i" elevado sozinho também é expoente: os minúsculos precisam chegar ao "iii".
    for kind, distinct in (("arabic", 1), ("upper", 1), ("lower", 3)):
        notes |= _raised_pages(((page, n) for k, page, n in raised if k == kind), distinct)
    columns = {page.number for page in physical.pages if page.has_columns}
    tables = {page.number for page in physical.pages if page.has_table}
    warnings: list[Diagnostic] = []
    if notes:
        warnings.append(
            Diagnostic(
                "PDF_NOTES_NOT_LINKED",
                "Há sinais de notas de rodapé ou de fim: o número e o texto delas ficam no "
                f"meio do texto, sem ligação. Páginas do PDF com sinais: {_listed(notes)}.",
                count=len(notes),
            )
        )
    if columns:
        warnings.append(
            Diagnostic(
                "PDF_COLUMNS_NOT_SEPARATED",
                "Há sinais de texto em colunas: as linhas de colunas vizinhas podem sair "
                f"misturadas. Páginas do PDF com sinais: {_listed(columns)}.",
                count=len(columns),
            )
        )
    if tables:
        warnings.append(
            Diagnostic(
                "PDF_TABLES_FLATTENED",
                "Há sinais de tabelas: as células saem em sequência, como texto corrido. "
                f"Páginas do PDF com sinais: {_listed(tables)}.",
                count=len(tables),
            )
        )
    return tuple(warnings)
