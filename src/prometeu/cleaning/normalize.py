import re
import unicodedata
from collections import Counter
from dataclasses import replace
from statistics import median_low
from typing import cast

from prometeu.document.contracts import ExportError, NormalizationResult
from prometeu.document.model import (
    Block,
    Heading,
    Inline,
    Paragraph,
    PhysicalDocument,
    PhysicalLine,
    PhysicalPage,
    SemanticDocument,
)


def xml_text_valid(text: str) -> bool:
    return all(
        char in "\t\n\r"
        or 0x20 <= ord(char) <= 0xD7FF
        or 0xE000 <= ord(char) <= 0xFFFD
        or 0x10000 <= ord(char) <= 0x10FFFF
        for char in text
    )


def body_font_size(physical: PhysicalDocument) -> float:
    styles = [
        span.style
        for page in physical.pages
        for line in page.lines
        for span in line.spans
        if span.text.strip()
    ]
    body_sizes = [style.size for style in styles if not style.bold]
    return median_low(body_sizes or [style.size for style in styles]) if styles else 12.0


def _margin(line: PhysicalLine, page: PhysicalPage) -> str | None:
    if line.bbox.bottom <= page.height * 0.1:
        return "header"
    if line.bbox.top >= page.height * 0.9:
        return "footer"
    return None


def repeated_marginal_origins(physical: PhysicalDocument) -> set[tuple[int, str]]:
    """Linhas cujo texto se repete na mesma margem em mais de uma página."""
    marginal: dict[tuple[str, str], set[tuple[int, str]]] = {}
    for page in physical.pages:
        for line in page.lines:
            margin = _margin(line, page)
            text = " ".join(line.text.split()).casefold()
            if margin and text:
                marginal.setdefault((margin, text), set()).add((page.number, line.id))
    return {
        origin
        for occurrences in marginal.values()
        if len({page for page, _ in occurrences}) > 1
        for origin in occurrences
    }


def pagination_origins(physical: PhysicalDocument) -> set[tuple[int, str]]:
    candidates: list[tuple[tuple[int, str], int, int]] = []
    body_size = body_font_size(physical)
    for page in physical.pages:
        for line in page.lines:
            margin = _margin(line, page)
            if margin is None:
                continue
            text = line.text.strip()
            styles = [span.style for span in line.spans if span.text.strip()]
            if (
                text.isdecimal()
                and margin == "header"
                and styles
                and all(style.bold for style in styles)
                and min(style.size for style in styles) > body_size * 1.3
            ):
                continue
            match = re.fullmatch(
                r"(?:(?P<mark>[-–—])\s*(?P<marked>\d+)\s*(?P=mark)"
                r"|\[(?P<bracketed>\d+)\]|página\s+(?P<labelled>\d+))",
                text,
                flags=re.IGNORECASE,
            )
            number = (
                int(text)
                if text.isdecimal()
                else (
                    int(match["marked"] or match["bracketed"] or match["labelled"]) if match else 0
                )
            )
            if number > 0:
                candidates.append(((page.number, line.id), page.number, number))
    sequences: dict[int, set[int]] = {}
    for _, page_number, number in candidates:
        sequences.setdefault(number - page_number, set()).add(page_number)
    return {
        origin
        for origin, page_number, number in candidates
        if len(sequences[number - page_number]) > 1
    }


def _normalize_runs(
    original: tuple[Inline, ...], confirmed_breaks: set[tuple[int, str, int, str]]
) -> tuple[tuple[Inline, ...], int]:
    runs: list[Inline] = []
    previous_space = True
    dehyphenations = 0
    for index, run in enumerate(original):
        if not xml_text_valid(run.text):
            raise ExportError("XML_CHARACTER", "Texto contém caractere incompatível com XML 1.0.")
        origins = run.source.lines
        if (
            run.text == "\n"
            and len(origins) == 2
            and (origins[0].page, origins[0].line_id, origins[1].page, origins[1].line_id)
            in confirmed_breaks
            and runs
            and index + 1 < len(original)
            and runs[-1].source.lines == (origins[0],)
            and original[index + 1].source.lines == (origins[1],)
        ):
            text = runs[-1].text.rstrip(" \t\r")
            if text.endswith("-"):
                runs[-1] = replace(runs[-1], text=text[:-1])
                previous_space = False
                dehyphenations += 1
                continue
        text = unicodedata.normalize("NFC", re.sub(r"[ \t\r\n]+", " ", run.text))
        if previous_space:
            text = text.lstrip(" ")
        if text:
            previous_space = text.endswith(" ")
            runs.append(replace(run, text=text))
    if runs:
        runs[-1] = replace(runs[-1], text=runs[-1].text.rstrip(" "))
    return tuple(run for run in runs if run.text), dehyphenations


def repeats_hyphen(left: PhysicalLine, right: PhysicalLine) -> bool:
    """Hífen da própria palavra, repetido no início da linha seguinte ("forma-" / "-valor")."""
    return bool(re.search(r"[^\W\d_]-\s*$", left.text) and re.match(r"\s*-[^\W\d_]", right.text))


def _confirmed_breaks(
    physical: PhysicalDocument, removable: set[tuple[int, str]]
) -> set[tuple[int, str, int, str]]:
    """Quebras de linha em que o hífen final sai do texto.

    A palavra unida precisa aparecer no documento mais vezes do que a forma com hífen.
    Se o documento repete na linha seguinte o hífen que é da palavra, um hífen não
    repetido é translineação mesmo em palavra que só ocorre ali. Isso vale apenas na
    página em que o vocabulário confirma ao menos metade das quebras: com colunas
    intercaladas, a linha seguinte não é a continuação e quase nenhuma se confirma.
    """
    lines = tuple(
        line
        for page in physical.pages
        for line in page.lines
        if (page.number, line.id) not in removable and line.text.strip()
    )
    words = Counter(
        word.casefold() for line in lines for word in re.findall(r"[^\W\d_]+", line.text)
    )
    hyphenated = Counter(
        word.casefold() for line in lines for word in re.findall(r"[^\W\d_]+-[^\W\d_]+", line.text)
    )
    pairs = tuple(zip(lines, lines[1:], strict=False))
    confirmed: set[tuple[int, str, int, str]] = set()
    uncertain: dict[int, set[tuple[int, str, int, str]]] = {}
    corroborated: Counter[int] = Counter()
    repeated = 0
    for left, right in pairs:
        origin = (left.page, left.id, right.page, right.id)
        if repeats_hyphen(left, right):
            confirmed.add(origin)
            repeated += 1
            continue
        prefix = re.search(r"([^\W\d_]+)-\s*$", left.text)
        suffix = re.match(r"\s*([^\W\d_]+)", right.text)
        if not prefix or not suffix or not suffix[1][0].islower():
            continue
        joined = (prefix[1] + suffix[1]).casefold()
        if words[joined] > hyphenated[f"{prefix[1]}-{suffix[1]}".casefold()]:
            confirmed.add(origin)
            corroborated[left.page] += 1
        else:
            uncertain.setdefault(left.page, set()).add(origin)
    if repeated > 1:
        for page, origins in uncertain.items():
            if corroborated[page] >= len(origins):
                confirmed |= origins
    return confirmed


def normalize(document: SemanticDocument, physical: PhysicalDocument) -> NormalizationResult:
    """Normaliza whitespace e remove paginação ou texto marginal recorrente."""
    removable = pagination_origins(physical) | repeated_marginal_origins(physical)
    confirmed_breaks = _confirmed_breaks(physical, removable)
    removed: set[tuple[int, str]] = set()
    dehyphenations = 0

    def keep(block: Block) -> bool:
        if not isinstance(block, (Heading, Paragraph)):
            return True  # o caminho PDF só produz esses dois; os demais passam intactos
        origins = {(origin.page, origin.line_id) for origin in block.source.lines}
        if isinstance(block, Paragraph) and origins and origins <= removable:
            removed.update(origins)
            return False
        return True

    def normalized(block: Block) -> Block:
        nonlocal dehyphenations
        if not isinstance(block, (Heading, Paragraph)):
            return block
        runs, count = _normalize_runs(block.runs, confirmed_breaks)
        dehyphenations += count
        return replace(block, runs=runs)

    chapters = tuple(
        replace(
            chapter,
            heading=cast(Heading, normalized(chapter.heading)) if chapter.heading else None,
            blocks=tuple(normalized(block) for block in chapter.blocks if keep(block)),
        )
        for chapter in document.chapters
    )
    nonempty_chapters = tuple(chapter for chapter in chapters if chapter.heading or chapter.blocks)
    return NormalizationResult(
        replace(document, chapters=nonempty_chapters or chapters[:1]),
        removed_lines=len(removed),
        dehyphenations=dehyphenations,
    )
