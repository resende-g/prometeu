"""Layout do vault (design, seção 6.1) e validação de caminhos.

O Prometeu **não cria** o vault: a raiz precisa existir. Escreve só dentro de
``prometeu/`` e de ``.prometeu/``. Nenhum componente do caminho abaixo da raiz pode ser
link simbólico nem junção/ponto de reanálise do Windows, e os nomes de arquivo são sempre
nomes simples (sem separador, ``..``, unidade, NUL, nome reservado do Windows).
"""

import os
import re
import stat
from pathlib import Path

from prometeu.document.contracts import InputError

FOLDERS = (
    "documentos",
    "normas",
    "julgados",
    "orgaos",
    "obras",
    "pessoas",
    "anexos",
    "_entrada",
)
ROOT_FOLDER = "prometeu"
INDEX_FOLDER = ".prometeu"
MAX_NAME_LENGTH = 200

_OUTSIDE = "VAULT_PATH_OUTSIDE"
_FORBIDDEN_CHARS = re.compile(r"[\x00-\x1f\x7f/\\:*?\"<>|]")
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{n}" for n in range(1, 10)}
    | {f"LPT{n}" for n in range(1, 10)}
)


def _outside(message: str = "Caminho fora do vault ou não permitido.") -> InputError:
    return InputError(_OUTSIDE, message)


def check_name(name: str, suffix: str | None = None) -> None:
    """Recusa tudo que não seja um nome simples de arquivo (``suffix``, se dado, é obrigatório)."""
    if (
        not name
        or len(name) > MAX_NAME_LENGTH
        or name in (".", "..")
        or ".." in name
        or _FORBIDDEN_CHARS.search(name)
        or name != name.strip()
        or name.endswith(".")
        or name.split(".", 1)[0].upper() in _RESERVED
        or (suffix is not None and not name.endswith(suffix))
        or (suffix is not None and name == suffix)
    ):
        raise _outside("Nome de arquivo do vault inválido.")


def is_link(info: os.stat_result) -> bool:
    """Link simbólico ou ponto de reanálise (junção) do Windows."""
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


class VaultLayout:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def ensure(self) -> None:
        """Cria ``prometeu/<pastas>`` e ``.prometeu/``; a raiz do vault precisa existir."""
        for parts in (
            *((ROOT_FOLDER, folder) for folder in FOLDERS),
            (INDEX_FOLDER,),
        ):
            self.directory(*parts, create=True)

    def directory(self, *parts: str, create: bool = False) -> Path:
        """Diretório ``root/<parts>``, conferido componente a componente.

        Componente existente que seja link, junção ou não-diretório é recusado. Com
        ``create`` os que faltam são criados. Sem ``create``, a parte que não existe ainda
        não é conferida (nada nela a desviaria para fora).
        """
        if not self.root.is_dir():
            raise InputError("VAULT_NOT_FOUND", "A pasta do vault não existe.")
        for part in parts:
            check_name(part)
        current = self.root
        for part in parts:
            current = current / part
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                if not create:
                    return self.root.joinpath(*parts)
                try:
                    current.mkdir()
                except FileExistsError:
                    pass
                except OSError as error:
                    raise _outside("Não foi possível criar a pasta do vault.") from error
                info = os.lstat(current)
            if is_link(info) or not stat.S_ISDIR(info.st_mode):
                raise _outside()
        base = self.root.resolve(strict=True)
        if not current.resolve(strict=True).is_relative_to(base):
            raise _outside()
        return current

    def _file(self, folder: str, name: str, suffix: str | None) -> Path:
        if folder not in FOLDERS:
            raise _outside("Pasta desconhecida do vault.")
        check_name(name, suffix)
        path = self.directory(ROOT_FOLDER, folder) / name
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            return path
        if is_link(info):
            raise _outside()
        return path

    def note_path(self, folder: str, name: str) -> Path:
        return self._file(folder, name, ".md")

    def attachment_dir(self, stem: str, *, create: bool = False) -> Path:
        """``prometeu/anexos/<stem>/``, em que ``stem`` é o nome da nota sem ``.md``."""
        check_name(stem + ".md", ".md")
        return self.directory(ROOT_FOLDER, "anexos", stem, create=create)

    def entrada_path(self, name: str) -> Path:
        return self._file("_entrada", name, None)
