"""Supervisor POSIX: processo filho com tempo de parede, CPU e memória limitados.

O pedido viaja como JSON UTF-8 limitado em stdin; o descritor do arquivo de entrada é
herdado por ``pass_fds``. A resposta crua do worker volta em stdout.
"""

from __future__ import annotations

import ctypes
import json
import os
import selectors
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from functools import cache
from typing import Any

from prometeu.document.contracts import (
    MAX_IPC_BYTES,
    ConversionLimits,
    ExtractionError,
    WorkerRequest,
    WorkerResponse,
)
from prometeu.supervision._environment import worker_environment

_POLL_SECONDS = 0.02


class PosixSupervisor:
    def __init__(self, extra_pythonpath: Sequence[str] = ()) -> None:
        # Explícito e vazio em produção: o worker nunca herda PYTHONPATH nem o cwd.
        self._extra_pythonpath = tuple(extra_pythonpath)

    def run(self, pedido: WorkerRequest, limits: ConversionLimits) -> WorkerResponse:
        if sys.platform == "win32":  # pragma: no cover - select_supervisor usa o WindowsSupervisor
            raise ExtractionError(
                "SUPERVISION_UNAVAILABLE", "Supervisor POSIX indisponível no Windows."
            )
        prefix = pedido.error_prefix
        fds = () if pedido.fd is None else (pedido.fd,)
        request = pedido.body if pedido.fd is None else {**pedido.body, "fd": pedido.fd}
        encoded = json.dumps(request, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_IPC_BYTES:
            raise ExtractionError(
                f"{prefix}_IPC_LIMIT", "Dados de controle excedem o limite interno."
            )

        deadline = time.monotonic() + limits.timeout_seconds
        process = subprocess.Popen(
            [sys.executable, "-P", "-m", pedido.module],
            env=worker_environment(self._extra_pythonpath),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            pass_fds=fds,
            close_fds=True,
        )
        assert process.stdin is not None and process.stdout is not None
        input_fd = process.stdin.fileno()
        output_fd = process.stdout.fileno()
        os.set_blocking(input_fd, False)
        os.set_blocking(output_fd, False)
        selector = selectors.DefaultSelector()
        selector.register(input_fd, selectors.EVENT_WRITE)
        selector.register(output_fd, selectors.EVENT_READ)
        sent = 0
        output = bytearray()
        stop_reason: str | None = None

        try:
            while selector.get_map() or process.poll() is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    stop_reason = "timeout"
                    break
                if process.poll() is None:
                    rss = _rss_bytes(process.pid)
                    if rss is None and process.poll() is None:
                        stop_reason = "memory_monitor"
                        break
                    if rss is not None and rss > limits.memory_bytes:
                        stop_reason = "memory"
                        break

                for key, mask in selector.select(min(_POLL_SECONDS, remaining)):
                    if key.fd == input_fd and mask & selectors.EVENT_WRITE:
                        try:
                            sent += os.write(input_fd, encoded[sent:])
                        except BrokenPipeError:
                            sent = len(encoded)
                        if sent == len(encoded):
                            selector.unregister(input_fd)
                            process.stdin.close()
                    elif key.fd == output_fd and mask & selectors.EVENT_READ:
                        chunk = os.read(output_fd, 65536)
                        if chunk:
                            output.extend(chunk)
                            if len(output) > MAX_IPC_BYTES:
                                stop_reason = "ipc"
                                break
                        else:
                            selector.unregister(output_fd)
                if stop_reason is not None:
                    break

            if stop_reason is not None:
                process.kill()
            return_code = process.wait()
        finally:
            selector.close()
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdin.close()
            process.stdout.close()

        if stop_reason == "timeout":
            raise ExtractionError(
                f"{prefix}_TIMEOUT", "Processamento do PDF excedeu o tempo limite."
            )
        if stop_reason == "memory":
            raise ExtractionError(
                f"{prefix}_MEMORY_LIMIT", "Processamento do PDF excedeu a memória limite."
            )
        if stop_reason == "memory_monitor":
            raise ExtractionError(
                f"{prefix}_MEMORY_MONITOR",
                "Monitor de memória do processo isolado ficou indisponível.",
            )
        if stop_reason == "ipc":
            raise ExtractionError(
                f"{prefix}_IPC_LIMIT", "Resposta do parser excedeu o limite interno."
            )
        if return_code < 0 and -return_code == signal.SIGXCPU:
            raise ExtractionError(
                f"{prefix}_CPU_LIMIT", "Processamento do PDF excedeu o limite de CPU."
            )
        if not output:
            raise ExtractionError(f"{prefix}_FAILED", "Processamento isolado do PDF falhou.")
        try:
            response = json.loads(output)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ExtractionError(
                f"{prefix}_PROTOCOL", "Resposta inválida do parser isolado."
            ) from None
        if not isinstance(response, dict):
            raise ExtractionError(f"{prefix}_PROTOCOL", "Resposta inválida do parser isolado.")
        return WorkerResponse(response, self.mecanismos())

    def mecanismos(self) -> tuple[str, ...]:
        mechanisms = ["tempo_de_parede", "rlimit_cpu"]
        if sys.platform.startswith("linux"):
            mechanisms += ["rlimit_as", "rss_proc"]
        elif sys.platform == "darwin":
            mechanisms.append("rss_libproc")
        return tuple(mechanisms)


def _rss_bytes(pid: int) -> int | None:
    if sys.platform.startswith("linux"):
        try:
            with open(f"/proc/{pid}/statm", encoding="ascii") as stream:
                resident_pages = int(stream.read().split()[1])
            return resident_pages * os.sysconf("SC_PAGE_SIZE")
        except (FileNotFoundError, IndexError, OSError, ValueError):
            return None
    if sys.platform == "darwin":
        try:
            buffer = ctypes.create_string_buffer(512)
            function = _darwin_rss_function()
            if function is None:
                return None
            if function(pid, 2, ctypes.byref(buffer)) != 0:  # RUSAGE_INFO_V2
                return None
            return int.from_bytes(buffer.raw[64:72], sys.byteorder)
        except (AttributeError, OSError):
            return None
    return None


@cache
def _darwin_rss_function() -> Any | None:
    try:
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        function = libproc.proc_pid_rusage
        function.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        function.restype = ctypes.c_int
        return function
    except (AttributeError, OSError):
        return None
