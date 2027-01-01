"""Servidor ``http.server`` local: só ``127.0.0.1``, token por execução, sem CORS.

Uma requisição por conexão (``Connection: close``), no máximo ``max_conexoes`` ao mesmo tempo,
prazo para o cabeçalho completo contado desde o aceite e teto de 16 KiB / 100 linhas de
cabeçalho. Estáticos saem de uma tabela fixa (caminho exato → bytes) montada ao iniciar a
partir de ``web/static/``: nenhum arquivo é escolhido pelo caminho da URL.
"""

import json
import select
import socket
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from prometeu.application.atualizar import Atualizador
from prometeu.document.contracts import InputError
from prometeu.graph.limites import PRAZO_CONSULTA_WEB_S, TETO_RESPOSTA_WEB_BYTES
from prometeu.web import integracoes
from prometeu.web.acetes import PonteAcetes
from prometeu.web.api import (
    LIMITE_UPLOAD_BYTES,
    ErroWeb,
    LeituraGrafo,
    RespostaApi,
    ServicoUpload,
    config,
    ler_anexo,
    ler_corpo_upload,
    parametros,
    validar_nome_upload,
    validar_upload,
    verificar_csrf,
    verificar_host,
    verificar_host_estatico,
    verificar_token,
)
from prometeu.web.editor import MAX_CORPO_BYTES, Editor
from prometeu.web.entrada_automatica import INTERVALO_S, EntradaAutomatica
from prometeu.web.middleware import CABECALHOS_DE_SEGURANCA, HOST_LOOPBACK
from prometeu.web.token import gerar_token
from prometeu.web.upload import Ingestor, LeitorEmSubprocesso

__all__ = ["ServidorWeb", "construir_url_inicial", "gerar_token", "servir"]

PRAZO_CABECALHO_S = 10.0
PRAZO_CORPO_S = 30.0
MAX_CONEXOES = 8
MAX_BYTES_CABECALHO = 16 * 1024
_PASTA_ESTATICA = Path(__file__).resolve().parent / "static"
_PREFIXO_API = "/api/"
_PREFIXO_ANEXO = "/api/anexo/"
_PREFIXO_NO = "/api/no/"
_PREFIXO_NOTA = "/api/nota/"
_PREFIXO_INGESTAO = "/api/ingestoes/"
_ROTA_UPLOAD = "/api/upload"
_ROTA_INTEGRACOES = "/api/integracoes"
_ROTA_ATUALIZAR = "/api/atualizacoes/instalar"
_ROTA_ENTRADA = "/api/entrada-automatica"
_ROTA_ACETES = "/api/acetes"
_ROTA_EDITOR = "/api/editor"
_ROTA_TROCAR_VAULT = "/api/vault/trocar"
# Dependem de processo separado, de outro programa no aparelho ou de trocar o próprio aplicativo.
_FORA_DO_CELULAR = (
    _ROTA_UPLOAD,
    _ROTA_INTEGRACOES,
    "/api/atualizacoes",
    _ROTA_ENTRADA + "/",
    _ROTA_ACETES,
)
_ACOES_ENTRADA = {
    _ROTA_ENTRADA + "/ligar": EntradaAutomatica.ligar,
    _ROTA_ENTRADA + "/desligar": EntradaAutomatica.desligar,
    _ROTA_ENTRADA + "/tentar": EntradaAutomatica.tentar_de_novo,
}
_ROTAS_LEITURA = {
    "/api/grafo": "grafo",
    "/api/buscar": "buscar",
    "/api/estatisticas": "estatisticas",
    "/api/mapa": "mapa",
}
_TIPOS = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}
_MENSAGENS_HTTP = {
    400: ("WEB_REQUEST_INVALID", "Requisição inválida."),
    404: ("WEB_NOT_FOUND", "Recurso não encontrado."),
    405: ("WEB_METHOD_NOT_ALLOWED", "Método não permitido."),
    411: ("WEB_REQUEST_INVALID", "Corpo sem Content-Length."),
    414: ("WEB_REQUEST_INVALID", "Endereço longo demais."),
    431: ("WEB_REQUEST_INVALID", "Cabeçalho grande demais."),
}


def construir_url_inicial(host: str, porta: int, token: str) -> str:
    """URL com o token no fragmento: o navegador não o envia ao servidor nem a logs."""
    return f"http://{host}:{porta}/#t={token}"


def _montar_estaticos(pasta: Path) -> dict[str, tuple[bytes, str]]:
    """Tabela fixa ``/caminho`` → (bytes, tipo); ignora links e exige ``index.html``."""
    tabela: dict[str, tuple[bytes, str]] = {}
    if pasta.is_dir() and not pasta.is_symlink():
        for arquivo in sorted(pasta.rglob("*")):
            if arquivo.is_symlink() or not arquivo.is_file():
                continue
            relativo = arquivo.relative_to(pasta).as_posix()
            tipo = _TIPOS.get(arquivo.suffix.lower(), "application/octet-stream")
            tabela["/" + relativo] = (arquivo.read_bytes(), tipo)
    if "/index.html" not in tabela:
        raise InputError(
            "WEB_UNAVAILABLE",
            "A interface web não está empacotada nesta instalação (instalação de desenvolvimento).",
        )
    tabela["/"] = tabela["/index.html"]
    return tabela


class _CabecalhoGrande(Exception):
    """O cabeçalho passou do teto de bytes."""


class _PrazoVencido(Exception):
    """O cliente não entregou o que faltava dentro do prazo."""


class _Leitor:
    """Leitura do socket com prazo absoluto e teto de bytes no cabeçalho.

    Espera com ``select`` em passos curtos, então o prazo vale mesmo com o cliente pingando
    um byte por vez e não depende de acordar um ``recv`` bloqueado de outra thread.
    """

    def __init__(self, sock: socket.socket, prazo_s: float) -> None:
        self._sock = sock
        self._buffer = bytearray()
        self._fim = time.monotonic() + prazo_s
        self._limitar = True
        self._lidos = 0

    def definir_prazo(self, prazo_s: float) -> None:
        self._fim = time.monotonic() + prazo_s

    def liberar_teto(self) -> None:
        self._limitar = False

    def _encher(self) -> bool:
        """Lê mais bytes; ``False`` no fim da conexão. Levanta ``_PrazoVencido`` no prazo."""
        while True:
            falta = self._fim - time.monotonic()
            if falta <= 0:
                raise _PrazoVencido
            pronto, _, _ = select.select([self._sock], [], [], min(0.05, falta))
            if pronto:
                try:
                    dados = self._sock.recv(65536)
                except OSError:
                    return False
                self._buffer += dados
                return bool(dados)

    def readline(self, tamanho: int = -1) -> bytes:
        while True:
            fim_da_linha = self._buffer.find(b"\n") + 1
            if fim_da_linha or (tamanho >= 0 and len(self._buffer) >= tamanho):
                corte = fim_da_linha if fim_da_linha else tamanho
                if 0 <= tamanho < corte:
                    corte = tamanho
                break
            if self._limitar and len(self._buffer) > MAX_BYTES_CABECALHO:
                raise _CabecalhoGrande
            if not self._encher():
                corte = len(self._buffer)
                break
        linha = bytes(self._buffer[:corte])
        del self._buffer[:corte]
        if self._limitar:
            self._lidos += len(linha)
            if self._lidos > MAX_BYTES_CABECALHO:
                raise _CabecalhoGrande
        return linha

    def read(self, tamanho: int = -1) -> bytes:
        while tamanho < 0 or len(self._buffer) < tamanho:
            if not self._encher():
                break
        corte = len(self._buffer) if tamanho < 0 else min(tamanho, len(self._buffer))
        dados = bytes(self._buffer[:corte])
        del self._buffer[:corte]
        return dados

    def drenar(self, limite_s: float = 1.0) -> None:
        """Descarta o que o cliente ainda envia (até EOF ou ``limite_s``)."""
        fim = time.monotonic() + limite_s
        while time.monotonic() < fim:
            pronto, _, _ = select.select([self._sock], [], [], 0.2)
            if not pronto:
                return
            try:
                if not self._sock.recv(65536):
                    return
            except OSError:
                return

    def close(self) -> None:
        """Nada a fechar: o socket é do servidor."""


class _Http(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    # No Windows, reutilizar deixaria outro processo ocupar a porta. No POSIX só dispensa a espera
    # do TIME_WAIT, e é o que deixa ``retomar`` voltar à mesma porta.
    allow_reuse_address = sys.platform != "win32"
    request_queue_size = 32

    def __init__(self, web: "ServidorWeb") -> None:
        self.web = web
        self._vagas = threading.BoundedSemaphore(web.max_conexoes)
        self._parando = threading.Event()
        super().__init__((HOST_LOOPBACK, web.porta_pedida), _Tratador)

    def server_bind(self) -> None:
        exclusivo = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusivo is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusivo, 1)
        super().server_bind()

    def process_request(self, request: Any, client_address: Any) -> None:
        while not self._parando.is_set():
            if self._vagas.acquire(timeout=0.1):
                super().process_request(request, client_address)
                return
        self.shutdown_request(request)

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._vagas.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Sem pilha na saída: ela poderia carregar texto de requisição."""

    def parar(self) -> None:
        self._parando.set()
        self.shutdown()
        self.server_close()


class _Tratador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: _Http

    def setup(self) -> None:
        super().setup()
        self._leitor = _Leitor(self.connection, self.server.web.prazo_cabecalho)
        self.rfile = self._leitor  # type: ignore[assignment]
        self._vencido = False

    def finish(self) -> None:
        super().finish()
        if not self._vencido:
            try:  # deixa o cliente ler a resposta antes de o servidor fechar
                self.connection.shutdown(socket.SHUT_WR)
            except OSError:
                return
            self._leitor.drenar()

    def version_string(self) -> str:
        return "Prometeu"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Sem log de acesso: o caminho da requisição não vai a lugar nenhum."""

    def handle(self) -> None:
        try:
            super().handle()
        except _PrazoVencido:
            self._vencido = True  # conexão lenta ou muda: fecha sem responder
        except _CabecalhoGrande:
            self.request_version = "HTTP/1.1"
            self.command = ""
            self.requestline = ""
            self._erro(ErroWeb(431, *_MENSAGENS_HTTP[431]))

    def parse_request(self) -> bool:
        pronto = super().parse_request()
        self._leitor.liberar_teto()
        self._leitor.definir_prazo(self.server.web.prazo_corpo)
        return pronto

    # --- respostas -------------------------------------------------------------------------

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        padrao = _MENSAGENS_HTTP.get(code, _MENSAGENS_HTTP[400])
        self._erro(ErroWeb(code if code in _MENSAGENS_HTTP else 400, *padrao))

    def _erro(self, erro: ErroWeb) -> None:
        corpo = json.dumps(
            {"codigo": erro.codigo, "mensagem": erro.mensagem}, ensure_ascii=False
        ).encode("utf-8")
        caminho = getattr(self, "path", "").partition("?")[0]
        so_post = (
            caminho in (_ROTA_UPLOAD, _ROTA_TROCAR_VAULT)
            or caminho in _ACOES_ENTRADA
            or caminho.startswith(_ROTA_ACETES + "/")
        )
        permitido = "POST" if so_post else "GET, HEAD"
        if caminho == _ROTA_EDITOR:
            permitido = "GET, HEAD, POST"
        extras = (("Allow", permitido),) if erro.status == 405 else ()
        self._enviar(erro.status, corpo, "application/json", extras)

    def _enviar(
        self,
        status: int,
        corpo: bytes,
        tipo: str,
        extras: tuple[tuple[str, str], ...] = (),
        *,
        estatico: bool = False,
    ) -> None:
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Connection", "close")
        for nome, valor in (*CABECALHOS_DE_SEGURANCA, *extras):
            self.send_header(nome, valor)
        if not (estatico and status == 200):
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    # --- despacho --------------------------------------------------------------------------

    def _despachar(self) -> None:
        try:
            self._rotear()
        except ErroWeb as erro:
            self._erro(erro)
        except Exception:  # noqa: BLE001  (resposta fixa, sem texto da exceção)
            self._erro(ErroWeb(500, "WEB_INTERNAL", "Falha interna."))

    def _rotear(self) -> None:
        web = self.server.web
        verificar_host(self.headers.get("Host"), web.porta)
        self._conferir_enquadramento()
        caminho, _, query = self.path.split("#", 1)[0].partition("?")
        if caminho.startswith(_PREFIXO_API):
            verificar_token(self.headers.get("X-Prometeu-Token"), web.token)
            verificar_csrf(dict(self.headers.items()), self.headers.get("Origin"), web.porta)
            self._rotear_api(caminho, query)
            return
        verificar_host_estatico(self.headers.get("Host"), web.porta)
        entrada = web.estaticos.get(caminho)
        if entrada is None:
            raise ErroWeb(404, *_MENSAGENS_HTTP[404])
        if self.command not in ("GET", "HEAD"):
            raise ErroWeb(405, *_MENSAGENS_HTTP[405])
        self._enviar(200, entrada[0], entrada[1], estatico=True)

    def _conferir_enquadramento(self) -> None:
        """Recusa ``Transfer-Encoding`` e ``Content-Length`` duplicado, torto ou ambíguo."""
        tamanhos = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") is not None:
            status = 400 if tamanhos else 411
            raise ErroWeb(status, *_MENSAGENS_HTTP[status])
        if len(tamanhos) > 1 or any(not t.isascii() or not t.isdigit() for t in tamanhos):
            raise ErroWeb(400, *_MENSAGENS_HTTP[400])

    def _rotear_api(self, caminho: str, query: str) -> None:
        web = self.server.web
        if web.movel and caminho.startswith(_FORA_DO_CELULAR):
            raise ErroWeb(
                409, "MOBILE_NOT_SUPPORTED", "O aplicativo do celular ainda não faz isto."
            )
        if caminho == "/api/config":
            if self.command not in ("GET", "HEAD"):
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            corpo = json.dumps(
                config(
                    web.vault,
                    watch=web.watch,
                    pode_trocar=web.trocar_vault is not None,
                    movel=web.movel,
                ),
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            self._enviar(200, corpo, "application/json")
        elif caminho.startswith(_PREFIXO_ANEXO):
            if self.command not in ("GET", "HEAD"):
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            resposta: RespostaApi = ler_anexo(web.vault, caminho[len(_PREFIXO_ANEXO) :])
            self._enviar(200, resposta.corpo, resposta.tipo)
        elif caminho in _ROTAS_LEITURA or caminho.startswith((_PREFIXO_NO, _PREFIXO_NOTA)):
            if self.command not in ("GET", "HEAD"):
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            rota, resto = _ROTAS_LEITURA.get(caminho, ""), ""
            if not rota:
                _, _, rota, resto = caminho.split("/", 3)
            leitura = web.leitura.responder(rota, resto, query)
            self._enviar(200, leitura.corpo, leitura.tipo)
        elif caminho == _ROTA_UPLOAD:
            if self.command != "POST":
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            self._receber_upload()
        elif caminho == "/api/atualizacoes":
            if self.command != "POST":
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            corpo_json = integracoes.procurar_atualizacoes(web.atualizador)
            self._enviar(
                200,
                json.dumps(corpo_json, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                "application/json",
            )
        elif caminho == _ROTA_ATUALIZAR:
            if self.command not in ("GET", "HEAD", "POST"):
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            andamento = integracoes.atualizar(
                web.atualizador, web.upload.ingestoes, iniciar=self.command == "POST"
            )
            self._enviar(
                200,
                json.dumps(andamento, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                "application/json",
            )
        elif caminho == _ROTA_INTEGRACOES or caminho.startswith(_ROTA_INTEGRACOES + "/"):
            self._integracoes(caminho[len(_ROTA_INTEGRACOES) :].lstrip("/"))
        elif caminho == _ROTA_ENTRADA or caminho in _ACOES_ENTRADA:
            self._entrada_automatica(_ACOES_ENTRADA.get(caminho))
        elif caminho == _ROTA_ACETES or caminho.startswith(_ROTA_ACETES + "/"):
            self._acetes(caminho[len(_ROTA_ACETES) :].lstrip("/"))
        elif caminho == _ROTA_EDITOR or caminho.startswith(_ROTA_EDITOR + "/"):
            self._editor(caminho[len(_ROTA_EDITOR) :].lstrip("/"), query)
        elif caminho == _ROTA_TROCAR_VAULT:
            if self.command != "POST":
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            corpo = json.dumps({"trocou": web.pedir_troca_de_vault()}).encode("utf-8")
            self._enviar(200, corpo, "application/json")
        elif caminho.startswith(_PREFIXO_INGESTAO):
            if self.command not in ("GET", "HEAD"):
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            estado = web.upload.ingestoes.consultar(unquote(caminho[len(_PREFIXO_INGESTAO) :]))
            corpo = json.dumps(estado, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._enviar(200, corpo, "application/json")
        else:
            raise ErroWeb(404, *_MENSAGENS_HTTP[404])

    def _integracoes(self, alvo: str) -> None:
        """``GET`` lista as IAs; ``POST <cliente>`` conecta; ``POST skills`` instala as skills.

        Escrever fora do vault só acontece aqui, por um clique na interface (token e CSRF já
        conferidos), nos arquivos fixos de cada cliente (``application/conectar_ia.py``).
        """
        web = self.server.web
        if not alvo:
            if self.command not in ("GET", "HEAD"):
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            corpo = integracoes.listar(web.vault)
        else:
            if self.command != "POST":
                raise ErroWeb(405, *_MENSAGENS_HTTP[405])
            corpo = integracoes.executar(web.vault, alvo)
        self._enviar(
            200,
            json.dumps(corpo, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            "application/json",
        )

    def _entrada_automatica(self, acao: Callable[[EntradaAutomatica], None] | None) -> None:
        """``GET`` mostra o estado; ``POST ligar``, ``desligar`` e ``tentar`` agem e o devolvem."""
        entrada = self.server.web.entrada
        if self.command not in (("GET", "HEAD") if acao is None else ("POST",)):
            raise ErroWeb(405, *_MENSAGENS_HTTP[405])
        if acao is not None:
            acao(entrada)
        self._enviar(
            200,
            json.dumps(entrada.estado(), ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            "application/json",
        )

    def _acetes(self, acao: str) -> None:
        """``GET`` mostra a conexão e as coletas; os ``POST`` agem e devolvem o estado novo."""
        ponte = self.server.web.acetes
        if self.command not in (("POST",) if acao else ("GET", "HEAD")):
            raise ErroWeb(405, *_MENSAGENS_HTTP[405])
        simples = {
            "": lambda: None,
            "conectar": ponte.conectar,
            "desconectar": ponte.desconectar,
            "parar": ponte.parar,
        }
        if acao in simples:
            simples[acao]()
        elif acao.startswith("receber/"):
            ponte.receber(acao.removeprefix("receber/"))
        elif acao == "arquivo":
            nome, dados = self._ler_arquivo()
            ponte.receber_arquivo(nome, dados)
        else:
            raise ErroWeb(404, *_MENSAGENS_HTTP[404])
        self._enviar(
            200,
            json.dumps(ponte.estado(), ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            "application/json",
        )

    def _ler_arquivo(self) -> tuple[str, bytes]:
        """Nome e conteúdo de um arquivo enviado como no upload, com os mesmos limites."""
        texto = self.headers.get("Content-Length")
        tamanho = None if texto is None else int(texto) if len(texto) <= 18 else 10**18
        cabecalhos = {nome: valor for nome, valor in self.headers.items()}
        validar_upload(headers=cabecalhos, content_length=tamanho)
        try:
            nome = validar_nome_upload(self.headers.get("X-Prometeu-Nome"))
        except InputError as erro:
            raise ErroWeb(400, erro.code, str(erro)) from None
        dados = ler_corpo_upload(
            self._leitor,
            max_bytes=LIMITE_UPLOAD_BYTES,
            timeout=self.server.web.prazo_corpo,
            esperado=tamanho,
        )
        return nome, dados

    def _editor(self, rota: str, query: str) -> None:
        """``GET`` abre (``?caminho=``), lista pastas ou sugere links; ``POST`` salva a nota."""
        editor = self.server.web.editor
        if self.command == "POST" and not rota:
            tipo = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if tipo != "application/json":
                raise ErroWeb(415, "WEB_REQUEST_INVALID", "O corpo deve ser application/json.")
            texto = self.headers.get("Content-Length")
            if texto is None:
                raise ErroWeb(411, *_MENSAGENS_HTTP[411])
            if len(texto) > 9 or int(texto) > MAX_CORPO_BYTES:
                raise ErroWeb(413, "WEB_REQUEST_INVALID", "A nota passa do limite de 4 MiB.")
            corpo = editor.salvar(
                ler_corpo_upload(
                    self._leitor,
                    max_bytes=MAX_CORPO_BYTES,
                    timeout=self.server.web.prazo_corpo,
                    esperado=int(texto),
                )
            )
        elif self.command not in ("GET", "HEAD"):
            raise ErroWeb(405, *_MENSAGENS_HTTP[405])
        else:
            try:
                if rota == "pastas":
                    corpo = editor.pastas()
                elif rota == "ligar":
                    corpo = editor.ligar(parametros(query, {"q"}).get("q", ""))
                elif not rota:
                    corpo = editor.abrir(parametros(query, {"caminho"}).get("caminho", ""))
                else:
                    raise ErroWeb(404, *_MENSAGENS_HTTP[404])
            except InputError as erro:
                raise ErroWeb(400, erro.code, str(erro)) from None
        self._enviar(
            200,
            json.dumps(corpo, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            "application/json",
        )

    def _receber_upload(self) -> None:
        """Valida pelos cabeçalhos e só então lê o corpo (``Content-Length`` já conferido)."""
        web = self.server.web
        texto = self.headers.get("Content-Length")
        tamanho = None if texto is None else int(texto) if len(texto) <= 18 else 10**18
        id_ = web.upload.receber(
            {nome: valor for nome, valor in self.headers.items()},
            tamanho,
            self._leitor,
            prazo_s=web.prazo_corpo,
        )
        corpo = json.dumps({"id": id_}, separators=(",", ":")).encode("utf-8")
        self._enviar(202, corpo, "application/json")

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _despachar


class ServidorWeb:
    """Servidor loopback do app web. ``porta=0`` escolhe uma porta livre."""

    host = HOST_LOOPBACK

    def __init__(
        self,
        *,
        vault: Path,
        porta: int = 0,
        prazo_cabecalho: float = PRAZO_CABECALHO_S,
        prazo_corpo: float = PRAZO_CORPO_S,
        max_conexoes: int = MAX_CONEXOES,
        watch: bool = False,
        prazo_consulta_s: float = PRAZO_CONSULTA_WEB_S,
        teto_resposta_bytes: int = TETO_RESPOSTA_WEB_BYTES,
        ingestor: Ingestor | None = None,
        atualizador: Atualizador | None = None,
        intervalo_entrada_s: float = INTERVALO_S,
        trocar_vault: Callable[[], bool] | None = None,
        movel: bool = False,
        pasta_do_acetes: Path | None = None,
    ) -> None:
        self.estaticos = _montar_estaticos(_PASTA_ESTATICA)
        if not vault.is_dir():
            raise InputError("INPUT_VAULT_NOT_FOUND", "A pasta do vault não existe.")
        self.vault = vault
        self.porta_pedida = porta
        self.prazo_cabecalho = prazo_cabecalho
        self.prazo_corpo = prazo_corpo
        self.max_conexoes = max_conexoes
        self.watch = watch
        self.leitura = LeituraGrafo(vault, prazo_s=prazo_consulta_s, teto_bytes=teto_resposta_bytes)
        self.editor = Editor(vault, self.leitura.abrir)
        self._leitor = LeitorEmSubprocesso()
        if ingestor is None:
            ingestor = self._leitor
        self.upload = ServicoUpload(vault, ingestor=ingestor)
        self.atualizador = atualizador
        self.trocar_vault = trocar_vault
        self.movel = movel
        self.entrada = EntradaAutomatica(
            vault, self.upload.ingestoes, ingestor=ingestor, intervalo_s=intervalo_entrada_s
        )
        self.upload.ao_depositar = self.entrada.registrar
        self.upload.ao_interromper = self.entrada.esquecer
        self.acetes = PonteAcetes(vault, indexar=not watch, pasta=pasta_do_acetes)
        self.token = gerar_token()
        self.porta = 0
        self._http: _Http | None = None
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        """Abre a porta (só 127.0.0.1) e atende em segundo plano."""
        self._http = _Http(self)
        self.porta = int(self._http.server_address[1])
        self._thread = threading.Thread(
            target=self._http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()
        if not self.movel:
            self.entrada.iniciar()

    def retomar(self) -> bool:
        """Religa a escuta se o sistema a derrubou; ``True`` se a página precisa ser recarregada.

        O iOS suspende o aplicativo em segundo plano e pode fechar o socket. A porta e o token
        continuam os mesmos quando dá, para quem estava escrevendo não perder nada.
        """
        if self._http is not None and self._responde():
            return False
        porta = self.porta
        self._desligar_escuta()
        for pedida in (porta, 0):
            self.porta_pedida = pedida
            try:
                self.iniciar()
            except OSError:
                continue
            return self.porta != porta
        raise ErroWeb(503, "WEB_UNAVAILABLE", "Não foi possível religar o servidor local.")

    def _responde(self) -> bool:
        try:
            with socket.create_connection((HOST_LOOPBACK, self.porta), timeout=1) as conexao:
                conexao.settimeout(2)
                pedido = f"HEAD / HTTP/1.1\r\nHost: {HOST_LOOPBACK}:{self.porta}\r\n\r\n"
                conexao.sendall(pedido.encode("ascii"))
                return conexao.recv(12) == b"HTTP/1.1 200"
        except OSError:
            return False

    def pedir_troca_de_vault(self) -> bool:
        """Abre o seletor de pasta do aplicativo; ``False`` se a pessoa cancelou.

        A vaga de ingestão fica reservada durante a escolha: trocar no meio de uma conversão a
        perderia. Só o aplicativo passa ``trocar_vault``; no navegador não há como escolher.
        """
        if self.trocar_vault is None:
            raise ErroWeb(
                409, "VAULT_SWITCH_NOT_SUPPORTED", "Só o aplicativo do Prometeu troca de vault."
            )
        vaga = self.upload.ingestoes.iniciar("")
        trocou = False
        try:
            trocou = self.trocar_vault()
        finally:
            if not trocou:
                self.upload.ingestoes.finalizar(vaga)
        return trocou

    def endereco_escuta(self) -> tuple[str, int]:
        assert self._http is not None
        host, porta = self._http.server_address[:2]
        return str(host), int(porta)

    def parar(self) -> None:
        """Encerra a leitura em andamento, a varredura e a escuta; o servidor não volta."""
        self._leitor.parar()
        self.acetes.encerrar()
        self.upload.aguardar(1)
        self.entrada.parar()
        self._desligar_escuta()

    def _desligar_escuta(self) -> None:
        if self._http is not None:
            self._http.parar()
            self._http = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    @property
    def url_inicial(self) -> str:
        return construir_url_inicial(self.host, self.porta, self.token)


def servir(vault: Path, *, porta: int = 0, abrir_navegador: bool = True) -> None:
    """``prometeu graph serve``: sobe o servidor e espera Ctrl+C."""
    servidor = ServidorWeb(vault=vault, porta=porta)
    servidor.iniciar()
    try:
        print(f"Prometeu em {servidor.url_inicial}", flush=True)
        print("Ctrl+C encerra.", flush=True)
        if abrir_navegador:
            webbrowser.open(servidor.url_inicial)
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        servidor.parar()
