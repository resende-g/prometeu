import os
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from prometeu.document.contracts import ConversionLimits, ExtractionError, WorkerRequest
from prometeu.supervision import PosixSupervisor

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="supervisor POSIX")
SAMPLE = Path("tests/fixtures/sample.pdf")


@pytest.fixture
def sample_fd():
    fd = os.open(SAMPLE, os.O_RDONLY)
    yield fd
    os.close(fd)


def _request(fd: int, limits: ConversionLimits) -> WorkerRequest:
    return WorkerRequest(
        module="prometeu.extraction._worker",
        body={"operation": "inspect", "limits": asdict(limits)},
        error_prefix="PDF_INSPECTION",
        fd=fd,
    )


def test_runs_real_worker_and_returns_the_raw_reply(sample_fd):
    limits = ConversionLimits(timeout_seconds=10)
    response = PosixSupervisor().run(_request(sample_fd, limits), limits)
    assert response.body["ok"] is True
    assert response.body["result"]["kind"] == "textual"


def test_wall_timeout_uses_the_prefix_from_the_request(sample_fd):
    limits = ConversionLimits(timeout_seconds=0.001)
    with pytest.raises(ExtractionError) as caught:
        PosixSupervisor().run(_request(sample_fd, limits), limits)
    assert caught.value.code == "PDF_INSPECTION_TIMEOUT"


def test_memory_limit_uses_the_prefix_from_the_request(sample_fd):
    limits = ConversionLimits(memory_bytes=1, timeout_seconds=10)
    with pytest.raises(ExtractionError) as caught:
        PosixSupervisor().run(_request(sample_fd, limits), limits)
    assert caught.value.code == "PDF_INSPECTION_MEMORY_LIMIT"


def test_mechanisms_name_the_controls_actually_applied():
    mechanisms = PosixSupervisor().mecanismos()
    assert "tempo_de_parede" in mechanisms and "rlimit_cpu" in mechanisms
