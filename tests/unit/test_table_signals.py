"""Sinais de tabela pela posição dos caracteres; todos os dados são sintéticos."""

import pytest

from prometeu.document.model import PhysicalDocument, PhysicalPage
from prometeu.extraction.pdfplumber_adapter import _char_rows
from prometeu.extraction.tables import has_table
from prometeu.structure.signals import layout_warnings

LONG = "o vento virou a barca na entrada do porto e ninguem viu o farol"


def table(rows, has_columns=False):
    """``rows``: por linha, os pedaços ``(texto, x)``; cada letra mede 5 pt, em corpo 10."""
    chars = [
        {
            "text": letter,
            "x0": x + index * 5.0,
            "x1": x + (index + 1) * 5.0,
            "top": 90.0 + number * 14,
            "bottom": 100.0 + number * 14,
            "fontname": "Helvetica",
            "size": 10.0,
        }
        for number, row in enumerate(rows)
        for text, x in row
        for index, letter in enumerate(text)
    ]
    return has_table(_char_rows(chars), has_columns)


def test_three_rows_with_two_aligned_gaps_are_a_table():
    rows = [[("Barca", 72), ("12", 200), ("30", 300)]] * 3

    assert table(rows)
    assert table([[(LONG, 72)], *rows, [(LONG, 72)]])
    assert not table(rows[:2])


def test_a_single_gap_needs_four_rows():
    rows = [[("Barca", 72), ("aberta", 200)]] * 4

    assert table(rows)
    assert not table(rows[:3])  # nome, cargo e cidade de duas assinaturas lado a lado


def test_text_wrapped_inside_a_cell_does_not_end_the_table():
    row = [("Barca de", 72), ("12", 200), ("30", 300)]
    wrapped = [("pesca", 72)]

    assert table([row, wrapped, row, wrapped, wrapped, row])
    assert not table([row, *[wrapped] * 4, row, *[wrapped] * 4, row])


def test_a_line_across_the_gaps_ends_the_table():
    row = [("Barca", 72), ("12", 200), ("30", 300)]

    assert not table([row, row, [(LONG, 72)], row, row])


def test_a_table_is_found_after_something_that_is_not_one():
    contents = [[("Capitulo", 72), (str(page), 400)] for page in (3, 9, 14, 20)]
    rows = [[("Barca", 72), ("12", 200), ("30", 300)]] * 3

    assert table([*contents, [(LONG, 72)], *rows])


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [[("   ", 72)]] * 5,
        [[(LONG, 72)]] * 10,  # texto corrido
        [[("a barca na entrada", 72), ("do porto sem farol", 250)]] * 10,  # colunas
        [[("Capitulo", 72), (str(page), 400)] for page in (3, 9, 9, 14, 20)],  # sumário
        [[("•", 72), ("barca", 110)]] * 5,  # marcador afastado
        [[(f"{item}.", 72), ("barca", 120)] for item in range(1, 6)],  # numeração afastada
        [[("Barca", 72 + 40 * index), ("12", 130 + 40 * index)] for index in range(5)],
    ],
)
def test_other_layouts_are_not_tables(rows):
    assert not table(rows)


def test_in_a_page_with_columns_only_numbers_make_a_table():
    index = [[("barca", 72), ("farol", 200), ("porto", 330)]] * 8  # índice remissivo
    numbers = [[("barca", 72), ("12", 200), ("30", 330)]] * 8

    assert table(index)
    assert not table(index, has_columns=True)
    assert table(numbers, has_columns=True)


@pytest.mark.parametrize("x", [-1e9, 1e9])
def test_characters_far_outside_the_page_are_harmless(x):
    assert not table([[("longe", x)]] * 10)


def test_tables_are_reported_with_their_pages():
    pages = tuple(PhysicalPage(i, 595, 842, (), has_table=i in (2, 3, 5)) for i in range(1, 7))

    (warning,) = layout_warnings(PhysicalDocument("digest", pages))

    assert (warning.code, warning.count) == ("PDF_TABLES_FLATTENED", 3)
    assert warning.message.endswith("Páginas do PDF com sinais: 2–3, 5.")
