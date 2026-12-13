import ast
from pathlib import Path

from tests.conftest import POSIX_ONLY


def test_every_listed_nodeid_still_exists():
    for nodeid in POSIX_ONLY:
        path, _, name = nodeid.partition("::")
        function = name.split("[")[0]
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        assert any(isinstance(n, ast.FunctionDef) and n.name == function for n in ast.walk(tree)), (
            nodeid
        )
