"""Versão do pacote e as notas dela no CHANGELOG, para o workflow ``release``.

``python .github/scripts/notas_da_versao.py versao`` imprime a versão do ``pyproject.toml``;
``... notas`` imprime a seção ``## [<versão>]`` do ``CHANGELOG.md`` sem o título. Sai com erro se
a seção não existe ou está vazia: versão sem notas não é publicada.
"""

import re
import sys
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def versao(raiz: Path = RAIZ) -> str:
    projeto = tomllib.loads((raiz / "pyproject.toml").read_text(encoding="utf-8"))
    return str(projeto["project"]["version"])


def notas(changelog: str, numero: str) -> str:
    achado = re.search(
        rf"^## \[{re.escape(numero)}\][^\n]*\n(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL
    )
    corpo = "" if achado is None else achado.group(1).strip()
    if not corpo:
        raise SystemExit(f"CHANGELOG.md não tem notas para a versão {numero}.")
    return corpo


def main(argv: list[str]) -> int:
    if argv[1:] == ["versao"]:
        print(versao())
    elif argv[1:] == ["notas"]:
        print(notas((RAIZ / "CHANGELOG.md").read_text(encoding="utf-8"), versao()))
    else:
        raise SystemExit("Uso: notas_da_versao.py versao|notas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
