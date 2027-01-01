"""Rotas de ``/api/acetes``: conectar ao Acetes e transformar as coletas dele em notas.

A escolha de conectar fica em ``.prometeu/acetes.json`` de cada vault. Sem ela, nada procura nem
lê o Acetes. Conectado, a tela pede a lista de coletas e a pessoa escolhe o que receber: um
trabalho por vez, em segundo plano, que pode ser interrompido e retomado (o que já virou nota não
se repete). O conteúdo das coletas não passa por aqui: vai do painel do Acetes direto para as notas.
"""

import json
import os
import re
import secrets
import stat
import threading
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from prometeu.application import acetes
from prometeu.application.acetes_notas import PASTA, Andamento, escrever_notas, nome_do_arquivo
from prometeu.document.contracts import PrometeuError
from prometeu.graph.indexer import indexar_vault
from prometeu.graph.limites import MAX_NOTA_BYTES
from prometeu.vault.escritas import NotasEscritas
from prometeu.vault.layout import INDEX_FOLDER, VaultLayout, is_link
from prometeu.web.middleware import ErroWeb

__all__ = ["ARQUIVO_ESTADO", "PonteAcetes"]

ARQUIVO_ESTADO: Final = "acetes.json"
_MAX_ESTADO_BYTES: Final = 1024 * 1024
_MAX_RECEBIDAS: Final = 500
_ID: Final = re.compile(r"[1-9][0-9]{0,17}")
_NAO_GRAVOU: Final = "O sistema não deixou gravar no vault. Confira o espaço em disco."

Origem = tuple[int | None, str, int]  # (coleta ou None se veio de arquivo, nome, registros)


@dataclass(slots=True)
class _Escolhas:
    conectado: bool = False
    recebidas: dict[str, dict[str, Any]] = field(default_factory=dict)


def _interpretar(corpo: bytes) -> _Escolhas:
    """Escolhas gravadas; qualquer coisa fora do formato vale como desconectado."""
    try:
        dados = json.loads(corpo.decode("utf-8"))
    except (ValueError, RecursionError):
        return _Escolhas()
    if not isinstance(dados, dict) or dados.get("conectado") is not True:
        return _Escolhas()
    brutas = dados.get("recebidas")
    recebidas: dict[str, dict[str, Any]] = {}
    for id_, item in brutas.items() if isinstance(brutas, dict) else ():
        em, registros = (
            (item.get("em"), item.get("registros")) if isinstance(item, dict) else (None, None)
        )
        if _ID.fullmatch(id_) and isinstance(em, str) and type(registros) is int:
            recebidas[id_] = {"em": em[:40], "registros": registros}
    return _Escolhas(True, recebidas)


class PonteAcetes:
    """Conexão de um vault com o Acetes deste computador (um trabalho por vez)."""

    def __init__(self, vault: Path, *, indexar: bool, pasta: Path | None = None) -> None:
        self._vault = vault
        self._layout = VaultLayout(vault)
        self._notas = NotasEscritas(vault, max_bytes=MAX_NOTA_BYTES)
        self._indexar = indexar  # sem quem observe o vault, as notas novas não apareceriam
        self._pasta = pasta
        self._trava = threading.Lock()  # protege o arquivo de escolhas e os campos abaixo
        self._parar = threading.Event()
        self._encerrado = False
        self._thread: threading.Thread | None = None
        self._recebendo: dict[str, Any] | None = None
        self._andamento = Andamento()
        self._ultimo: dict[str, Any] | None = None

    # --- escolhas em disco -----------------------------------------------------------------------

    def _ler(self) -> _Escolhas:
        try:
            caminho = self._layout.directory(INDEX_FOLDER) / ARQUIVO_ESTADO
            info = os.lstat(caminho)
            if is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_ESTADO_BYTES:
                return _Escolhas()
            return _interpretar(caminho.read_bytes())
        except (PrometeuError, OSError):
            return _Escolhas()

    def _gravar(self, escolhas: _Escolhas) -> None:
        recentes = sorted(escolhas.recebidas.items(), key=lambda i: int(i[0]))[-_MAX_RECEBIDAS:]
        corpo = {"conectado": escolhas.conectado, "recebidas": dict(recentes)}
        try:
            pasta = self._layout.directory(INDEX_FOLDER, create=True)
            # O mesmo formato de temporário do publicador: se o processo morrer, a faxina o remove.
            temporario = pasta / f".{ARQUIVO_ESTADO}.{secrets.token_hex(6)}.tmp"
            try:
                with temporario.open("xb") as saida:
                    saida.write(json.dumps(corpo, indent=1).encode("ascii"))
                os.replace(temporario, pasta / ARQUIVO_ESTADO)
            except OSError:
                with suppress(OSError):
                    temporario.unlink()
                raise
        except (PrometeuError, OSError):
            raise ErroWeb(503, "FILESYSTEM_ERROR", _NAO_GRAVOU) from None

    # --- rotas -----------------------------------------------------------------------------------

    def estado(self) -> dict[str, Any]:
        """O que a tela mostra. Só fala com o Acetes se a pessoa conectou e nada está em curso."""
        with self._trava:
            escolhas, recebendo = self._ler(), self._recebendo
            resposta: dict[str, Any] = {
                "conectado": escolhas.conectado,
                "problema": None,
                "versao": None,
                "coletas": [],
                "recebendo": recebendo and {**recebendo, **asdict(self._andamento)},
                "ultimo": self._ultimo,
            }
        if not escolhas.conectado or recebendo is not None:
            return resposta
        try:
            acervo = acetes.ler_acervo(acetes.achar_painel(self._pasta))
        except acetes.AcetesIndisponivel as erro:
            return {**resposta, "problema": str(erro)}
        coletas = [
            {**asdict(coleta), "recebida": escolhas.recebidas.get(str(coleta.id))}
            for coleta in acervo.coletas
        ]
        return {**resposta, "versao": acervo.versao, "coletas": coletas}

    def conectar(self) -> None:
        """Procura o painel aberto e, se ele responde, guarda a escolha neste vault."""
        try:
            acetes.ler_acervo(acetes.achar_painel(self._pasta))
        except acetes.AcetesIndisponivel as erro:
            raise ErroWeb(409, erro.codigo, str(erro)) from None
        with self._trava:
            escolhas = self._ler()
            if not escolhas.conectado:
                self._gravar(_Escolhas(True))

    def desconectar(self) -> None:
        """Esquece a escolha e para o que estiver em curso. As notas criadas ficam."""
        with self._trava:
            self._parar.set()
            self._gravar(_Escolhas())
            self._ultimo = None

    def receber(self, alvo: str) -> None:
        """Começa a transformar em notas uma coleta (``"12"``) ou todas (``"todas"``)."""
        if alvo != "todas" and not _ID.fullmatch(alvo):
            raise ErroWeb(404, "WEB_NOT_FOUND", "Recurso não encontrado.")
        if not self._ler().conectado:
            raise ErroWeb(409, "ACETES_NOT_CONNECTED", "Conecte o Acetes antes de receber.")
        try:
            painel = acetes.achar_painel(self._pasta)
            acervo = acetes.ler_acervo(painel)
        except acetes.AcetesIndisponivel as erro:
            raise ErroWeb(409, erro.codigo, str(erro)) from None
        # Da mais antiga para a mais nova: em registro repetido, vale a primeira vez que apareceu.
        escolhidas: list[Origem] = [
            (coleta.id, coleta.rota, coleta.registros)
            for coleta in reversed(acervo.coletas)
            if alvo == str(coleta.id) or (alvo == "todas" and coleta.registros)
        ]
        if not escolhidas:
            raise ErroWeb(404, "ACETES_ERROR", "O Acetes não mostra mais esta coleta.")

        def linhas(origem: Origem) -> Iterator[bytes]:
            assert origem[0] is not None
            return acetes.linhas_da_coleta(painel, origem[0], parar=self._parar.is_set)

        self._comecar(escolhidas, linhas, acervo.pasta)

    def receber_arquivo(self, nome: str, dados: bytes) -> None:
        """Um ``.jsonl`` baixado do Acetes, para quem o tem em outro computador."""
        if acetes.ler_registro(next(acetes.linhas_do_arquivo(dados), b"")) is None:
            raise ErroWeb(
                415, "WEB_REQUEST_INVALID", "Este arquivo não é um JSON Lines exportado do Acetes."
            )
        origem: Origem = (None, nome_do_arquivo(nome), dados.count(b"\n") or 1)
        self._comecar([origem], lambda _: acetes.linhas_do_arquivo(dados), None)

    def parar(self) -> None:
        """Interrompe o recebimento em curso; o que já virou nota fica."""
        self._parar.set()

    # --- trabalho --------------------------------------------------------------------------------

    def _comecar(
        self,
        origens: list[Origem],
        linhas: Callable[[Origem], Iterator[bytes]],
        acervo: Path | None,
    ) -> None:
        with self._trava:
            if self._encerrado or (self._thread is not None and self._thread.is_alive()):
                raise ErroWeb(429, "WEB_BUSY", "Já há uma coleta sendo recebida; aguarde.")
            self._parar.clear()
            self._ultimo = None
            self._mostrar(origens[0], 1, len(origens))
            self._thread = threading.Thread(
                target=self._trabalhar, args=(origens, linhas, acervo), daemon=True
            )
            self._thread.start()

    def _mostrar(self, origem: Origem, vez: int, vezes: int) -> None:
        id_, nome, total = origem
        self._andamento = Andamento()
        self._recebendo = {"id": id_, "nome": nome, "total": total, "vez": vez, "vezes": vezes}

    def _trabalhar(
        self,
        origens: list[Origem],
        linhas: Callable[[Origem], Iterator[bytes]],
        acervo: Path | None,
    ) -> None:
        feitos: list[Andamento] = []
        motivo: str | None = None
        for vez, origem in enumerate(origens, start=1):
            with self._trava:
                self._mostrar(origem, vez, len(origens))
                andamento = self._andamento
            feitos.append(andamento)
            try:
                escrever_notas(
                    linhas(origem),
                    origem[1],
                    self._notas,
                    andamento,
                    acervo=acervo,
                    parar=self._parar.is_set,
                )
                if andamento.terminou and origem[0] is not None:
                    self._anotar(origem[0], andamento.lidos)
            except acetes.AcetesIndisponivel as erro:
                motivo = str(erro)
            except (OSError, ErroWeb):
                motivo = _NAO_GRAVOU
            except Exception:  # noqa: BLE001  (mensagem fixa, sem texto da exceção)
                motivo = "Falha inesperada ao criar as notas."
            if motivo is not None or not andamento.terminou:
                break
        self._concluir(origens, feitos, motivo)

    def _concluir(self, origens: list[Origem], feitos: list[Andamento], motivo: str | None) -> None:
        soma = {
            campo: sum(getattr(a, campo) for a in feitos)
            for campo in ("lidos", "criadas", "existentes", "completadas", "invalidos", "falhas")
        }
        if self._indexar and soma["criadas"] + soma["completadas"] and not self._encerrado:
            with suppress(PrometeuError, OSError):  # índice em uso: a próxima passada as acha
                indexar_vault(self._vault)
        with self._trava:
            inteiro = motivo is None and len(feitos) == len(origens) and feitos[-1].terminou
            self._ultimo = {
                **soma,
                "nome": origens[0][1] if len(origens) == 1 else None,
                "pasta": f"prometeu/notas/{PASTA}",
                "problema": motivo,
                "interrompido": not inteiro and self._parar.is_set(),
                "ha_mais": not inteiro and motivo is None and not self._parar.is_set(),
            }
            self._recebendo = None

    def _anotar(self, coleta: int, registros: int) -> None:
        with self._trava:
            escolhas = self._ler()
            if escolhas.conectado:  # desconectou no meio: nada a lembrar
                agora = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                escolhas.recebidas[str(coleta)] = {"em": agora, "registros": registros}
                self._gravar(escolhas)

    def encerrar(self) -> None:
        """Fim do servidor: para o recebimento, sem esperar uma resposta lenta do Acetes."""
        self._encerrado = True
        self._parar.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
