"""Rotas e verificações da API (``/api/*``).

Nesta etapa (I5): token, ``Host``, ``/api/config`` e ``/api/anexo``. As rotas de leitura do
grafo (I6) e o upload (I7) entram nos próximos gates, sobre estas mesmas verificações.
"""

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

import prometeu
from prometeu.document.ingest import is_safe_attachment_name
from prometeu.vault.layout import ROOT_FOLDER
from prometeu.web.middleware import ErroWeb, verificar_host
from prometeu.web.token import comparar_token

__all__ = [
    "LIMITE_UPLOAD_BYTES",
    "ErroWeb",
    "RespostaApi",
    "config",
    "ler_anexo",
    "verificar_host",
    "verificar_host_estatico",
    "verificar_token",
]

LIMITE_UPLOAD_BYTES = 50 * 1024 * 1024
TAMANHO_MAXIMO_ANEXO = 16 * 1024 * 1024
_TIPOS_DE_IMAGEM = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


@dataclass(frozen=True)
class RespostaApi:
    corpo: bytes
    tipo: str


def verificar_token(recebido: str | None, esperado: str) -> None:
    """Token do cabeçalho ``X-Prometeu-Token`` igual ao da execução; senão 401."""
    if not comparar_token(recebido, esperado):
        raise ErroWeb(401, "WEB_TOKEN_INVALID", "Token de acesso ausente ou inválido.")


def verificar_host_estatico(host: str | None, porta: int) -> None:
    """Estáticos não exigem token, mas o ``Host`` continua conferido."""
    verificar_host(host, porta)


def config(vault: Path, *, watch: bool) -> dict[str, object]:
    """``GET /api/config``: só leitura."""
    return {
        "vault": str(vault),
        "watch": watch,
        "limite_upload_bytes": LIMITE_UPLOAD_BYTES,
        "versao": prometeu.__version__,
    }


def _eh_link(caminho: Path) -> bool:
    junction: Callable[[str], bool] | None = getattr(os.path, "isjunction", None)
    return caminho.is_symlink() or (junction is not None and junction(str(caminho)))


def _invalido() -> ErroWeb:
    return ErroWeb(400, "WEB_REQUEST_INVALID", "Requisição inválida.")


def _nao_encontrado() -> ErroWeb:
    return ErroWeb(404, "WEB_NOT_FOUND", "Recurso não encontrado.")


def ler_anexo(vault: Path, resto: str) -> RespostaApi:
    """``/api/anexo/<doc>/<nome>``: imagem de ``prometeu/anexos/<doc>/``, nunca fora dela.

    ``resto`` é o caminho cru depois de ``/api/anexo/`` (ainda codificado). Documento e nome
    são validados antes de tocar o disco; link simbólico ou junção em qualquer nível é 404.
    """
    partes = resto.split("/")
    if len(partes) != 2:
        raise _invalido()
    doc, nome = (unquote(parte, errors="strict") for parte in partes)
    if (
        len(doc) > 128
        or not is_safe_attachment_name(f"{doc}.png")
        or not is_safe_attachment_name(nome)
    ):
        raise _invalido()
    raiz = vault / ROOT_FOLDER / "anexos"
    pasta = raiz / doc
    arquivo = pasta / nome
    try:
        if any(_eh_link(p) for p in (vault / ROOT_FOLDER, raiz, pasta, arquivo)):
            raise _nao_encontrado()
        contido = arquivo.resolve(strict=True).is_relative_to(raiz.resolve(strict=True))
        if not contido or not arquivo.is_file() or arquivo.stat().st_size > TAMANHO_MAXIMO_ANEXO:
            raise _nao_encontrado()
        dados = arquivo.read_bytes()
    except OSError:
        raise _nao_encontrado() from None
    return RespostaApi(dados, _TIPOS_DE_IMAGEM[arquivo.suffix.lower()])
