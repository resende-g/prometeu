import os
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from prometeu.document.contracts import ConversionLimits, ExtractionError, WorkerRequest
from prometeu.supervision import PosixSupervisor

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="supervisor POSIX")
SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "sample.pdf"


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


def test_ipc_ceiling_stops_a_flooding_worker():
    root = Path(__file__).resolve().parents[2]
    limits = ConversionLimits(timeout_seconds=30)
    request = WorkerRequest(
        module="tests.support.hostile_worker",
        body={"mode": "flood", "limits": asdict(limits)},
        error_prefix="TEST",
    )
    with pytest.raises(ExtractionError) as caught:
        PosixSupervisor(extra_pythonpath=(str(root),)).run(request, limits)
    assert caught.value.code == "TEST_IPC_LIMIT"


def test_sigxcpu_is_reported_as_the_cpu_limit():
    root = Path(__file__).resolve().parents[2]
    limits = ConversionLimits(timeout_seconds=30)
    request = WorkerRequest(
        module="tests.support.hostile_worker",
        body={"mode": "cpu_limit", "limits": asdict(limits)},
        error_prefix="TEST",
    )
    with pytest.raises(ExtractionError) as caught:
        PosixSupervisor(extra_pythonpath=(str(root),)).run(request, limits)
    assert caught.value.code == "TEST_CPU_LIMIT"
