import subprocess
import sys
from pathlib import Path

from tests.conftest import POSIX_ONLY

ROOT = Path(__file__).resolve().parents[2]


def test_every_listed_nodeid_still_exists():
    """Cada id da lista (inclusive `[False-symlink]`) tem de ser coletado de fato."""
    files = sorted({nodeid.partition("::")[0] for nodeid in POSIX_ONLY})
    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *files],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    ids = set(collected.stdout.splitlines())
    missing = sorted(nodeid for nodeid in POSIX_ONLY if nodeid not in ids)
    assert not missing, missing
