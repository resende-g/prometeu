"""Avisos de notas e colunas: indícios no modelo físico e na geometria da página."""

import pytest

from prometeu.document.contracts import Severity
from prometeu.document.model import (
    BoundingBox,
    PhysicalDocument,
    PhysicalLine,
    PhysicalPage,
    PhysicalSpan,
    TextStyle,
)
from prometeu.extraction.pdfplumber_adapter import _char_rows, _has_columns
from prometeu.structure.signals import layout_warnings


def page(number, *lines, has_columns=False):
    """Cada linha é um texto, ou uma tupla de pedaços ``(texto, tamanho, elevação)``."""
    built = []
    for index, content in enumerate(lines, 1):
        name = f"p{number}-l{index}"
        baseline = 100 + index * 15
        spans = []
        for position, (text, size, raised) in enumerate(
            [(content, 12, 0)] if isinstance(content, str) else content, 1
        ):
            bottom = baseline - raised
            spans.append(
                PhysicalSpan(
                    f"{name}-s{position}",
                    text,
                    BoundingBox(72, bottom - size, 500, bottom),
                    TextStyle(size=size),
                )
            )
        box = BoundingBox(72, baseline - 12, 500, baseline)
        built.append(PhysicalLine(name, number, box, tuple(spans)))
    return PhysicalPage(number, 595, 842, tuple(built), has_columns=has_columns)


def codes(*pages):
    return [warning.code for warning in layout_warnings(PhysicalDocument("digest", pages))]


def call(text, mark, size=7, raised=4):
    return ((text, 12, 0), (mark, size, raised))


def test_raised_numbers_in_sequence_are_reported_with_their_pages():
    document = PhysicalDocument(
        "digest",
        (
            page(1, call("O farol acendeu", "1"), "e a barca entrou."),
            page(2, "Nada aqui."),
            page(3, call("A maré baixou", "2"), call("e o cais secou.", "3")),
        ),
    )

    (warning,) = layout_warnings(document)

    assert warning.code == "PDF_NOTES_NOT_LINKED"
    assert warning.severity is Severity.WARNING
    assert warning.count == 2
    assert warning.message.endswith("Páginas do PDF com sinais: 1, 3.")
    assert "farol" not in warning.message


@pytest.mark.parametrize(
    "marks", [("I", "II", "III"), ("i", "ii", "iii"), ("1", "1", "1"), ("1", "2", "1")]
)
def test_roman_numbers_and_numbering_restarted_on_each_page_count(marks):
    pages = [page(i, call("Uma frase", mark)) for i, mark in enumerate(marks, 1)]

    assert codes(*pages) == ["PDF_NOTES_NOT_LINKED"]


def test_unicode_superscripts_count_as_raised_numbers():
    assert codes(page(1, "Um porto¹ antigo,² de pedra.³")) == ["PDF_NOTES_NOT_LINKED"]


@pytest.mark.parametrize(
    "lines",
    [
        [call("São 20 m", "2")] * 5,  # expoente
        ["São 20 m² de área e 3 m³ de água."] * 5,
        [call("A soma é 10", mark) for mark in "123"],  # potência
        [call("Fórmula H", mark, raised=-2) for mark in "123"],  # subscrito
        [call("Item", mark, size=12, raised=0) for mark in "123"],  # mesmo corpo
        [call("O valor de x", "i")] * 5,  # índice
        [call("Uma frase", mark) for mark in "12"],  # evidência insuficiente
    ],
)
def test_exponents_subscripts_and_isolated_marks_are_not_notes(lines):
    assert codes(page(1, *lines)) == []


def test_numbers_glued_to_different_words_in_sequence_are_notes():
    assert codes(
        page(1, "O farol1 acendeu e a “barca”,2 entrou.3", "Depois do cais4 veio a chuva.5")
    ) == ["PDF_NOTES_NOT_LINKED"]


@pytest.mark.parametrize(
    "text",
    [
        "teste1 teste2 teste3 teste4 teste5 teste6",  # nome repetido
        "farol7 barca8 cais9 chuva10 maré11 vento12",  # não começa em 1
        "farol1 barca20 cais40 chuva60 maré80 vento99",  # sem sequência
        "farol 1 barca 2 cais 3 chuva 4 maré 5 vento 6",  # número separado
        "farol1a barca2b cais3c chuva4d maré5e vento6f",  # código
    ],
)
def test_names_codes_and_loose_numbers_are_not_notes(text):
    assert codes(page(1, text)) == []


def test_long_word_does_not_slow_down_the_search():
    assert codes(page(1, "a" * 200_000)) == []


def test_columns_are_reported_with_page_ranges():
    pages = [page(i, "Texto.", has_columns=i in (2, 3, 4, 6)) for i in range(1, 7)]

    (warning,) = layout_warnings(PhysicalDocument("digest", tuple(pages)))

    assert (warning.code, warning.count) == ("PDF_COLUMNS_NOT_SEPARATED", 4)
    assert warning.message.endswith("Páginas do PDF com sinais: 2–4, 6.")


def test_page_list_is_cut_but_the_count_is_complete():
    pages = [page(i, "Texto.", has_columns=bool(i % 2)) for i in range(1, 16)]

    (warning,) = layout_warnings(PhysicalDocument("digest", tuple(pages)))

    assert warning.count == 8
    assert warning.message.endswith("Páginas do PDF com sinais: 1, 3, 5, 7, 9….")


def chars(text, x, bottom, size=10.0, width=5.0):
    return [
        {
            "text": letter,
            "x0": x + index * width,
            "x1": x + (index + 1) * width,
            "top": bottom - size,
            "bottom": bottom,
            "fontname": "Helvetica",
            "size": size,
        }
        for index, letter in enumerate(text)
    ]


def has_columns(rows, width=595):
    """``rows``: por linha, os pedaços ``(texto, x)``."""
    found = []
    for index, row in enumerate(rows):
        for text, x in row:
            found += chars(text, x, 100 + index * 14)
    return _has_columns(_char_rows(found), width)


LEFT, RIGHT = "o vento virou a barca na entrada", "do porto e ninguem viu o farol"


def test_two_columns_are_found_even_below_a_full_width_title():
    title = [("Um titulo que atravessa a pagina inteira de um lado ao outro", 72)]

    assert has_columns([title, title] + [[(LEFT, 72), (RIGHT, 245)]] * 10)


def test_unaligned_columns_are_found():
    rows = [[(LEFT, 72)] if index % 2 else [(RIGHT, 245)] for index in range(24)]

    assert has_columns(rows)


def test_single_column_is_not_reported():
    words = "o vento virou a barca na entrada do porto e ninguem viu o farol aceso ".split()
    rows = [
        [(" ".join(words[index % 7 :] + words[: index % 7]), 72 + (index % 3) * 2)]
        for index in range(30)
    ]

    assert not has_columns(rows)


def test_numeric_table_and_short_side_by_side_block_are_not_columns():
    assert not has_columns([[("Produto da pesca", 72), ("1 234 567 890", 300)]] * 20)
    assert not has_columns([[(LEFT, 72), (RIGHT, 245)]] * 7)


@pytest.mark.parametrize("x", [-1e9, 1e9])
def test_characters_far_outside_the_page_are_harmless(x):
    assert not has_columns([[("longe", x), ("perto", 72)]] * 10)


def test_blank_page_has_no_columns():
    assert not has_columns([])
    assert not has_columns([[("   ", 72)]] * 10)
