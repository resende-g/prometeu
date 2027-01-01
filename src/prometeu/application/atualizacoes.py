"""Procurar atualizações (gate J, J10): consulta à internet só num clique.

O núcleo continua sem rede: nada aqui roda sozinho. O botão "Procurar atualizações" das
Configurações chama ``POST /api/atualizacoes``, que faz **uma** requisição HTTPS para a API
pública do GitHub (``api.github.com``) e lê as versões publicadas do Prometeu. Não vai nenhum
dado do vault, do computador ou do usuário: só o pedido da lista de versões, com um
``User-Agent`` genérico. Resposta com teto de bytes e prazo curto. A outra ida à internet é baixar
a versão nova, também só no clique (``atualizar.py``).
"""

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

import prometeu

__all__ = [
    "REPOSITORIO",
    "SOMAS",
    "URL_VERSOES",
    "AtualizacaoIndisponivel",
    "Resultado",
    "nome_do_deb",
    "nome_do_instalador",
    "procurar",
]

REPOSITORIO: Final = "resende-g/prometeu"
URL_VERSOES: Final = f"https://api.github.com/repos/{REPOSITORIO}/releases?per_page=20"
PAGINA_VERSOES: Final = f"https://github.com/{REPOSITORIO}/releases"
SOMAS: Final = "SHA256SUMS.txt"
_PRAZO_S: Final = 8.0
_MAX_BYTES: Final = 1024 * 1024
_VERSAO: Final = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")

Buscar = Callable[[str], bytes]


class AtualizacaoIndisponivel(Exception):
    """Não foi possível consultar; a mensagem diz por quê, sem detalhe técnico do usuário."""


@dataclass(frozen=True, slots=True)
class Resultado:
    atual: str
    ultima: str | None
    ha_nova: bool
    url: str
    publicada_em: str | None
    instalador: bool = False
    """A release traz o instalador do Windows e o SHA-256 dele."""
    deb: bool = False
    """A release traz o pacote do Linux e o SHA-256 dele."""


def nome_do_instalador(versao: str) -> str:
    return f"Prometeu-Setup-{versao}.exe"


def nome_do_deb(versao: str) -> str:
    """O mesmo nome que ``apps/linux/montar.sh`` dá ao pacote."""
    return f"prometeu_{versao}_amd64.deb"


def _numeros(texto: str) -> tuple[int, int, int] | None:
    achado = _VERSAO.fullmatch(texto.strip())
    return None if achado is None else (int(achado[1]), int(achado[2]), int(achado[3]))


def _buscar_padrao(url: str) -> bytes:
    pedido = urllib.request.Request(  # noqa: S310  (URL fixa, HTTPS)
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Prometeu"},
    )
    with urllib.request.urlopen(pedido, timeout=_PRAZO_S) as resposta:  # noqa: S310
        dados: bytes = resposta.read(_MAX_BYTES + 1)
    if len(dados) > _MAX_BYTES:
        raise AtualizacaoIndisponivel("A resposta do GitHub veio grande demais.")
    return dados


def procurar(*, atual: str = prometeu.__version__, buscar: Buscar = _buscar_padrao) -> Resultado:
    """A versão estável mais nova publicada no GitHub, comparada com a instalada."""
    try:
        lista: Any = json.loads(buscar(URL_VERSOES))
    except AtualizacaoIndisponivel:
        raise
    except (urllib.error.URLError, TimeoutError, OSError):
        raise AtualizacaoIndisponivel(
            "Não foi possível falar com o GitHub. Confira a conexão com a internet."
        ) from None
    except ValueError:
        raise AtualizacaoIndisponivel("O GitHub respondeu num formato inesperado.") from None
    if not isinstance(lista, list):
        raise AtualizacaoIndisponivel("O GitHub respondeu num formato inesperado.")
    estaveis = []
    for item in lista:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name")
        numeros = _numeros(tag) if isinstance(tag, str) else None
        if numeros is not None:
            estaveis.append((numeros, item))
    meu = _numeros(atual)
    if not estaveis:
        return Resultado(atual, None, False, PAGINA_VERSOES, None)
    numeros, item = max(estaveis, key=lambda par: par[0])
    ultima = ".".join(map(str, numeros))
    anexos = item.get("assets")
    nomes = {
        a.get("name")
        for a in (anexos if isinstance(anexos, list) else [])
        if isinstance(a, dict) and a.get("state", "uploaded") == "uploaded"
    }
    url = item.get("html_url")
    publicada = item.get("published_at")
    return Resultado(
        atual=atual,
        ultima=ultima,
        ha_nova=meu is not None and numeros > meu,
        url=url
        if isinstance(url, str) and url.startswith("https://github.com/")
        else PAGINA_VERSOES,
        publicada_em=publicada if isinstance(publicada, str) else None,
        instalador={nome_do_instalador(ultima), SOMAS} <= nomes,
        deb={nome_do_deb(ultima), SOMAS} <= nomes,
    )
