import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

import pytest

from prometeu.document.contracts import ConversionLimits, ExtractionError, WorkerRequest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Job Objects")
ROOT = Path(__file__).resolve().parents[2]
HOSTILE = "tests.support.hostile_worker"


def _supervisor():
    from prometeu.supervision.windows import WindowsSupervisor

    return WindowsSupervisor()


def _request(mode: str, limits: ConversionLimits, **body) -> WorkerRequest:
    return WorkerRequest(
        module=HOSTILE,
        body={"mode": mode, "limits": asdict(limits), **body},
        error_prefix="TEST",
    )


def _alive(pid: int) -> bool:
    import ctypes

    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED
    if not handle:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(handle)
    return code.value == 259  # STILL_ACTIVE


def test_memory_overrun_is_stopped_by_the_job_limit():
    limits = ConversionLimits(memory_bytes=200 * 1024 * 1024, timeout_seconds=20)
    with pytest.raises(ExtractionError) as caught:
        _supervisor().run(_request("alloc", limits), limits)
    assert caught.value.code == "TEST_MEMORY_LIMIT"


def test_cpu_loop_is_stopped_by_the_job_time_limit():
    limits = ConversionLimits(cpu_seconds=1, timeout_seconds=30)
    started = time.monotonic()
    with pytest.raises(ExtractionError) as caught:
        _supervisor().run(_request("spin", limits), limits)
    assert caught.value.code == "TEST_CPU_LIMIT"
    assert time.monotonic() - started < 15


def test_wall_clock_terminates_the_whole_job(tmp_path):
    pid_file = tmp_path / "pid"
    limits = ConversionLimits(timeout_seconds=1.0)
    with pytest.raises(ExtractionError) as caught:
        _supervisor().run(_request("sleep", limits, pid_file=str(pid_file)), limits)
    assert caught.value.code == "TEST_TIMEOUT"
    assert not _alive(int(pid_file.read_text()))


def test_dead_supervisor_kills_the_worker(tmp_path):
    from prometeu.supervision.windows import worker_launch

    pid_file = tmp_path / "pid"
    script = (
        "import sys\n"
        "from dataclasses import asdict\n"
        "from prometeu.supervision.windows import WindowsSupervisor\n"
        "from prometeu.document.contracts import ConversionLimits, WorkerRequest\n"
        "limits = ConversionLimits(timeout_seconds=60)\n"
        f"request = WorkerRequest(module='{HOSTILE}', error_prefix='TEST',\n"
        "    body={'mode': 'sleep', 'pid_file': sys.argv[1], 'limits': asdict(limits)})\n"
        "WindowsSupervisor().run(request, limits)\n"
    )
    # O launcher do venv criaria um filho: o pai do teste precisa ser o interpretador real.
    executable, env = worker_launch()
    parent = subprocess.Popen(
        [executable, "-c", script, str(pid_file)], cwd=ROOT, env=env, stderr=subprocess.DEVNULL
    )
    worker_pid = 0
    try:
        stop = time.monotonic() + 15
        while not pid_file.exists() and time.monotonic() < stop:
            time.sleep(0.05)
        worker_pid = int(pid_file.read_text())
    finally:
        parent.kill()
        parent.wait()
    stop = time.monotonic() + 5
    while _alive(worker_pid) and time.monotonic() < stop:
        time.sleep(0.05)
    assert not _alive(worker_pid)


def test_child_creation_is_blocked_inside_the_job():
    limits = ConversionLimits(timeout_seconds=20)
    response = _supervisor().run(_request("spawn", limits), limits)
    assert response.body["result"]["spawned"] is False


def test_real_pdf_inspection_runs_under_the_job():
    from prometeu.document.contracts import DocumentKind
    from prometeu.extraction import PdfPlumberExtractor

    limits = ConversionLimits(timeout_seconds=30)
    inspection = PdfPlumberExtractor(_supervisor()).inspect(
        ROOT / "tests" / "fixtures" / "sample.pdf", limits
    )
    assert inspection.kind is DocumentKind.TEXTUAL
