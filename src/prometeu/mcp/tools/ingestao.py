"""Ferramenta ``ingerir`` (gate H, H7): um nome simples em ``_entrada/``, via ``IngestPipeline``.

Só é registrada com ``--permitir-ingestao``. O nome nunca é um caminho: barras, ``..``,
caracteres de controle e tudo que ``check_name`` recusa viram ``MCP_INGEST_NAME_INVALID``.
"""

from pathlib import Path
from typing import Any, Protocol

from prometeu.application.ingest import IngestPipeline
from prometeu.document.contracts import InputError, PrometeuError
from prometeu.document.ingest import IngestRequest, IngestResult, IngestStatus
from prometeu.vault.layout import VaultLayout, check_name

__all__ = ["ingerir_arquivo", "validar_nome_ingestao"]

_NOME_INVALIDO = "MCP_INGEST_NAME_INVALID"


class _Pipeline(Protocol):
    def run(self, request: IngestRequest) -> IngestResult: ...


def _recusar(mensagem: str) -> InputError:
    return InputError(_NOME_INVALIDO, mensagem)


def validar_nome_ingestao(nome: str) -> None:
    """Recusa com ``MCP_INGEST_NAME_INVALID`` tudo que não seja um nome simples de arquivo."""
    if not nome or nome in {".", ".."} or any(c in nome for c in "/\\\x00") or ".." in nome:
        raise _recusar("Informe só o nome de um arquivo de _entrada/, sem pastas nem '..'.")
    try:
        check_name(nome)
    except PrometeuError:
        raise _recusar("Nome de arquivo inválido para _entrada/.") from None


def _caminho_em_entrada(nome: str, vault: Path) -> Path:
    validar_nome_ingestao(nome)
    try:
        caminho = VaultLayout(vault).entrada_path(nome)
        existe = caminho.is_file()
    except PrometeuError:
        raise _recusar("Nome de arquivo inválido para _entrada/.") from None
    except OSError:
        raise _recusar("Arquivo não encontrado em _entrada/.") from None
    if not existe:
        raise _recusar("Arquivo não encontrado em _entrada/.")
    return caminho


def ingerir_arquivo(nome: str, vault: Path, *, pipeline: _Pipeline | None = None) -> dict[str, Any]:
    """Ingere ``_entrada/<nome>`` com o ``IngestPipeline`` do gate F e resume o resultado."""
    caminho = _caminho_em_entrada(nome, vault)
    resultado = (pipeline if pipeline is not None else IngestPipeline()).run(
        IngestRequest((caminho,), vault)
    )
    desfecho = resultado.files[0]
    return {
        "nome": desfecho.name,
        "status": desfecho.status.value,
        "nota": None if desfecho.note is None else desfecho.note.as_posix(),
        "codigo": desfecho.code if desfecho.status is IngestStatus.FAILED else None,
    }
