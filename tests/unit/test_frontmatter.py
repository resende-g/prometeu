import pytest

from prometeu.document.contracts import ExportError
from prometeu.markdown.frontmatter import parse, render

HOSTILE = [
    "simples", "com: dois pontos", "# comentário", "- item", "[[link]]", "aspas \" e '",
    "linha\nquebrada", "true", "null", "123", "2026-12-13", "---", "  espaços  ",
    "ação — 世界", "%%x%%", "", "a\tb", "\\", "&ancora", "*alias", "!tag", "|", ">",
    "%% prometeu:usuario %%", "a\rb", "\u2028", "\x00\x1b", "\u202e", "😀", "-5", "~", "yes",
    "a, b", "x]", "[a]", "\\u0025", "%%%", "\n---\nb: 2\n", "No", "ON",
]  # fmt: skip


@pytest.mark.parametrize("value", HOSTILE)
def test_scalars_round_trip_exactly(value):
    data = {"titulo": value, "tags": [value, "b"], "origem": {"arquivo": value, "bytes": 3}}
    text = render(data) + "\ncorpo\n"
    parsed, body = parse(text)
    assert parsed == data and body == "\ncorpo\n"


@pytest.mark.parametrize("value", HOSTILE)
def test_a_hostile_value_cannot_break_the_frontmatter_or_the_sentinel(value):
    text = render({"titulo": value, "tags": [value]})
    lines = text.split("\n")
    assert lines[0] == "---" and lines[-2] == "---" and lines[-1] == ""
    assert lines.count("---") == 2 and len(lines) == 5
    assert "%%" not in text and "\r" not in text


def test_key_order_is_preserved_and_ints_bools_stay_typed():
    data = {"prometeu": 1, "tipo": "documento", "ativo": True, "tags": []}
    assert list(parse(render(data))[0]) == ["prometeu", "tipo", "ativo", "tags"]
    assert parse(render(data))[0]["ativo"] is True
    assert parse(render(data))[0]["prometeu"] == 1


def test_plain_strings_stay_unquoted_and_others_are_quoted():
    text = render({"tipo": "documento", "titulo": "LGPD comentada", "n": "123", "v": ""})
    assert "tipo: documento\n" in text and "titulo: LGPD comentada\n" in text
    assert 'n: "123"\n' in text and 'v: ""\n' in text


@pytest.mark.parametrize(
    "text",
    [
        "sem fence\n", "---\nchave\n---\n", "---\na: &x 1\n---\n", "---\na: !!str 1\n---\n",
        "---\na: {b: 1}\n---\n", "---\n\ta: 1\n---\n", "---\na: 1\na: 2\n---\n",
        "---\na: |\n  bloco\n---\n", "---\na: 1\n---\n---\nb: 2\n---\n", "---\n- x\n---\n",
        "---\na: 1\n", "---\na: null\n---\n", "---\na: [x, 1]\n---\n", "---\na: [x,y]\n---\n",
        "---\na: \"x\n---\n", "---\na: \"\\q\"\n---\n", "---\na: 1\r\n---\n", "---\nA: 1\n---\n",
        "---\na:\n---\n", "---\na: \n  b: 1\n---\n", "---\na:\n  b: 1\n    c: 2\n---\n",
        "---\na:   1\n---\n", "---\na: 007\n---\n", "---\na: \"\\ud800\"\n---\n",
        "---\na: \"x\" y\n---\n", "---\na:\n  - b\n---\n", "---\na: [x\n---\n",
        "---\na: [\"x\"]]\n---\n", "---\n a: 1\n---\n", "---\na: yes\n---\n",
    ],
)  # fmt: skip
def test_anything_outside_the_subset_is_refused(text):
    with pytest.raises(ExportError) as caught:
        parse(text)
    assert caught.value.code == "MARKDOWN_FRONTMATTER_INVALID"


@pytest.mark.parametrize(
    "data",
    [
        {"a": None}, {"a": 1.5}, {"A": 1}, {"a b": 1}, {"a": {}}, {"a": [1]},
        {"a": {"b": [1]}}, {"a": {"b": {"c": 1}}}, {"a": 10**30}, {"a": "\ud800"},
    ],
)  # fmt: skip
def test_the_writer_refuses_what_the_reader_would_refuse(data):
    with pytest.raises(ExportError) as caught:
        render(data)
    assert caught.value.code == "MARKDOWN_FRONTMATTER_INVALID"


def test_error_messages_never_quote_the_input():
    secret = "SEGREDO-do-documento"
    for text in (f"---\n{secret}\n---\n", f"---\na: &{secret}\n---\n"):
        with pytest.raises(ExportError) as caught:
            parse(text)
        assert secret not in str(caught.value)
