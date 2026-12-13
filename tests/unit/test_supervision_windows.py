import json
import os
import subprocess
import sys
import threading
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

    # O cwd não entra no arranque do worker; o pacote de testes é informado explicitamente.
    return WindowsSupervisor(extra_pythonpath=(str(ROOT),))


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
        f"WindowsSupervisor(extra_pythonpath=({str(ROOT)!r},)).run(request, limits)\n"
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
    # Controle: o mesmo worker, FORA do Job, consegue criar o filho.
    control = subprocess.run(
        [sys.executable, "-m", HOSTILE],
        input=json.dumps({"mode": "spawn"}).encode(),
        capture_output=True,
        cwd=ROOT,
        timeout=30,
        check=True,
    )
    assert json.loads(control.stdout)["result"]["spawned"] is True
    response = _supervisor().run(_request("spawn", limits), limits)
    assert response.body["result"]["spawned"] is False


def test_failed_job_assignment_does_not_hang_and_kills_the_worker(monkeypatch):
    from prometeu.supervision import windows

    started: list[subprocess.Popen[bytes]] = []
    real_popen = subprocess.Popen

    def recording_popen(*args, **kwargs):
        process = real_popen(*args, **kwargs)
        started.append(process)
        return process

    def failing_assign(self, pid):
        raise OSError("assign falhou")

    monkeypatch.setattr(windows.subprocess, "Popen", recording_popen)
    monkeypatch.setattr(windows._Job, "assign", failing_assign)
    limits = ConversionLimits(timeout_seconds=20)
    outcome: list[BaseException] = []

    def attempt() -> None:
        try:
            _supervisor().run(_request("noop", limits), limits)
        except BaseException as error:
            outcome.append(error)

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(timeout=15)
    try:
        assert not thread.is_alive(), "supervisor travou"
        assert isinstance(outcome[0], ExtractionError)
        assert outcome[0].code == "SUPERVISION_UNAVAILABLE"
        assert started and not _alive(started[0].pid)
    finally:
        for process in started:
            process.kill()


def test_ipc_ceiling_stops_a_flooding_worker():
    limits = ConversionLimits(timeout_seconds=30)
    with pytest.raises(ExtractionError) as caught:
        _supervisor().run(_request("flood", limits), limits)
    assert caught.value.code == "TEST_IPC_LIMIT"


def test_small_but_valid_memory_limit_is_enforced():
    limits = ConversionLimits(memory_bytes=64 * 1024 * 1024, timeout_seconds=20)
    with pytest.raises(ExtractionError) as caught:
        _supervisor().run(_request("alloc", limits), limits)
    assert caught.value.code == "TEST_MEMORY_LIMIT"


def _sample_copy(tmp_path):
    target = tmp_path / "sample.pdf"
    target.write_bytes((ROOT / "tests" / "fixtures" / "sample.pdf").read_bytes())
    return target


def test_hash_is_bounded_by_the_input_ceiling(tmp_path, monkeypatch):
    from prometeu.document.contracts import InputError
    from prometeu.supervision import windows

    big = tmp_path / "big.bin"
    big.write_bytes(b"\0" * (10 * 1024 * 1024))
    read_bytes = 0
    real_read = os.read

    def counting_read(fd, size):
        nonlocal read_bytes
        data = real_read(fd, size)
        read_bytes += len(data)
        return data

    monkeypatch.setattr(windows.os, "read", counting_read)
    limits = ConversionLimits(max_input_bytes=1000, timeout_seconds=20)
    fd = os.open(big, os.O_RDONLY | os.O_BINARY)
    try:
        request = WorkerRequest(module=HOSTILE, body={}, error_prefix="TEST", fd=fd, path=big)
        with pytest.raises(InputError) as caught:
            _supervisor().run(request, limits)
    finally:
        os.close(fd)
    assert caught.value.code == "INPUT_TOO_LARGE"
    assert read_bytes <= 1001


def test_hash_without_fd_is_also_bounded(tmp_path):
    from prometeu.document.contracts import InputError

    big = tmp_path / "big.bin"
    big.write_bytes(b"\0" * 4096)
    limits = ConversionLimits(max_input_bytes=1000, timeout_seconds=20)
    request = WorkerRequest(module=HOSTILE, body={}, error_prefix="TEST", path=big)
    with pytest.raises(InputError) as caught:
        _supervisor().run(request, limits)
    assert caught.value.code == "INPUT_TOO_LARGE"


def test_content_swapped_after_hashing_is_reported_as_changed(tmp_path, monkeypatch):
    from prometeu.document.contracts import InputError
    from prometeu.extraction import PdfPlumberExtractor
    from prometeu.supervision import windows

    target = _sample_copy(tmp_path)
    real_hash = windows._hash_input

    def hash_then_swap(*args, **kwargs):
        digest = real_hash(*args, **kwargs)
        target.write_bytes(target.read_bytes() + b"\n% trocado\n")
        return digest

    monkeypatch.setattr(windows, "_hash_input", hash_then_swap)
    limits = ConversionLimits(timeout_seconds=30)
    with pytest.raises(InputError) as caught:
        PdfPlumberExtractor(_supervisor()).inspect(target, limits)
    assert caught.value.code == "INPUT_CHANGED"


def test_real_pdf_inspection_runs_under_the_job():
    from prometeu.document.contracts import DocumentKind
    from prometeu.extraction import PdfPlumberExtractor

    limits = ConversionLimits(timeout_seconds=30)
    inspection = PdfPlumberExtractor(_supervisor()).inspect(
        ROOT / "tests" / "fixtures" / "sample.pdf", limits
    )
    assert inspection.kind is DocumentKind.TEXTUAL
