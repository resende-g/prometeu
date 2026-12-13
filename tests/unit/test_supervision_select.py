import hashlib
import os
import sys

import pytest

from prometeu import supervision
from prometeu.document.contracts import ExtractionError
from prometeu.extraction import pdfplumber_adapter as adapter
from prometeu.supervision import windows


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX")
def test_posix_platforms_get_the_posix_supervisor():
    assert isinstance(supervision.select_supervisor(), supervision.PosixSupervisor)


def test_unknown_platform_is_refused_with_a_stable_code(monkeypatch):
    monkeypatch.setattr(sys, "platform", "plan9")
    with pytest.raises(ExtractionError) as caught:
        supervision.select_supervisor()
    assert caught.value.code == "SUPERVISION_UNAVAILABLE"


def test_job_assembly_failure_is_refused_not_degraded(monkeypatch):
    def broken(self):
        raise OSError("sem job")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(windows.WindowsSupervisor, "__init__", broken)
    with pytest.raises(ExtractionError) as caught:
        supervision.select_supervisor()
    assert caught.value.code == "SUPERVISION_UNAVAILABLE"


def test_worker_refuses_a_snapshot_whose_hash_changed(tmp_path):
    path = tmp_path / "snap.pdf"
    path.write_bytes(b"%PDF-1.4 original")
    good = hashlib.sha256(b"%PDF-1.4 original").hexdigest()
    os.close(adapter._input_fd({"path": str(path), "sha256": good}))
    with pytest.raises(adapter._WorkerFailure) as caught:
        adapter._input_fd({"path": str(path), "sha256": "0" * 64})
    assert caught.value.code == "INPUT_CHANGED"
