import tomllib
from pathlib import Path

import prometeu

ROOT = Path(__file__).resolve().parents[2]


def test_package_version_matches_pyproject_and_is_0_3_4():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert prometeu.__version__ == data["project"]["version"] == "0.3.4"
