"""Supervisor Windows: worker preso num Job Object antes de receber o pedido.

Limites do Job: memória por processo, tempo de CPU por processo, ``KILL_ON_JOB_CLOSE``
(supervisor morto fecha o Job e mata o worker) e ``ACTIVE_PROCESS_LIMIT = 1`` (o worker
não cria filhos). O worker só lê o pedido do stdin depois de atribuído ao Job. O módulo
importa em qualquer plataforma (testes de layout); a API do Windows só é tocada em
``WindowsSupervisor``.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from prometeu.document.contracts import (
    MAX_IPC_BYTES,
    ConversionLimits,
    ExtractionError,
    InputError,
    WorkerRequest,
    WorkerResponse,
)
from prometeu.supervision._environment import worker_environment

LIMIT_PROCESS_TIME = 0x2
LIMIT_ACTIVE_PROCESS = 0x8
LIMIT_PROCESS_MEMORY = 0x100
LIMIT_KILL_ON_JOB_CLOSE = 0x2000

_EXTENDED_LIMIT_INFORMATION = 9
_BASIC_ACCOUNTING_INFORMATION = 1
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_CREATE_NO_WINDOW = 0x08000000
_CPU_TICKS_PER_SECOND = 10_000_000  # unidades de 100 ns
_POLL_SECONDS = 0.02
_DEGRADED_RATIO = 0.9  # pico/limite a partir do qual a morte sem resposta conta como limite

_UNAVAILABLE = (
    "Nenhum mecanismo de supervisão disponível; a ingestão recusa em vez de rodar sem limites."
)


class _BasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in ("a", "b", "c", "d", "e", "f")]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimit),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _BasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", ctypes.c_uint32),
        ("TotalProcesses", ctypes.c_uint32),
        ("ActiveProcesses", ctypes.c_uint32),
        ("TotalTerminatedProcesses", ctypes.c_uint32),
    ]


class _Api:
    """``kernel32`` com ``argtypes``/``restype`` explícitos (handles têm 64 bits)."""

    create_job: Any
    set_information: Any
    query_information: Any
    assign: Any
    terminate: Any
    open_process: Any
    close: Any

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OSError("Job Objects só existem no Windows.")
        kernel32 = ctypes.WinDLL("kernel32", use_errno=True)
        handle, dword, boolean, pointer = (
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_int,
            ctypes.c_void_p,
        )
        self.create_job = _bind(kernel32, "CreateJobObjectW", [pointer, ctypes.c_wchar_p], handle)
        self.set_information = _bind(
            kernel32, "SetInformationJobObject", [handle, ctypes.c_int, pointer, dword], boolean
        )
        self.query_information = _bind(
            kernel32,
            "QueryInformationJobObject",
            [handle, ctypes.c_int, pointer, dword, pointer],
            boolean,
        )
        self.assign = _bind(kernel32, "AssignProcessToJobObject", [handle, handle], boolean)
        self.terminate = _bind(kernel32, "TerminateJobObject", [handle, ctypes.c_uint], boolean)
        self.open_process = _bind(kernel32, "OpenProcess", [dword, boolean, dword], handle)
        self.close = _bind(kernel32, "CloseHandle", [handle], boolean)


def _bind(library: Any, name: str, argtypes: list[Any], restype: Any) -> Any:
    function = getattr(library, name)  # AttributeError se a função não existir
    function.argtypes = argtypes
    function.restype = restype
    return function


class _Job:
    def __init__(self, api: _Api, limits: ConversionLimits) -> None:
        self._api = api
        handle = api.create_job(None, None)
        if not handle:
            raise OSError("CreateJobObjectW falhou")
        self.handle: int | None = handle
        info = _ExtendedLimit()
        basic = info.BasicLimitInformation
        basic.LimitFlags = (
            LIMIT_PROCESS_MEMORY
            | LIMIT_PROCESS_TIME
            | LIMIT_KILL_ON_JOB_CLOSE
            | LIMIT_ACTIVE_PROCESS
        )
        basic.PerProcessUserTimeLimit = (
            max(1, math.ceil(limits.cpu_seconds)) * _CPU_TICKS_PER_SECOND
        )
        basic.ActiveProcessLimit = 1
        info.ProcessMemoryLimit = int(limits.memory_bytes)
        if not api.set_information(
            handle, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
        ):
            self.close()
            raise OSError("SetInformationJobObject falhou")

    def assign(self, pid: int) -> None:
        process = self._api.open_process(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, 0, pid)
        if not process:
            raise OSError("OpenProcess falhou")
        try:
            if not self._api.assign(self.handle, process):
                raise OSError("AssignProcessToJobObject falhou")
        finally:
            self._api.close(process)

    def terminate(self) -> None:
        if self.handle is not None:
            self._api.terminate(self.handle, 1)

    def peak_memory(self) -> int:
        info = _ExtendedLimit()
        if self.handle is None or not self._api.query_information(
            self.handle,
            _EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        ):
            return 0
        return int(info.PeakProcessMemoryUsed)

    def user_seconds(self) -> float:
        info = _BasicAccounting()
        if self.handle is None or not self._api.query_information(
            self.handle,
            _BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        ):
            return 0.0
        return float(info.TotalUserTime) / _CPU_TICKS_PER_SECOND

    def close(self) -> None:
        if self.handle is not None:
            handle, self.handle = self.handle, None
            self._api.close(handle)


def _allowed_entries() -> list[str]:
    """Entradas de ``sys.path`` que o worker pode receber em ``PYTHONPATH``.

    Só o venv (``site-packages``) e a raiz do pacote instalado (``src`` num editable).
    O cwd, o diretório do script do pai e qualquer outro diretório ficam de fora: um
    módulo plantado ali sombrearia a biblioteca padrão no arranque do worker.
    """
    prefix = os.path.normcase(os.path.abspath(sys.prefix))
    here = os.path.dirname(os.path.abspath(__file__))  # .../src/prometeu/supervision
    package_root = os.path.normcase(os.path.dirname(os.path.dirname(here)))
    entries: list[str] = []
    for entry in sys.path:
        if not entry:
            continue
        absolute = os.path.abspath(entry)
        folded = os.path.normcase(absolute)
        inside_venv = folded == prefix or folded.startswith(prefix + os.sep)
        if (inside_venv or folded == package_root) and absolute not in entries:
            entries.append(absolute)
    return entries


def worker_launch(extra_pythonpath: Sequence[str] = ()) -> tuple[str, dict[str, str]]:
    """Executável e ambiente do worker.

    O ``python.exe`` de um venv do Windows é um launcher que cria o interpretador real
    como processo filho, o que violaria ``ACTIVE_PROCESS_LIMIT = 1``. Num venv, inicia-se o
    interpretador base direto, com as entradas do venv em ``PYTHONPATH``. O ``PYTHONPATH``
    do pai nunca é herdado; ``extra_pythonpath`` existe para os testes.
    """
    base = getattr(sys, "_base_executable", sys.executable)
    if sys.prefix == sys.base_prefix or os.path.normcase(base) == os.path.normcase(sys.executable):
        return sys.executable, worker_environment(extra_pythonpath)
    return base, worker_environment([*_allowed_entries(), *extra_pythonpath])


def _hash_input(pedido: WorkerRequest, max_bytes: int) -> tuple[str, str]:
    """Caminho absoluto resolvido e SHA-256 do arquivo, lendo no máximo ``max_bytes``.

    Com ``pedido.fd`` já validado, o hash é calculado sobre ele (posição restaurada);
    sem descritor, abre-se o caminho com ``fstat`` + ``S_ISREG``.
    """
    assert pedido.path is not None
    resolved = str(Path(pedido.path).resolve())
    if pedido.fd is not None:
        position = os.lseek(pedido.fd, 0, os.SEEK_CUR)
        try:
            os.lseek(pedido.fd, 0, os.SEEK_SET)
            return resolved, _bounded_digest(pedido.fd, max_bytes)
        finally:
            os.lseek(pedido.fd, position, os.SEEK_SET)
    fd = os.open(resolved, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise InputError("INPUT_NOT_FILE", "Entrada deve ser um arquivo regular.")
        if info.st_size > max_bytes:
            raise InputError("INPUT_TOO_LARGE", "Arquivo excede o limite de bytes de entrada.")
        return resolved, _bounded_digest(fd, max_bytes)
    finally:
        os.close(fd)


def _bounded_digest(fd: int, max_bytes: int) -> str:
    digest = hashlib.sha256()
    total = 0
    while True:
        chunk = os.read(fd, min(1024 * 1024, max_bytes + 1 - total))
        if not chunk:
            return digest.hexdigest()
        total += len(chunk)
        if total > max_bytes:
            raise InputError("INPUT_TOO_LARGE", "Arquivo excede o limite de bytes de entrada.")
        digest.update(chunk)


class WindowsSupervisor:
    def __init__(self, extra_pythonpath: Sequence[str] = ()) -> None:
        self._api = _Api()
        # Explícito e vazio em produção: o worker nunca herda PYTHONPATH nem o cwd.
        self._extra_pythonpath = tuple(extra_pythonpath)

    def run(self, pedido: WorkerRequest, limits: ConversionLimits) -> WorkerResponse:
        prefix = pedido.error_prefix
        request = dict(pedido.body)
        if pedido.path is not None:
            try:
                request["path"], request["sha256"] = _hash_input(pedido, limits.max_input_bytes)
            except OSError:
                raise InputError(
                    "INPUT_UNREADABLE", "Arquivo de entrada não pôde ser aberto."
                ) from None
        encoded = json.dumps(request, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_IPC_BYTES:
            raise ExtractionError(
                f"{prefix}_IPC_LIMIT", "Dados de controle excedem o limite interno."
            )

        try:
            job = _Job(self._api, limits)
        except OSError:
            raise ExtractionError("SUPERVISION_UNAVAILABLE", _UNAVAILABLE) from None

        deadline = time.monotonic() + limits.timeout_seconds
        process: subprocess.Popen[bytes] | None = None
        output = bytearray()
        flags = {"ipc": False}
        threads: list[threading.Thread] = []
        stop_reason: str | None = None
        try:
            executable, environment = worker_launch(self._extra_pythonpath)
            try:
                process = subprocess.Popen(
                    [executable, "-P", "-m", pedido.module],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=environment,
                    creationflags=_CREATE_NO_WINDOW,
                )
                # O interpretador já arrancou, mas nenhum dado do arquivo foi lido nem
                # enviado: o pedido só segue depois do assign ao Job.
                job.assign(process.pid)
            except OSError:
                raise ExtractionError("SUPERVISION_UNAVAILABLE", _UNAVAILABLE) from None
            assert process.stdin is not None and process.stdout is not None

            threads = [
                threading.Thread(target=_write, args=(process.stdin, encoded), daemon=True),
                threading.Thread(target=_read, args=(process.stdout, output, flags), daemon=True),
            ]
            for thread in threads:
                thread.start()

            while process.poll() is None:
                if time.monotonic() >= deadline:
                    stop_reason = "timeout"
                elif flags["ipc"]:
                    stop_reason = "ipc"
                elif job.peak_memory() > limits.memory_bytes:
                    stop_reason = "memory"
                if stop_reason is not None:
                    job.terminate()
                    break
                time.sleep(_POLL_SECONDS)
            process.wait()
            for thread in threads:
                thread.join(timeout=5)
            peak = job.peak_memory()
            user_seconds = job.user_seconds()
        finally:
            if process is not None and process.poll() is None:
                job.terminate()
                process.kill()  # cobre o worker que não chegou a entrar no Job
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            for thread in threads:
                thread.join(timeout=5)
            job.close()  # KILL_ON_JOB_CLOSE
            if process is not None:
                for stream in (process.stdin, process.stdout):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:
                            pass

        if stop_reason == "timeout":
            raise ExtractionError(
                f"{prefix}_TIMEOUT", "Processamento do PDF excedeu o tempo limite."
            )
        if stop_reason == "memory":
            raise ExtractionError(
                f"{prefix}_MEMORY_LIMIT", "Processamento do PDF excedeu a memória limite."
            )
        if stop_reason == "ipc" or len(output) > MAX_IPC_BYTES:
            raise ExtractionError(
                f"{prefix}_IPC_LIMIT", "Resposta do parser excedeu o limite interno."
            )
        if not output:
            if peak >= limits.memory_bytes * _DEGRADED_RATIO:
                raise ExtractionError(
                    f"{prefix}_MEMORY_LIMIT", "Processamento do PDF excedeu a memória limite."
                )
            if user_seconds >= limits.cpu_seconds * _DEGRADED_RATIO:
                raise ExtractionError(
                    f"{prefix}_CPU_LIMIT", "Processamento do PDF excedeu o limite de CPU."
                )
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
        return (
            "tempo_de_parede",
            "job_process_memory",
            "job_process_time",
            "job_kill_on_close",
            "job_active_process_limit",
        )


def _write(stream: Any, data: bytes) -> None:
    try:
        stream.write(data)
        stream.flush()
    except OSError:
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _read(stream: Any, output: bytearray, flags: dict[str, bool]) -> None:
    try:
        while chunk := stream.read1(65536):
            output.extend(chunk)
            if len(output) > MAX_IPC_BYTES:
                flags["ipc"] = True
                return
    except (OSError, ValueError):
        pass
