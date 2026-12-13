"""Configuração compartilhada mínima; fixtures sintéticas ficam em tests/support."""

import sys

import pytest

_SAFETY = "tests/unit/test_safety.py::"
_ALIAS = f"{_SAFETY}test_input_alias_is_rejected_even_with_force"
_DESKTOP = "tests/integration/test_desktop_"
_BRIDGE = "a bridge do desktop recusa Windows (PLATFORM_UNSUPPORTED)"
_SYMLINK = "criar symlink exige privilégio no Windows (WinError 1314)"

# Testes inerentemente POSIX: rodam sem edição em Linux/macOS e são pulados no Windows,
# com motivo. Lista explícita; test_conftest_skiplist.py garante que os ids existem.
POSIX_ONLY: dict[str, str] = {
    f"{_SAFETY}test_snapshot_pins_open_inode_and_hashes_content": (
        "Windows não renomeia arquivo aberto sem FILE_SHARE_DELETE"
    ),
    f"{_SAFETY}test_global_deadline_is_effective_and_restores_handler": (
        "SIGALRM/setitimer não existem no Windows (o prazo é cooperativo)"
    ),
    f"{_SAFETY}test_existing_timer_is_not_replaced": "setitimer não existe no Windows",
    f"{_SAFETY}test_fifo_is_rejected_without_blocking": "os.mkfifo não existe no Windows",
    "tests/unit/test_extraction.py::test_fifo_is_rejected_without_blocking": (
        "os.mkfifo não existe no Windows"
    ),
    f"{_ALIAS}[False-symlink]": _SYMLINK,
    f"{_ALIAS}[True-symlink]": _SYMLINK,
    "tests/integration/test_conversion.py::test_slow_fsync_times_out_before_publication": (
        "depende de SIGALRM interromper o fsync; no Windows o prazo é entre etapas"
    ),
    "tests/unit/test_extraction.py::test_memory_limit_is_supervised": (
        "Job Object recusa limite de memória de 1 byte "
        "(SUPERVISION_UNAVAILABLE em vez de MEMORY_LIMIT)"
    ),
    f"{_DESKTOP}conversion.py::test_bridge_runs_real_pipeline_and_exports_metadata": _BRIDGE,
    f"{_DESKTOP}inspection.py::test_bridge_real_subprocess_unicode_path_and_safe_errors": _BRIDGE,
}
MAX_NODEID_FOR_WINDOWS = 30_000  # PYTEST_CURRENT_TEST estoura 32.767 caracteres


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if sys.platform != "win32":
        return
    oversized = [item for item in items if len(item.nodeid) > MAX_NODEID_FOR_WINDOWS]
    if oversized:
        # skip não basta: o teardown ainda grava o nodeid em PYTEST_CURRENT_TEST e estoura.
        config.hook.pytest_deselected(items=oversized)
        items[:] = [item for item in items if item not in oversized]
    for item in items:
        reason = POSIX_ONLY.get(item.nodeid)
        if reason:
            item.add_marker(pytest.mark.skip(reason=reason))
