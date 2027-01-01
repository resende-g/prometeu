"""Upload ``POST /api/upload`` e estado ``GET /api/ingestoes/<id>`` (I7).

Corpo cru ``application/octet-stream`` (sem multipart). O tamanho e o enquadramento são
decididos só pelos cabeçalhos, antes de ler um byte do corpo; o formato, pelos bytes (``%PDF-``,
ZIP com ``mimetype`` EPUB, ZIP com ``word/document.xml``), nunca pela extensão. O arquivo vai
para ``_entrada/`` e a ingestão roda num processo filho (o prazo do pipeline só existe na
thread principal no POSIX), uma por vez.

Markdown é a exceção: texto puro não tem assinatura, então vale a extensão ``.md`` e o conteúdo
tem de ser UTF-8. Ele não passa por leitor nenhum: vira nota como veio
(``application.notas_recebidas``).
"""

import io
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Callable, Mapping
from pathlib import Path
from types import FrameType
from typing import Any, NoReturn, Protocol
from urllib.parse import unquote

from prometeu.application.notas_recebidas import e_markdown, receber_markdown
from prometeu.application.processo import SEM_JANELA
from prometeu.document.contracts import InputError, PrometeuError
from prometeu.vault.layout import ROOT_FOLDER, VaultLayout, check_name
from prometeu.web.middleware import ErroWeb

__all__ = [
    "LIMITE_UPLOAD_BYTES",
    "IngestaoManager",
    "LeitorEmSubprocesso",
    "LeituraInterrompida",
    "ServicoUpload",
    "detectar_formato_upload",
    "ler_corpo_upload",
    "validar_nome_upload",
    "validar_upload",
]

LIMITE_UPLOAD_BYTES = 50 * 1024 * 1024
PRAZO_INGESTAO_S = 150.0  # 120 s do pipeline + partida do processo filho
_PRAZO_SAIDA_S = 3.0  # para o processo filho encerrar o worker e limpar os temporários
_TIPO_DO_CORPO = "application/octet-stream"
_PEDACO = 64 * 1024
_MAX_ENTRADAS_ZIP = 2000
_MAX_HISTORICO = 64
_MIMETYPE_EPUB = b"application/epub+zip"
_INVALIDO = "WEB_REQUEST_INVALID"
_ASSINATURAS = (b"%PDF-", b"PK\x03\x04")
_RECUSAS_DO_MARKDOWN = {"INPUT_FORMAT_UNKNOWN": 415, "INPUT_TOO_LARGE": 413}

Ingestor = Callable[[Path, str], dict[str, Any]]


class _Fluxo(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...


def validar_upload(*, headers: Mapping[str, str], content_length: int | None) -> None:
    """Decide só pelos cabeçalhos: 415 tipo, 411 sem tamanho, 400 negativo, 413 grande."""
    tipo = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
    if tipo.split(";", 1)[0].strip().lower() != _TIPO_DO_CORPO:
        raise ErroWeb(415, _INVALIDO, "O corpo do upload deve ser application/octet-stream.")
    if content_length is None:
        raise ErroWeb(411, _INVALIDO, "O upload precisa informar o Content-Length.")
    if content_length < 0:
        raise ErroWeb(400, _INVALIDO, "Content-Length inválido.")
    if content_length > LIMITE_UPLOAD_BYTES:
        raise ErroWeb(413, _INVALIDO, "O arquivo passa do limite de 50 MiB.")


def validar_nome_upload(nome: str | None) -> str:
    """Nome simples de arquivo (cabeçalho ``X-Prometeu-Nome``, com %-codificação UTF-8)."""
    if not nome:
        raise InputError(_INVALIDO, "Informe o nome do arquivo em X-Prometeu-Nome.")
    try:
        decodificado = unquote(nome, errors="strict")
        invalido = (
            not decodificado
            or decodificado in {".", ".."}
            or ".." in decodificado
            or any(c in decodificado for c in "/\\\x00")
        )
        if not invalido:
            check_name(decodificado)
    except (PrometeuError, UnicodeDecodeError):
        invalido = True
    if invalido:
        raise InputError(_INVALIDO, "Nome de arquivo inválido.")
    return decodificado


def ler_corpo_upload(
    fluxo: _Fluxo, *, max_bytes: int, timeout: float, esperado: int | None = None
) -> bytes:
    """Lê o corpo com teto real e prazo; passar do teto é 413, do prazo é 408.

    Sem ``esperado`` lê até o fim do fluxo; com ele lê exatamente esse tanto (fim antes disso
    é 400). Nunca lê mais que ``max_bytes`` + um pedaço.
    """
    fim = time.monotonic() + timeout
    dados = bytearray()
    while esperado is None or len(dados) < esperado:
        quanto = _PEDACO if esperado is None else min(_PEDACO, esperado - len(dados))
        pedaco = fluxo.read(quanto)
        if not pedaco:
            break
        dados += pedaco
        if len(dados) > max_bytes:
            raise ErroWeb(413, _INVALIDO, "O arquivo passa do limite de 50 MiB.")
        if time.monotonic() > fim:
            raise ErroWeb(408, _INVALIDO, "O envio demorou além do prazo.")
    if esperado is not None and len(dados) < esperado:
        raise ErroWeb(400, _INVALIDO, "O corpo terminou antes do Content-Length.")
    return bytes(dados)


def detectar_formato_upload(dados: bytes) -> str:
    """``pdf``, ``epub`` ou ``docx`` pelos bytes; qualquer outra coisa é 415."""
    if dados.startswith(b"%PDF-"):
        return "pdf"
    if dados.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(dados)) as arquivo:
                entradas = arquivo.namelist()
                if len(entradas) <= _MAX_ENTRADAS_ZIP:
                    if "mimetype" in entradas:
                        with arquivo.open("mimetype") as marca:
                            if marca.read(len(_MIMETYPE_EPUB) + 1) == _MIMETYPE_EPUB:
                                return "epub"
                    elif "word/document.xml" in entradas:
                        return "docx"
        except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
            pass
    raise ErroWeb(415, _INVALIDO, "Formato não reconhecido; envie PDF, EPUB, DOCX ou Markdown.")


class IngestaoManager:
    """Estado das ingestões; só uma ativa por vez (a seguinte é 429 ``WEB_BUSY``)."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._estados: dict[str, dict[str, Any]] = {}
        self._ativa: str | None = None

    def iniciar(self, nome: str) -> str:
        """Reserva a vaga e devolve o id; o ``nome`` não é guardado (só o estado)."""
        with self._trava:
            if self._ativa is not None:
                raise ErroWeb(429, "WEB_BUSY", "Já há uma ingestão em andamento; aguarde.")
            id_ = secrets.token_hex(8)
            self._ativa = id_
            self._estados[id_] = {"estado": "na_fila"}
            while len(self._estados) > _MAX_HISTORICO:
                self._estados.pop(next(iter(self._estados)))
            return id_

    def processando(self, id_: str) -> None:
        with self._trava:
            if id_ in self._estados:
                self._estados[id_] = {"estado": "processando"}

    def concluir(self, id_: str, *, nota: str | None) -> None:
        self._finalizar(id_, {"estado": "concluida", **({"nota": nota} if nota else {})})

    def falhar(self, id_: str, codigo: str) -> None:
        self._finalizar(id_, {"estado": "falhou", "codigo": codigo})

    def finalizar(self, id_: str) -> None:
        """Libera a vaga (idempotente); um id que nunca andou deixa de existir."""
        with self._trava:
            if self._ativa == id_:
                self._ativa = None
            if self._estados.get(id_) == {"estado": "na_fila"}:
                del self._estados[id_]

    def _finalizar(self, id_: str, estado: dict[str, Any]) -> None:
        with self._trava:
            if id_ in self._estados:
                self._estados[id_] = estado
            if self._ativa == id_:
                self._ativa = None

    def consultar(self, id_: str) -> dict[str, Any]:
        with self._trava:
            estado = self._estados.get(id_)
            if estado is None:
                raise ErroWeb(404, "WEB_NOT_FOUND", "Recurso não encontrado.")
            return dict(estado)


# --- ingestão em processo filho ----------------------------------------------------------------


class LeituraInterrompida(Exception):
    """O servidor parou no meio da leitura: o documento não falhou e pode ser lido de novo."""


class LeitorEmSubprocesso:
    """Roda ``IngestPipeline`` sobre ``_entrada/<nome>`` num processo filho (thread principal).

    ``parar`` encerra a leitura em andamento e recusa as seguintes; quem estava esperando o
    resultado recebe ``LeituraInterrompida``.
    """

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._processo: subprocess.Popen[bytes] | None = None
        self._parado = False

    def __call__(self, vault: Path, nome: str) -> dict[str, Any]:
        try:
            with self._trava:
                if self._parado:
                    raise LeituraInterrompida
                processo = self._processo = subprocess.Popen(  # noqa: S603  (argumentos fixos; sem shell)
                    [sys.executable, "-P", "-m", "prometeu.web.upload", str(vault), nome],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=SEM_JANELA,
                )
        except OSError:
            return {"status": "failed", "codigo": "INGEST_FAILED", "nota": None}
        with processo:
            try:
                saida, _ = processo.communicate(timeout=PRAZO_INGESTAO_S)
            except subprocess.TimeoutExpired:
                return {"status": "failed", "codigo": "TIME_LIMIT", "nota": None}
            finally:
                _encerrar(processo)
                with self._trava:
                    self._processo = None
        try:
            resultado = json.loads(saida.decode("utf-8").strip().splitlines()[-1])
            if isinstance(resultado, dict):
                return resultado  # terminou antes de o pedido de parada chegar
        except (ValueError, IndexError):
            pass
        if self._parado:
            raise LeituraInterrompida
        return {"status": "failed", "codigo": "INGEST_FAILED", "nota": None}

    def parar(self) -> None:
        with self._trava:
            self._parado = True
            processo = self._processo
        if processo is not None:
            _encerrar(processo)


def _encerrar(processo: subprocess.Popen[bytes]) -> None:
    """Pede a saída e, se o processo não obedecer no prazo, mata.

    No POSIX o pedido (``SIGTERM``) vira ``SystemExit`` no filho, e o supervisor dele mata o
    worker ao sair. No Windows o filho termina na hora e o Job Object leva o worker junto.
    """
    if processo.poll() is not None:
        return
    processo.terminate()
    try:
        processo.wait(timeout=_PRAZO_SAIDA_S)
    except subprocess.TimeoutExpired:
        processo.kill()
        processo.wait()


def _ingerir_aqui(vault: Path, nome: str) -> dict[str, Any]:
    from prometeu.application.ingest import IngestPipeline
    from prometeu.document.ingest import IngestRequest, IngestStatus

    caminho = VaultLayout(vault).entrada_path(nome)
    desfecho = IngestPipeline().run(IngestRequest((caminho,), vault)).files[0]
    return {
        "status": desfecho.status.value,
        "codigo": desfecho.code if desfecho.status is IngestStatus.FAILED else None,
        "nota": None if desfecho.note is None else desfecho.note.as_posix(),
    }


def _sair(sinal: int, _quadro: FrameType | None) -> NoReturn:
    raise SystemExit(128 + sinal)


def _principal(argv: list[str]) -> int:
    signal.signal(signal.SIGTERM, _sair)  # sai pelos ``finally``: worker e temporários
    try:
        resultado = _ingerir_aqui(Path(argv[1]), argv[2])
    except PrometeuError as erro:
        resultado = {"status": "failed", "codigo": erro.code, "nota": None}
    except Exception:  # noqa: BLE001  (código fixo, sem texto da exceção)
        resultado = {"status": "failed", "codigo": "INGEST_FAILED", "nota": None}
    sys.stdout.write(json.dumps(resultado) + "\n")
    return 0


# --- serviço usado pelo servidor ---------------------------------------------------------------


class ServicoUpload:
    """Recebe o upload (valida, grava em ``_entrada/``) e dispara a ingestão em segundo plano."""

    def __init__(self, vault: Path, *, ingestor: Ingestor | None = None) -> None:
        self._vault = vault
        self._ingestor: Ingestor = ingestor if ingestor is not None else LeitorEmSubprocesso()
        self._leitura: threading.Thread | None = None
        self.ingestoes = IngestaoManager()
        # Chamados com o nome gravado: antes da ingestão (a entrada automática não o relê) e se
        # o servidor parar no meio dela (a entrada automática volta a poder lê-lo).
        self.ao_depositar: Callable[[str], None] | None = None
        self.ao_interromper: Callable[[str], None] | None = None

    def receber(
        self,
        headers: Mapping[str, str],
        content_length: int | None,
        fluxo: _Fluxo,
        *,
        prazo_s: float,
    ) -> str:
        """Devolve o id da ingestão; levanta ``ErroWeb`` (nada é gravado se falhar)."""
        validar_upload(headers=headers, content_length=content_length)
        try:
            nome = validar_nome_upload(
                next((v for k, v in headers.items() if k.lower() == "x-prometeu-nome"), None)
            )
        except InputError as erro:
            raise ErroWeb(400, erro.code, str(erro)) from None
        assert content_length is not None
        id_ = self.ingestoes.iniciar(nome)
        disparada = False
        try:
            dados = ler_corpo_upload(
                fluxo, max_bytes=LIMITE_UPLOAD_BYTES, timeout=prazo_s, esperado=content_length
            )
            if e_markdown(nome) and not dados.startswith(_ASSINATURAS):
                self.ingestoes.concluir(id_, nota=self._guardar_markdown(nome, dados))
                return id_
            detectar_formato_upload(dados)
            gravado = self._depositar(nome, dados)
            if self.ao_depositar is not None:
                self.ao_depositar(gravado)
            self._leitura = threading.Thread(
                target=self._executar, args=(id_, gravado), daemon=True
            )
            self._leitura.start()
            disparada = True
        finally:
            if not disparada:
                self.ingestoes.finalizar(id_)
        return id_

    def _guardar_markdown(self, nome: str, dados: bytes) -> str:
        try:
            return receber_markdown(self._vault, nome, dados)
        except PrometeuError as erro:
            status = _RECUSAS_DO_MARKDOWN.get(erro.code)
            if status is not None:
                raise ErroWeb(status, _INVALIDO, str(erro)) from None
        except OSError:
            pass
        raise ErroWeb(503, "FILESYSTEM_ERROR", "Não foi possível gravar em prometeu/notas/.")

    def _depositar(self, nome: str, dados: bytes) -> str:
        """Grava em ``_entrada/`` sem sobrescrever: nome repetido ganha um sufixo."""
        raiz, ponto, extensao = nome.rpartition(".")
        base, sufixo = (raiz, ponto + extensao) if ponto else (nome, "")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            layout = VaultLayout(self._vault)
            layout.directory(ROOT_FOLDER, "_entrada", create=True)
            candidato = nome
            for _ in range(8):
                caminho = layout.entrada_path(candidato)
                try:
                    descritor = os.open(caminho, flags, 0o600)
                except FileExistsError:
                    candidato = f"{base}-{secrets.token_hex(4)}{sufixo}"
                    continue
                with os.fdopen(descritor, "wb") as saida:
                    saida.write(dados)
                return candidato
        except (PrometeuError, OSError):
            pass
        raise ErroWeb(503, "FILESYSTEM_ERROR", "Não foi possível gravar em _entrada/.")

    def _executar(self, id_: str, nome: str) -> None:
        self.ingestoes.processando(id_)
        try:
            resultado = self._ingestor(self._vault, nome)
            if resultado.get("status") == "failed":
                self.ingestoes.falhar(id_, str(resultado.get("codigo") or "INGEST_FAILED"))
            else:
                nota = resultado.get("nota")
                self.ingestoes.concluir(id_, nota=str(nota) if nota else None)
        except LeituraInterrompida:
            if self.ao_interromper is not None:
                self.ao_interromper(nome)
            self.ingestoes.falhar(id_, "INGEST_FAILED")
        except Exception:  # noqa: BLE001  (código fixo, sem texto da exceção)
            self.ingestoes.falhar(id_, "INGEST_FAILED")

    def aguardar(self, prazo_s: float) -> None:
        """Espera a thread da leitura anotar o desfecho (depois de o leitor parar)."""
        if self._leitura is not None:
            self._leitura.join(timeout=prazo_s)


if __name__ == "__main__":
    raise SystemExit(_principal(sys.argv))
