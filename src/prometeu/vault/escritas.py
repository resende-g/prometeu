"""Notas que a pessoa escreve dentro do Prometeu: ``prometeu/notas/[<pasta>/...]<título>.md``.

Regras de disco, sem saber o que a nota contém:

* só ``prometeu/notas/`` é tocada, com as mesmas regras de nome, link e junção do resto do vault;
* nota nova nunca cai em cima de outra: nome repetido ganha um número (``Ideia 2.md``);
* salvar exige a versão (SHA-256) que foi aberta; se o arquivo mudou no disco, nada é gravado sem
  ``forcar``;
* a versão anterior é copiada para ``.prometeu/backup/`` antes da primeira gravação sobre um texto
  que não saiu deste processo (feito em outro programa ou em outra sessão);
* a troca é atômica: temporário ao lado, ``fsync`` e ``os.replace``.
"""

import hashlib
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from prometeu.document.contracts import InputError, PrometeuError, VaultConflictError
from prometeu.vault.layout import ROOT_FOLDER, VaultLayout, check_name, is_link
from prometeu.vault.publish import (
    _link_failure,
    _Pinned,
    _pinned,
    _replace_with_retry,
    _save_backup,
)

__all__ = [
    "MAX_NIVEIS",
    "NOTES_FOLDER",
    "NotaEmDisco",
    "NotasEscritas",
    "NotaSalva",
    "ler_entrada",
    "nome_da_nota",
    "partes_da_pasta",
]

NOTES_FOLDER: Final = "notas"
MAX_NIVEIS: Final = 4
_MAX_PASTAS: Final = 500
_MAX_TITULO: Final = 120
_MAX_REPETIDOS: Final = 200
_PREFIXO: Final = f"{ROOT_FOLDER}/{NOTES_FOLDER}/"
# O que o Windows não aceita em nome de arquivo e o que quebraria o alvo de um link ([[a|b#c^d]]).
_TROCAR: Final = re.compile(r"[\x00-\x1f\x7f/\\:*?\"<>|#^\[\]]+")
_CONFLITO: Final = "NOTE_CHANGED"
_SUMIU: Final = "NOTE_UNAVAILABLE"


@dataclass(frozen=True, slots=True)
class NotaEmDisco:
    caminho: str
    dados: bytes
    versao: str


@dataclass(frozen=True, slots=True)
class NotaSalva:
    caminho: str
    versao: str
    copia: str | None = None


def _versao(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def nome_da_nota(titulo: str) -> str:
    """Nome do arquivo (sem ``.md``) para o título: o que não cabe num nome vira espaço."""
    limpo = "".join(
        c
        if not unicodedata.category(c).startswith("C") and unicodedata.category(c)[0] != "Z"
        else " "
        for c in unicodedata.normalize("NFC", titulo)
    )
    nome = " ".join(_TROCAR.sub(" ", limpo).split()).replace("..", ".")
    nome = nome[:_MAX_TITULO].strip(" .") or "Sem título"
    try:
        check_name(nome + ".md", ".md")
    except InputError:
        nome = f"Nota {nome}"  # nome reservado do Windows (CON, NUL...)
        check_name(nome + ".md", ".md")
    return nome


def partes_da_pasta(pasta: str) -> tuple[str, ...]:
    """``"Direito/Consumidor"`` → partes conferidas; ``""`` é a própria ``prometeu/notas/``."""
    partes = tuple(unicodedata.normalize("NFC", p) for p in pasta.split("/")) if pasta else ()
    if len(partes) > MAX_NIVEIS:
        raise InputError("VAULT_PATH_OUTSIDE", f"Use no máximo {MAX_NIVEIS} níveis de pasta.")
    for parte in partes:
        check_name(parte)
        if parte.startswith("."):
            raise InputError("VAULT_PATH_OUTSIDE", "O nome da pasta não pode começar com ponto.")
    return partes


def _separar(caminho: str) -> tuple[tuple[str, ...], str]:
    if not caminho.startswith(_PREFIXO):
        raise InputError(
            "VAULT_PATH_OUTSIDE", "Só as notas escritas no Prometeu são editadas aqui."
        )
    *pastas, nome = caminho[len(_PREFIXO) :].split("/")
    check_name(nome, ".md")
    if "" in pastas:  # "notas//x.md" seria um segundo nome para "notas/x.md"
        raise InputError("VAULT_PATH_OUTSIDE", "Caminho de nota inválido.")
    return partes_da_pasta("/".join(pastas)), nome


def _sumiu() -> InputError:
    return InputError(_SUMIU, "O arquivo desta nota mudou de lugar ou foi apagado.")


def _tem_a_versao(pasta: _Pinned, nome: str, versao: str) -> bool:
    try:
        return pasta.digest(nome) == versao
    except (PrometeuError, OSError):  # link, pasta ou arquivo preso: não é a mesma nota
        return False


def _juntar(partes: tuple[str, ...], nome: str) -> str:
    return _PREFIXO + "/".join((*partes, nome))


def ler_entrada(vault: Path, nome: str, *, max_bytes: int) -> bytes:
    """Bytes de ``prometeu/_entrada/<nome>``: arquivo comum, sem seguir link nem junção."""
    check_name(nome)
    with _pinned(VaultLayout(vault), ROOT_FOLDER, "_entrada") as pasta:
        dados = pasta.read(nome, max_bytes)
    if dados is None:
        raise InputError("INPUT_NOT_FOUND", "O arquivo saiu da pasta de entrada.")
    return dados


class NotasEscritas:
    """Lê e grava em ``prometeu/notas/``. Uma instância por servidor; quem chama serializa."""

    def __init__(self, vault: Path, *, max_bytes: int) -> None:
        self._layout = VaultLayout(vault)
        self._max_bytes = max_bytes
        self._minhas: dict[str, str] = {}  # caminho -> versão que este processo gravou por último

    def pastas(self) -> list[str]:
        """Pastas de ``prometeu/notas/`` (``"a"``, ``"a/b"``), sem ocultas nem links."""
        raiz = self._layout.directory(ROOT_FOLDER, NOTES_FOLDER)
        achadas: list[str] = []
        pilha: list[tuple[str, ...]] = [()]
        while pilha and len(achadas) < _MAX_PASTAS:
            partes = pilha.pop()
            try:
                with os.scandir(raiz.joinpath(*partes)) as entradas:
                    nomes = [
                        e.name
                        for e in entradas
                        if not e.name.startswith(".")
                        and stat.S_ISDIR((info := e.stat(follow_symlinks=False)).st_mode)
                        and not is_link(info)
                    ]
            except OSError:
                continue
            for nome in nomes:
                filhas = (*partes, nome)
                try:
                    partes_da_pasta("/".join(filhas))
                except InputError:
                    continue
                achadas.append("/".join(filhas))
                if len(filhas) < MAX_NIVEIS:
                    pilha.append(filhas)
        return sorted(achadas, key=str.casefold)

    def caminhos(self, limite: int = 5000) -> list[str]:
        """Caminho de cada nota de ``prometeu/notas/`` (até ``limite``)."""
        raiz = self._layout.directory(ROOT_FOLDER, NOTES_FOLDER)
        saida: list[str] = []
        for pasta in ("", *self.pastas()):
            partes = partes_da_pasta(pasta)
            try:
                nomes = sorted(os.listdir(raiz.joinpath(*partes)))
            except OSError:
                continue
            for nome in nomes:
                if nome.endswith(".md") and not nome.startswith("."):
                    saida.append(_juntar(partes, nome))
                    if len(saida) >= limite:
                        return saida
        return saida

    def ler(self, caminho: str) -> NotaEmDisco:
        partes, nome = self._onde(caminho)
        with _pinned(self._layout, ROOT_FOLDER, NOTES_FOLDER, *partes) as pasta:
            dados = pasta.read(nome, self._max_bytes)
        if dados is None:
            raise _sumiu()
        return NotaEmDisco(caminho, dados, _versao(dados))

    def criar(
        self, pasta: str, titulo: str, dados: bytes, *, reaproveitar: bool = False
    ) -> NotaSalva:
        """Nota nova; com ``reaproveitar``, a que já tem este nome e este conteúdo é devolvida."""
        partes = partes_da_pasta(pasta)
        igual = _versao(dados) if reaproveitar else None
        with _pinned(self._layout, ROOT_FOLDER, NOTES_FOLDER, *partes, create=True) as destino:
            temporario = destino.write_temporary("nota", dados)
            try:
                nome = self._ligar_livre(destino, temporario, destino, nome_da_nota(titulo), igual)
            finally:
                destino.discard(temporario)
            destino.sync()
        return self._gravada(_juntar(partes, nome), dados)

    def salvar(
        self,
        caminho: str,
        versao: str,
        dados: bytes,
        *,
        pasta: str,
        titulo: str,
        forcar: bool = False,
    ) -> NotaSalva:
        """Grava por cima da versão aberta e, se o título ou a pasta mudou, move o arquivo."""
        partes, nome = self._onde(caminho)
        novas = partes_da_pasta(pasta)
        copia: Path | None = None
        with _pinned(self._layout, ROOT_FOLDER, NOTES_FOLDER, *partes) as origem:
            achado = origem.read_with_mode(nome, self._max_bytes)
            if achado is None:
                raise _sumiu()
            atual = _versao(achado[0])
            if atual != versao and not forcar:
                raise VaultConflictError(_CONFLITO, "A nota foi alterada em outro programa.")
            if achado[0] != dados:
                if self._minhas.get(caminho) != atual:
                    copia = _save_backup(self._layout, nome, achado[0])
                temporario = origem.write_temporary(nome, dados, achado[1])
                try:
                    if not _replace_with_retry(
                        origem, temporario, nome, lambda: origem.digest(nome) == atual
                    ):
                        raise VaultConflictError(
                            _CONFLITO, "A nota foi alterada em outro programa."
                        )
                finally:
                    origem.discard(temporario)
                origem.sync()
            base = nome[:-3] if titulo == nome[:-3] else nome_da_nota(titulo)
            if (novas, f"{base}.md") != (partes, nome):
                nome = self._mover(origem, partes, nome, novas, base)
        self._minhas.pop(caminho, None)
        salva = self._gravada(_juntar(novas, nome), dados)
        return NotaSalva(salva.caminho, salva.versao, None if copia is None else copia.as_posix())

    def _onde(self, caminho: str) -> tuple[tuple[str, ...], str]:
        """Pasta e nome conferidos; pasta que não existe mais vale como nota apagada."""
        partes, nome = _separar(caminho)
        if not os.path.lexists(self._layout.directory(ROOT_FOLDER, NOTES_FOLDER, *partes)):
            raise _sumiu()
        return partes, nome

    def _gravada(self, caminho: str, dados: bytes) -> NotaSalva:
        versao = _versao(dados)
        self._minhas[caminho] = versao
        return NotaSalva(caminho, versao)

    def _mover(
        self,
        origem: _Pinned,
        partes: tuple[str, ...],
        nome: str,
        novas: tuple[str, ...],
        base: str,
    ) -> str:
        novo = f"{base}.md"
        if partes == novas and nome.casefold() == novo.casefold():
            atual, outro = origem.lstat(nome), origem.lstat(novo)
            if outro is None or (atual is not None and os.path.samestat(atual, outro)):
                origem.replace(nome, novo)  # só mudou maiúscula: no Windows é o mesmo arquivo
                return novo
        with _pinned(self._layout, ROOT_FOLDER, NOTES_FOLDER, *novas, create=True) as destino:
            novo = self._ligar_livre(origem, nome, destino, base)
            try:
                origem.unlink(nome)
            except PermissionError as erro:  # aberta em outro programa: fica onde estava
                destino.discard(novo)
                raise VaultConflictError(
                    "VAULT_NOTE_LOCKED",
                    "A nota está aberta em outro programa; feche-a e tente de novo.",
                ) from erro
            destino.sync()
        origem.sync()
        return novo

    @staticmethod
    def _ligar_livre(
        origem: _Pinned, fonte: str, destino: _Pinned, base: str, igual: str | None = None
    ) -> str:
        """Liga ``fonte`` ao primeiro nome livre; ``os.link`` falha se o nome já existe.

        Com ``igual``, para antes, na nota que já tem essa versão.
        """
        for numero in range(1, _MAX_REPETIDOS):
            nome = f"{base}.md" if numero == 1 else f"{base} {numero}.md"
            try:
                origem.link(fonte, nome, into=destino)
            except FileExistsError:
                if igual is not None and _tem_a_versao(destino, nome, igual):
                    return nome
                continue
            except OSError as erro:
                raise _link_failure(erro) from erro
            return nome
        raise VaultConflictError(_CONFLITO, "Há notas demais com este nome; escolha outro.")
