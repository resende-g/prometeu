import ctypes

import pytest

from prometeu.supervision import windows


def test_job_structures_match_the_win64_abi():
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        pytest.skip("layout Win64")
    assert ctypes.sizeof(windows._BasicLimit) == 64
    assert ctypes.sizeof(windows._ExtendedLimit) == 144
    assert windows._BasicLimit.LimitFlags.offset == 16
    assert windows._BasicLimit.ActiveProcessLimit.offset == 40
    assert windows._ExtendedLimit.ProcessMemoryLimit.offset == 112
    assert windows.LIMIT_PROCESS_MEMORY == 0x100
    assert windows.LIMIT_PROCESS_TIME == 0x2
    assert windows.LIMIT_KILL_ON_JOB_CLOSE == 0x2000
    assert windows.LIMIT_ACTIVE_PROCESS == 0x8
