"""O Prometeu instalado pela Microsoft Store: o pacote MSIX (medido em ``docs/design/msix.md``).

O caminho do Python tem a versão do pacote e some quando a loja atualiza. Para quem está de fora,
o nome que continua valendo é o do alias que o manifesto declara.
"""

import sys
from pathlib import Path
from typing import Final

__all__ = ["ALIAS", "area_privada", "caminho_do_alias", "familia_do_pacote"]

ALIAS: Final = "prometeu-python.exe"  # apps/windows/msix/AppxManifest.xml


def familia_do_pacote() -> str | None:
    """Nome do pacote sem a versão, ou ``None`` em qualquer outro jeito de instalar.

    O Windows dá à pasta o nome ``<nome>_<versão>_<arquitetura>_<recurso>_<publicador>``, e o
    Python do Prometeu fica em ``python``. O Python da própria loja fica na raiz do pacote dele.
    """
    prefixo = Path(sys.base_prefix)
    partes = prefixo.parent.name.split("_")
    if prefixo.name.lower() != "python" or len(partes) != 5:
        return None
    if not (prefixo.parent / "AppxManifest.xml").is_file():
        return None
    return f"{partes[0]}_{partes[-1]}"


def caminho_do_alias(familia: str, local: Path) -> Path:
    """O alias na pasta deste pacote: outro programa não pode tomar o nome."""
    return local / "Microsoft" / "WindowsApps" / familia / ALIAS


def area_privada(familia: str, local: Path) -> Path:
    """Onde o Windows guarda o que o pacote grava em ``AppData`` e desvia de quem está fora."""
    return local / "Packages" / familia / "LocalCache"
