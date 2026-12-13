import json

import pytest
from tests.support.semantic import rich_document

from prometeu import worker
from prometeu.document.contracts import ExportError, InputError, UnsupportedDocumentError
from prometeu.document.ingest import ReadResult


@pytest.fixture(autouse=True)
def _no_process_limits(monkeypatch):
    """Sem isto o worker aplicaria RLIMIT_CPU/AS ao próprio pytest, sem volta (o limite
    rígido não sobe) e o processo morreria ao passar de poucos segundos de CPU."""
    monkeypatch.setattr(worker, "apply_resource_limits", lambda limits: None)


def _body(**overrides):
    request = {"format": "pdf", "limits": {"cpu_seconds": 5, "memory_bytes": 1 << 30}}
    return json.dumps({**request, **overrides}).encode()


def _failing(error: BaseException):
    def reader(fd, request):
        raise error

    return reader


@pytest.mark.parametrize(
    ("error", "category", "code"),
    [
        (InputError("INPUT_TOO_LARGE", "x"), "input", "INPUT_TOO_LARGE"),
        (UnsupportedDocumentError("EPUB_DRM", "x"), "unsupported", "EPUB_DRM"),
        (ExportError("EPUB_UNSUPPORTED_BLOCK", "x"), "extraction", "EPUB_UNSUPPORTED_BLOCK"),
        (MemoryError(), "extraction", "WORKER_MEMORY_LIMIT"),
        (RuntimeError("TEXTO-SECRETO"), "extraction", "WORKER_FAILED"),
    ],
)
def test_reader_failures_become_stable_replies(monkeypatch, error, category, code):
    monkeypatch.setattr(worker, "input_fd", lambda request: 0)
    monkeypatch.setitem(worker.READERS, "fake", _failing(error))
    reply = worker._reply(_body(format="fake"))
    assert reply["ok"] is False
    assert reply["error"]["category"] == category
    assert reply["error"]["code"] == code
    assert "SECRETO" not in json.dumps(reply)


def test_registered_reader_result_is_serialized(monkeypatch):
    monkeypatch.setattr(worker, "input_fd", lambda request: 0)
    monkeypatch.setitem(worker.READERS, "fake", lambda fd, request: ReadResult(rich_document()))
    reply = worker._reply(_body(format="fake"))
    assert reply["ok"] is True
    assert reply["result"]["diagnostics"] == []
    assert reply["result"]["document"]["id"] == "doc-1"


def test_control_message_that_is_not_an_object_is_a_worker_failure():
    reply = worker._reply(b"[1]")
    assert reply["error"]["code"] == "WORKER_FAILED"


def test_oversized_reply_becomes_document_json_limit(monkeypatch):
    monkeypatch.setattr(worker, "MAX_IPC_BYTES", 200)
    reply = {"ok": True, "result": {"document": {"x": "y" * 500}}}
    decoded = json.loads(worker._encode(reply))
    assert decoded["ok"] is False
    assert decoded["error"]["code"] == "DOCUMENT_JSON_LIMIT"
