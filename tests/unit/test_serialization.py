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
