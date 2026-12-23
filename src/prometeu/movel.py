"""Motor do aplicativo de celular: indexa a pasta escolhida e serve a interface à tela do app.

O aplicativo do iPhone (``apps/ios``) embute o Python e só chama ``chamar(nome, argumento)``, com
texto JSON na ida e na volta e sem exceção escapando para o Swift. É o mesmo caminho do aplicativo
do Windows (``app.py``): observa o vault, sobe o servidor em ``127.0.0.1`` com token e entrega o
endereço da tela.

Diferenças do celular:

* o índice fica numa pasta do aplicativo, nunca no vault, que pode estar no iCloud Drive;
* índice corrompido é refeito na hora: ele é derivado das notas e não há linha de comando;
* não lê documentos, não configura IAs e não se atualiza (``ServidorWeb(movel=True)``);
* quem mostra o seletor de pastas é o sistema: ``ao_pedir_pasta`` avisa o aplicativo, e o pedido
  da interface espera até ele abrir outra pasta (``abrir``) ou desistir (``cancelar_troca``).
"""

import ctypes
import hashlib
import json
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from prometeu.document.contracts import GraphIndexError, PrometeuError
from prometeu.graph.indexer import guardar_indice_fora
from prometeu.graph.watch import observar
from prometeu.web.middleware import ErroWeb
from prometeu.web.server import ServidorWeb

__all__ = ["Motor", "chamar"]

_FALHA = "MOBILE_FAILED"
# As preferências da tela são guardadas por endereço: com a mesma porta, continuam na próxima vez.
_PORTA_PREFERIDA = 47683


class Motor:
    """Uma pasta aberta por vez. Quem chama (o aplicativo) serializa ``abrir`` e ``parar``."""

    def __init__(self) -> None:
        self._servidor: ServidorWeb | None = None
        self._parar = threading.Event()
        self._observador: threading.Thread | None = None
        self._indice: tuple[Path, Path] | None = None  # vault e a pasta do índice dele
        self._trava = threading.Lock()
        self._troca: threading.Event | None = None
        self._trocou = False

    def abrir(
        self, vault: Path, indices: Path, ao_pedir_pasta: Callable[[], None] | None = None
    ) -> str:
        """Indexa e serve ``vault``; devolve o endereço da tela, com o token no fragmento."""
        self._responder_troca(True)  # antes de parar: o pedido da interface ainda é respondido
        self.parar()
        pasta = indices / hashlib.sha256(str(vault).encode("utf-8", "surrogatepass")).hexdigest()
        _apagar_outros(indices, pasta.name)
        guardar_indice_fora(vault, pasta)
        self._indice = (vault, pasta)
        try:
            self._observar(vault, pasta)
            servidor = ServidorWeb(
                vault=vault,
                porta=_PORTA_PREFERIDA,
                watch=True,
                movel=True,
                trocar_vault=None
                if ao_pedir_pasta is None
                else lambda: self._esperar_pasta(ao_pedir_pasta),
            )
            try:
                servidor.iniciar()
            except OSError:  # ocupada por outro aplicativo
                servidor.porta_pedida = 0
                servidor.iniciar()
        except BaseException:
            self.parar()
            raise
        self._servidor = servidor
        return servidor.url_inicial

    def retomar(self) -> dict[str, Any]:
        """Volta do segundo plano: ``recarregar`` só se o endereço mudou."""
        if self._servidor is None:
            return {"url": None, "recarregar": False}
        recarregar = self._servidor.retomar()
        return {"url": self._servidor.url_inicial, "recarregar": recarregar}

    def cancelar_troca(self) -> None:
        self._responder_troca(False)

    def parar(self) -> None:
        self._parar.set()
        servidor, self._servidor = self._servidor, None
        if servidor is not None:
            servidor.parar()
        if self._observador is not None:
            self._observador.join(timeout=30)
            self._observador = None
        if self._indice is not None:
            guardar_indice_fora(self._indice[0], None)
            self._indice = None

    def _observar(self, vault: Path, pasta: Path) -> None:
        """Espera a primeira passada; as seguintes continuam em segundo plano."""
        try:
            self._primeira_passada(vault)
        except GraphIndexError as erro:
            if erro.code != "INDEX_CORRUPT":
                raise
            shutil.rmtree(pasta, ignore_errors=True)
            self._primeira_passada(vault)

    def _primeira_passada(self, vault: Path) -> None:
        self._parar = parar = threading.Event()
        pronta = threading.Event()
        falha: list[Exception] = []

        def rodar() -> None:
            try:
                observar(
                    vault,
                    parar=parar.is_set,
                    dormir=lambda segundos: _dormir(parar, segundos),
                    ao_passar=lambda _passada: pronta.set(),
                )
            except Exception as erro:  # noqa: BLE001  (sobe para quem abriu, se ainda espera)
                falha.append(erro)
            finally:
                pronta.set()

        self._observador = threading.Thread(target=rodar, daemon=True)
        self._observador.start()
        pronta.wait()
        if falha:
            raise falha[0]

    def _esperar_pasta(self, ao_pedir_pasta: Callable[[], None]) -> bool:
        resposta = threading.Event()
        with self._trava:
            self._troca, self._trocou = resposta, False
        ao_pedir_pasta()
        resposta.wait()
        return self._trocou

    def _responder_troca(self, trocou: bool) -> None:
        with self._trava:
            resposta, self._troca = self._troca, None
            if resposta is not None:
                self._trocou = trocou
                resposta.set()


def _dormir(parar: threading.Event, segundos: float) -> None:
    parar.wait(segundos)


def _apagar_outros(indices: Path, manter: str) -> None:
    """O caminho do vault muda quando o iOS reinstala o app: índices antigos não ficam para trás."""
    if not indices.is_dir():
        return
    for antigo in indices.iterdir():
        if antigo.name != manter and antigo.is_dir() and not antigo.is_symlink():
            shutil.rmtree(antigo, ignore_errors=True)


# --- ponte com o Swift ---------------------------------------------------------------------------

_motor = Motor()


def _abrir(pedido: dict[str, Any]) -> dict[str, Any]:
    endereco = int(pedido.get("ao_pedir_pasta") or 0)
    avisar = ctypes.CFUNCTYPE(None)(endereco) if endereco else None
    url = _motor.abrir(Path(pedido["vault"]), Path(pedido["indices"]), avisar)
    return {"url": url}


def _cancelar(_pedido: dict[str, Any]) -> dict[str, Any]:
    _motor.cancelar_troca()
    return {}


def _parar(_pedido: dict[str, Any]) -> dict[str, Any]:
    _motor.parar()
    return {}


_ACOES: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "abrir": _abrir,
    "retomar": lambda _pedido: _motor.retomar(),
    "cancelar_troca": _cancelar,
    "parar": _parar,
}


def chamar(nome: str, argumento: str = "{}") -> str:
    """Executa ``nome`` e responde ``{"ok": true, ...}`` ou ``{"ok": false, codigo, mensagem}``."""
    try:
        resposta = {"ok": True, **_ACOES[nome](json.loads(argumento))}
    except PrometeuError as erro:
        resposta = {"ok": False, "codigo": erro.code, "mensagem": str(erro)}
    except ErroWeb as erro:
        resposta = {"ok": False, "codigo": erro.codigo, "mensagem": erro.mensagem}
    except Exception as erro:  # noqa: BLE001  (o Swift não tem o que fazer com uma exceção)
        # Só o tipo: a mensagem poderia trazer o caminho ou o texto de uma nota.
        resposta = {
            "ok": False,
            "codigo": _FALHA,
            "mensagem": f"O motor do Prometeu falhou ({type(erro).__name__}).",
        }
    return json.dumps(resposta, ensure_ascii=False)
