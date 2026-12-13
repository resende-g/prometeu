import json

import pytest
from tests.support.semantic import rich_document

from prometeu.document import serialization
from prometeu.document.contracts import Diagnostic, ExtractionError, Severity
from prometeu.document.model import LineOrigin, SourceReference


def test_round_trip_preserves_every_block_type():
    document = rich_document()
    assert serialization.loads(serialization.dumps(document), max_bytes=10_000_000) == document


def test_round_trip_is_exact_for_floats_and_unicode():
    from dataclasses import replace

    document = rich_document()
    heading = replace(document.chapters[0].heading, confidence=0.1 + 0.2, reasons=("ação",))
    document = replace(document, chapters=(replace(document.chapters[0], heading=heading),))
    again = serialization.loads(serialization.dumps(document), max_bytes=10_000_000)
    assert again == document
    assert again.chapters[0].heading.confidence == 0.1 + 0.2


def test_loads_enforces_the_byte_limit_before_parsing():
    with pytest.raises(ExtractionError) as caught:
        serialization.loads(b"x" * 11, max_bytes=10)
    assert caught.value.code == "DOCUMENT_JSON_LIMIT"


def test_dumps_refuses_a_document_above_the_limit():
    with pytest.raises(ExtractionError) as caught:
        serialization.dumps(rich_document(), max_bytes=50)
    assert caught.value.code == "DOCUMENT_JSON_LIMIT"


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["chapters"][0]["blocks"].append({"t": "desconhecido"}),
        lambda d: d["chapters"][0]["blocks"].append(
            {"t": "heading", "id": "x", "level": 9, "runs": []}
        ),
        lambda d: d.pop("metadata"),
        lambda d: d["metadata"].update(title=5),
        lambda d: d["chapters"][0]["blocks"][0]["runs"][0].update(bold="sim"),
        lambda d: d["chapters"][0]["blocks"][0]["runs"][5].update(
            link={"href": "javascript:alert(1)", "title": None}
        ),
        lambda d: d.update(footnotes=[]),  # referência de nota sem nota
    ],
)
def test_loads_turns_any_malformed_payload_into_a_stable_error(mutation):
    data = serialization.to_data(rich_document())
    mutation(data)
    with pytest.raises(ExtractionError) as caught:
        serialization.loads(json.dumps(data).encode(), max_bytes=10_000_000)
    assert caught.value.code == "DOCUMENT_JSON_INVALID"


@pytest.mark.parametrize("raw", [b"", b"[]", b"nao e json", b"\xff\xfe", b"[" * 5_000])
def test_loads_rejects_non_documents_and_deep_nesting(raw):
    with pytest.raises(ExtractionError) as caught:
        serialization.loads(raw, max_bytes=10_000_000)
    assert caught.value.code == "DOCUMENT_JSON_INVALID"


def test_diagnostics_round_trip():
    items = (
        Diagnostic("A", "m", Severity.INFO),
        Diagnostic("B", "n", Severity.WARNING, SourceReference((LineOrigin(2, "p2-l1"),)), 3),
    )
    data = json.loads(json.dumps(serialization.diagnostics_to_data(items)))
    assert serialization.diagnostics_from_data(data) == items
    with pytest.raises(ExtractionError) as caught:
        serialization.diagnostics_from_data([{"code": "A"}])
    assert caught.value.code == "DOCUMENT_JSON_INVALID"


def _invalid(data):
    with pytest.raises(ExtractionError) as caught:
        serialization.loads(json.dumps(data).encode(), max_bytes=10_000_000)
    assert caught.value.code == "DOCUMENT_JSON_INVALID"


@pytest.mark.parametrize(
    "source", [[[]], [[1]], [[1, "a", "b"]], [[1, "a", 2]], ["x"], [[0, "a"]], "x"]
)
def test_malformed_source_is_a_stable_error(source):
    data = serialization.to_data(rich_document())
    data["chapters"][0]["blocks"][0]["source"] = source
    _invalid(data)
    with pytest.raises(ExtractionError) as caught:
        serialization.diagnostics_from_data(
            [{"code": "A", "message": "m", "severity": "info", "source": source, "count": 1}]
        )
    assert caught.value.code == "DOCUMENT_JSON_INVALID"


@pytest.mark.parametrize(
    "item",
    [
        {"code": "A", "message": "m", "severity": "info", "source": [], "count": 1, "x": 1},
        {"code": "A", "message": "m", "severity": "nope", "source": [], "count": 1},
        {"code": "A", "message": "m", "severity": "info", "source": [[1]], "count": 1},
    ],
)
def test_malformed_diagnostics_are_a_stable_error(item):
    with pytest.raises(ExtractionError) as caught:
        serialization.diagnostics_from_data([item])
    assert caught.value.code == "DOCUMENT_JSON_INVALID"


def _cell():
    return {"runs": [], "colspan": 1, "rowspan": 1, "header": False}


def _doc_with(block):
    data = serialization.to_data(rich_document())
    data["chapters"] = [{"id": "c", "heading": None, "blocks": [block]}]
    data["footnotes"] = []
    return data


def test_pathological_table_is_refused_quickly():
    import time

    cell = {**_cell(), "colspan": 1000}
    rows = [[dict(cell) for _ in range(3)] for _ in range(1000)]  # largura 3000
    data = _doc_with({"t": "table", "id": "t", "header_rows": 0, "rows": rows})
    start = time.perf_counter()
    _invalid(data)
    assert time.perf_counter() - start < 0.5


def test_table_limits_are_enforced_at_construction():
    from prometeu.document.model import Cell, Table

    with pytest.raises(ValueError):
        Table("t", 0, ((Cell((), colspan=1001),),))
    with pytest.raises(ValueError):
        Table("t", 0, tuple((Cell(()),) for _ in range(10_001)))
    with pytest.raises(ValueError):
        Table("t", 0, ((Cell(()),) * 1000,) * 1001)
    Table("t", 0, ((Cell((), colspan=1000),),))


def _nested(levels):
    node = {"t": "list", "id": f"l{levels}", "ordered": False, "start": 1, "items": []}
    node["items"] = [{"id": f"i{levels}", "runs": [], "children": []}]
    for level in range(levels - 1, 0, -1):
        parent = {"t": "list", "id": f"l{level}", "ordered": False, "start": 1, "items": []}
        parent["items"] = [{"id": f"i{level}", "runs": [], "children": [node]}]
        node = parent
    return node


def test_list_depth_is_limited_without_relying_on_recursion():
    serialization.from_data(_doc_with(_nested(32)))
    _invalid(_doc_with(_nested(33)))


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d.update(extra=1),
        lambda d: d["metadata"].update(extra=1),
        lambda d: d["chapters"][0].update(extra=1),
        lambda d: d["chapters"][0]["blocks"][0].update(extra=1),
        lambda d: d["chapters"][0]["blocks"][0]["runs"][0].update(extra=1),
        lambda d: d["chapters"][0]["blocks"][0]["runs"][5]["link"].update(extra=1),
        lambda d: d["footnotes"][0].update(extra=1),
        lambda d: d["footnotes"][0]["blocks"][0].update(extra=1),
        lambda d: d["chapters"][0]["blocks"][0]["source"].append([1, "a", "b"]),
    ],
)
def test_unknown_keys_and_long_pairs_are_refused(mutation):
    data = serialization.to_data(rich_document())
    mutation(data)
    _invalid(data)
