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
        "---\na: ação\n---\n", "---\na: [ação]\n---\n", "---\ntags:\n   - a\n---\n",
        "---\ntags:\n  - 123\n---\n", "---\ntags:\n  - yes\n---\n",
        "---\ntags:\n  - a\nb: 1\n  - c\n---\n",
        "---\ntags:\n  -a\n---\n", "---\ntags:\n  - [a]\n---\n",
        "---\ntags:\n  - a: b\n---\n",
        "---\nb:\n  - a\n---\n", "---\ntags:\n  - a\n  - a\ntags: []\n---\n",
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


def test_non_ascii_scalars_are_always_quoted_for_determinism_across_python_versions():
    text = render({"a": "ação", "b": "São Paulo", "c": "x٣", "d": "ok", "e": "dois três"})
    assert 'a: "ação"\n' in text and 'b: "São Paulo"\n' in text and 'c: "x٣"\n' in text
    assert "d: ok\n" in text and 'e: "dois três"\n' in text
    assert parse(text)[0]["b"] == "São Paulo"


def test_only_a_fixed_set_of_code_points_is_escaped_inside_quotes():
    # Cf, Co e não-caracteres saem como \u; o resto fica cru, igual em toda versão do Unicode.
    text = render({"a": "\u00ad\u200b\ufeff\U000e0041\ue000\ufdd0\U0001ffff"})
    assert text.count("\\u") + text.count("\\U") == 7
    assert parse(text)[0]["a"] == "\u00ad\u200b\ufeff\U000e0041\ue000\ufdd0\U0001ffff"
    assert render({"a": "\u0378 \u2003 é"}).count("\\") == 0  # não atribuído e Zs ficam crus


def test_values_that_start_with_a_digit_are_quoted():
    text = render(
        {"ingerido_em": "2026-12-13T14:02:11Z", "sha": "9b1d" + "0" * 4, "id": "doc-9b1d"}
    )
    assert 'ingerido_em: "2026-12-13T14:02:11Z"\n' in text and 'sha: "9b1d0000"\n' in text
    assert "id: doc-9b1d\n" in text


@pytest.mark.parametrize(
    "block",
    [
        "tags:\n  - a\n  - b", "tags:\n  - \"a b\"\n  - jurídico", "tags:\n  - a/b\n  - c_d-e",
        "tags: [a, jurídico]", "tags: []", "tags:",
    ],
)  # fmt: skip
def test_tags_accept_obsidian_block_lists_and_unicode_tokens(block):
    data, body = parse(f"---\nx: 1\n{block}\ny: 2\n---\nfim\n")
    assert list(data) == ["x", "tags", "y"] and body == "fim\n"
    assert all(isinstance(tag, str) for tag in data["tags"])
    assert data["tags"] == {
        "tags:\n  - a\n  - b": ["a", "b"],
        'tags:\n  - "a b"\n  - jurídico': ["a b", "jurídico"],
        "tags:\n  - a/b\n  - c_d-e": ["a/b", "c_d-e"],
        "tags: [a, jurídico]": ["a", "jurídico"],
    }.get(block, [])


def test_tolerant_parse_keeps_user_keys_raw_and_reads_generated_ones_strictly():
    from prometeu.markdown.frontmatter import GENERATED_KEYS, parse_tolerant

    text = (
        "---\nprometeu: 1\naliases: [a, 'b c']\n# nota\ntitulo: \"T\"\n"
        "cssclasses:\n  - wide\nnested:\n  deep:\n    - {a: 1}\ntags:\n- x\n- y\n---\ncorpo\n"
    )
    header = parse_tolerant(text)
    assert header.data == {"prometeu": 1, "titulo": "T"} and header.body == "corpo\n"
    assert [key for key, _ in header.user] == ["aliases", "cssclasses", "nested", "tags"]
    assert header.user[0][1] == ("aliases: [a, 'b c']", "# nota")
    assert header.user[1][1] == ("cssclasses:", "  - wide")
    assert header.user[3][1] == ("tags:", "- x", "- y")
    assert {"prometeu", "tipo", "gerado_sha256"} <= GENERATED_KEYS and "tags" not in GENERATED_KEYS


def test_tolerant_parse_still_refuses_a_malformed_generated_key_and_a_broken_header():
    from prometeu.markdown.frontmatter import parse_tolerant

    for bad in (
        "---\ntitulo: 'aspas simples'\n---\n",  # chave gerada: rigor total
        "---\n  recuo: 1\n---\n",
        "---\n=!?\n---\n",
        "sem cerca\n",
        "---\nprometeu: 1\n",
    ):
        with pytest.raises(ExportError):
            parse_tolerant(bad)
