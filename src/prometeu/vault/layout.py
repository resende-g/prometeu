"""Layout do vault (design, seção 6.1) e validação de caminhos.

O Prometeu **não cria** o vault: a raiz precisa existir. Escreve só dentro de
``prometeu/`` e de ``.prometeu/``. Nenhum componente do caminho abaixo da raiz pode ser
link simbólico nem junção/ponto de reanálise do Windows, e os nomes de arquivo são sempre
nomes simples (sem separador, ``..``, unidade, NUL, nome reservado do Windows).
"""

import os
import re
import stat
import sys
import time
import unicodedata
from contextlib import suppress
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
    "notas",
)
ROOT_FOLDER = "prometeu"
DOCUMENTS_FOLDER = "documentos"
INDEX_FOLDER = ".prometeu"
MAX_NAME_LENGTH = 200
# Limite de um componente: 255 bytes UTF-8 (Linux) ou 255 unidades UTF-16 (NTFS).
_MAX_COMPONENT_UNITS = 255

_OUTSIDE = "VAULT_PATH_OUTSIDE"
_FORBIDDEN_CHARS = re.compile(r"[\x00-\x1f\x7f/\\:*?\"<>|]")
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$"}
    | {f"COM{n}" for n in (*range(1, 10), "¹", "²", "³")}
    | {f"LPT{n}" for n in (*range(1, 10), "¹", "²", "³")}
)
# Propriedade Unicode ``Default_Ignorable_Code_Point`` (DerivedCoreProperties.txt, Unicode 16):
# o Python não a expõe, então a tabela é explícita. Invisíveis fora de ``C*`` (U+034F, seletores
# de variação, preenchedores Hangul) deixariam nomes visualmente idênticos.
_DEFAULT_IGNORABLE = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),  # inclui os seletores de variação suplementares U+E0100–U+E01EF
)
# Barras falsas: não escapam da pasta, mas falsificam o caminho exibido (``a∕b.md``).
_LOOKALIKE_SLASHES = frozenset("\u2215\u2044\u29f8\u29f9\ufe68")
# Temporário que o publicador deixa se o processo morre: ``.<nome>.<12 hex>.tmp``.
_ORPHAN = re.compile(r"\..+\.[0-9a-f]{12}\.tmp")
ORPHAN_AGE_SECONDS = 3600


def _outside(message: str = "Caminho fora do vault ou não permitido.") -> InputError:
    return InputError(_OUTSIDE, message)


def _too_long_in_units(name: str) -> bool:
    """Mais de 255 bytes UTF-8 ou 255 unidades UTF-16, na forma dada e na NFD (macOS)."""
    return any(
        len(form.encode("utf-8")) > _MAX_COMPONENT_UNITS
        or len(form.encode("utf-16-le")) // 2 > _MAX_COMPONENT_UNITS
        for form in (name, unicodedata.normalize("NFD", name))
    )


def _name_rules_violated(name: str, suffix: str | None) -> bool:
    return bool(
        not name
        or len(name) > MAX_NAME_LENGTH
        or _too_long_in_units(name)
        or name in (".", "..")
        or ".." in name
        or _FORBIDDEN_CHARS.search(name)
        or name != name.strip()
        or name.endswith(".")
        or name.split(".", 1)[0].rstrip(" ").upper() in _RESERVED
        or (suffix is not None and not name.endswith(suffix))
        or (suffix is not None and name == suffix)
    )


def _has_control_or_format_char(name: str) -> bool:
    """``Cc``, ``Cf``, ``Cs``, ``Co``, ``Cn`` (qualquer ``C*``) e os separadores ``Zl``/``Zp``."""
    return any(
        (category := unicodedata.category(char)).startswith("C") or category in ("Zl", "Zp")
        for char in name
    )


def _has_ignorable_or_lookalike_char(name: str) -> bool:
    """``Default_Ignorable_Code_Point`` (tabela explícita) e barras falsas."""
    return any(
        char in _LOOKALIKE_SLASHES
        or any(first <= ord(char) <= last for first, last in _DEFAULT_IGNORABLE)
        for char in name
    )


def _has_width_form_char(name: str) -> bool:
    """Bloco "Halfwidth and Fullwidth Forms" (U+FF00–U+FFEF), U+3000 e U+3002."""
    return any("\uff00" <= char <= "\uffef" or char in ("\u3000", "\u3002") for char in name)


def check_name(name: str, suffix: str | None = None) -> None:
    """Recusa tudo que não seja um nome simples de arquivo (``suffix``, se dado, é obrigatório).

    Também recusa caracteres ``Default_Ignorable_Code_Point``, barras falsas (U+2215, U+2044,
    U+29F8, U+29F9, U+FE68) e nomes acima de 255 bytes UTF-8/unidades UTF-16 (também em NFD),
    além de caracteres de controle/formato/uso privado/não atribuídos e as formas de
    largura total/meia largura (U+FF00–U+FFEF) mais U+3000 e U+3002, que falsificam espaço,
    ponto e separadores. Acento em NFD, ``º``/``ª``, ligaduras e sobrescritos são aceitos
    (inofensivos: a forma NFKC deles passa nas regras). O nome nunca é normalizado nem
    renomeado: as regras valem sobre o nome como veio e sobre a sua forma NFKC (defesa em
    profundidade).
    """
    nfkc = unicodedata.normalize("NFKC", name)
    if (
        _name_rules_violated(name, suffix)
        or _has_control_or_format_char(name)
        or _has_width_form_char(name)
        or _has_ignorable_or_lookalike_char(name)
        or _name_rules_violated(nfkc, suffix)
    ):
        raise _outside("Nome de arquivo do vault inválido.")


def is_link(info: os.stat_result) -> bool:
    """Link simbólico ou ponto de reanálise (junção) do Windows."""
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def caminho_real(caminho: Path) -> Path:
    """``resolve(strict=True)``, que também funciona na pasta que o iOS empresta ao aplicativo.

    O sistema deixa ler o que está dentro da pasta escolhida, mas pode negar o ``lstat`` das que
    ficam acima dela, de que o ``resolve`` precisa. Aí quem responde é o próprio sistema, pelo
    arquivo aberto (``F_GETPATH``), já sem nenhum link no caminho.
    """
    try:
        return caminho.resolve(strict=True)
    except PermissionError:
        if sys.platform == "win32" or sys.platform == "linux":  # o mypy lê esta forma
            raise
        import fcntl

        fd = os.open(caminho, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            bruto = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))
        finally:
            os.close(fd)
        return Path(os.fsdecode(bruto.split(b"\0", 1)[0]))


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
        self._sweep_orphans()

    def _sweep_orphans(self) -> None:
        """Remove temporários órfãos do publicador com mais de 1 h; o resto nunca é tocado."""
        base = self.root / ROOT_FOLDER
        folders = [self.root / INDEX_FOLDER, self.root / INDEX_FOLDER / "backup"]
        folders += [base / folder for folder in FOLDERS]
        for nested in ("anexos", "documentos", "notas"):  # subpastas de primeiro nível
            with suppress(OSError):
                folders += [
                    Path(entry.path)
                    for entry in os.scandir(base / nested)
                    if entry.is_dir(follow_symlinks=False)
                ]
        limit = time.time() - ORPHAN_AGE_SECONDS
        for folder in folders:
            with suppress(OSError), os.scandir(folder) as entries:
                for entry in entries:
                    with suppress(OSError):
                        if (
                            _ORPHAN.fullmatch(entry.name)
                            and entry.is_file(follow_symlinks=False)
                            and entry.stat(follow_symlinks=False).st_mtime < limit
                        ):
                            os.unlink(entry.path)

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
        if not caminho_real(current).is_relative_to(caminho_real(self.root)):
            raise _outside()
        return current

    def _file(
        self, folder: str, name: str, suffix: str | None, subfolder: str | None = None
    ) -> Path:
        if folder not in FOLDERS:
            raise _outside("Pasta desconhecida do vault.")
        if subfolder is not None and folder != DOCUMENTS_FOLDER:
            raise _outside("Só os documentos são organizados em subpastas.")
        check_name(name, suffix)
        extra = () if subfolder is None else (subfolder,)
        path = self.directory(ROOT_FOLDER, folder, *extra) / name
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            return path
        if is_link(info):
            raise _outside()
        if stat.S_ISDIR(info.st_mode):
            raise _outside("Já existe uma pasta com o nome da nota.")
        return path

    def note_path(self, folder: str, name: str, subfolder: str | None = None) -> Path:
        """``prometeu/<folder>/[<subfolder>/]<name>``; subpasta só em ``documentos`` (J6)."""
        return self._file(folder, name, ".md", subfolder)

    def find_document(self, name: str) -> str | None:
        """Onde a nota ``name`` já está: ``""`` em ``documentos/``, o nome da subpasta em
        ``documentos/<assunto>/``, ``None`` se não existe. Link e junção são ignorados; com o
        mesmo nome em duas subpastas, vale a primeira em ordem alfabética (determinístico)."""
        check_name(name, ".md")
        base = self.directory(ROOT_FOLDER, DOCUMENTS_FOLDER)
        try:
            if stat.S_ISREG(os.lstat(base / name).st_mode):
                return ""
        except OSError:
            pass
        try:
            with os.scandir(base) as entries:
                subfolders = sorted(
                    e.name
                    for e in entries
                    if e.is_dir(follow_symlinks=False) and not e.is_symlink()
                )
        except OSError:
            return None
        for sub in subfolders:
            try:
                check_name(sub)
                info = os.lstat(base / sub)
                if is_link(info):
                    continue
                if stat.S_ISREG(os.lstat(base / sub / name).st_mode):
                    return sub
            except (OSError, InputError):
                continue
        return None

    def attachment_dir(self, stem: str, *, create: bool = False) -> Path:
        """``prometeu/anexos/<stem>/``, em que ``stem`` é o nome da nota sem ``.md``."""
        check_name(stem + ".md", ".md")
        return self.directory(ROOT_FOLDER, "anexos", stem, create=create)

    def entrada_path(self, name: str) -> Path:
        return self._file("_entrada", name, None)
