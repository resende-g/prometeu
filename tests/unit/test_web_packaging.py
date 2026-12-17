"""Empacotamento da interface web (I10): o wheel precisa levar ``web/static/``."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_package_data_inclui_web_static() -> None:
    dados = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    pacote = dados["tool"]["setuptools"]["package-data"]["prometeu"]
    assert "web/static/**" in pacote


def test_scripts_de_build_do_frontend() -> None:
    pacote = json.loads((RAIZ / "web/frontend/package.json").read_text(encoding="utf-8"))
    scripts = pacote["scripts"]
    assert scripts["build"].endswith("vite build")
    assert "src/prometeu/web/static" in scripts["build:prod"]
    assert "vite build" in scripts["build:prod"]
    assert (RAIZ / "web/frontend/package-lock.json").is_file()


def test_wheel_contem_assets(tmp_path: Path) -> None:
    resultado = subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--outdir", str(tmp_path), str(RAIZ)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert resultado.returncode == 0, resultado.stderr[-2000:]
    rodas = list(tmp_path.glob("prometeu-*.whl"))
    assert len(rodas) == 1
    with zipfile.ZipFile(rodas[0]) as wheel:
        nomes = wheel.namelist()
    assert "prometeu/web/static/index.html" in nomes
