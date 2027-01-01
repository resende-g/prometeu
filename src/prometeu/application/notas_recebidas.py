"""Arquivo Markdown que chega pronto, pelo envio ou pela pasta de entrada, vira nota.

Não há o que converter: os bytes vão como vieram para ``prometeu/notas/<nome>.md``, com as regras
de disco de ``vault/escritas``. Aqui só se confere que é texto em UTF-8 e que cabe no limite de
uma nota. Receber de novo o mesmo arquivo devolve a nota que já existe; conteúdo diferente com o
mesmo nome ganha um número. Nota existente nunca é reescrita.
"""

from pathlib import Path
from typing import Final

from prometeu.document.contracts import InputError
from prometeu.graph.limites import MAX_NOTA_BYTES
from prometeu.vault.escritas import NotasEscritas, ler_entrada

__all__ = ["e_markdown", "receber_da_entrada", "receber_markdown"]

_EXTENSOES: Final = (".md", ".markdown")


def _titulo(nome: str) -> str | None:
    """O nome sem a extensão de Markdown; ``None`` se não é Markdown."""
    for extensao in _EXTENSOES:
        if nome.lower().endswith(extensao) and len(nome) > len(extensao):
            return nome[: -len(extensao)]
    return None


def e_markdown(nome: str) -> bool:
    """Pela extensão: texto puro não tem assinatura nos bytes, como PDF, EPUB e DOCX têm."""
    return _titulo(nome) is not None


def receber_markdown(vault: Path, nome: str, dados: bytes) -> str:
    """Cria a nota (ou acha a que já é igual) e devolve o caminho dela no vault."""
    titulo = _titulo(nome)
    if titulo is None or not _e_texto(dados):
        raise InputError("INPUT_FORMAT_UNKNOWN", "O arquivo Markdown precisa ser texto em UTF-8.")
    if len(dados) > MAX_NOTA_BYTES:
        raise InputError("INPUT_TOO_LARGE", "O arquivo Markdown passa do limite de 4 MiB.")
    notas = NotasEscritas(vault, max_bytes=MAX_NOTA_BYTES)
    return notas.criar("", titulo, dados, reaproveitar=True).caminho


def receber_da_entrada(vault: Path, nome: str) -> str:
    """O mesmo, para ``prometeu/_entrada/<nome>``; o original fica onde está."""
    return receber_markdown(vault, nome, ler_entrada(vault, nome, max_bytes=MAX_NOTA_BYTES))


def _e_texto(dados: bytes) -> bool:
    try:
        return "\x00" not in dados.decode("utf-8")
    except UnicodeDecodeError:
        return False
