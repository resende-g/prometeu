"""I14: versão 0.3.0 coerente e job Node ``web`` no CI, com actions fixadas por SHA."""

import re
import tomllib
from pathlib import Path

import prometeu

_RAIZ = Path(__file__).resolve().parents[2]
_VERSAO = "0.3.0"


def test_versao_do_pacote_e_a_do_pyproject() -> None:
    # A 0.3.0 fechou o gate I; versões seguintes (0.3.1, gate J) mantêm a coerência.
    projeto = tomllib.loads((_RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    assert projeto["project"]["version"] == prometeu.__version__
    assert tuple(map(int, prometeu.__version__.split("."))) >= (0, 3, 0)


def test_changelog_tem_a_entrada_da_versao() -> None:
    changelog = (_RAIZ / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## \[{re.escape(_VERSAO)}\]", changelog, re.M)


def _job_web() -> str:
    ci = (_RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    achado = re.search(r"^  web:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", ci, re.M | re.S)
    assert achado, "o ci.yml precisa do job 'web'"
    return achado.group(1)


def test_job_web_roda_npm_ci_lint_typecheck_test_build() -> None:
    job = _job_web()
    assert "working-directory: web/frontend" in job
    for comando in ("npm ci", "npm run lint", "npm run typecheck", "npm run test", "npm run build"):
        assert comando in job, comando
    assert "cache-dependency-path: web/frontend/package-lock.json" in job


def test_actions_do_ci_fixadas_por_sha() -> None:
    for arquivo in sorted((_RAIZ / ".github" / "workflows").glob("*.yml")):
        usos = re.findall(r"uses:\s*(\S+)", arquivo.read_text(encoding="utf-8"))
        assert usos, arquivo.name
        for uso in usos:
            if not uso.startswith("./.github/workflows/"):
                assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", uso), f"{arquivo.name}: {uso}"
