"""Atualizar agora: baixa o instalador da release oficial, confere e o abre (só Windows).

No pacote ``.deb`` do Linux nada disso roda: a interface mostra o comando e quem instala é a pessoa.

Existe só no aplicativo instalado e só roda no clique em "Atualizar agora". O navegador não
escolhe nada: a versão vem da consulta de ``atualizacoes.procurar`` e os endereços são montados
aqui, sempre no repositório do Prometeu. O arquivo só é aberto se o SHA-256 bater com o
``SHA256SUMS.txt`` da mesma release. O instalador não é assinado: a conferência pega download
corrompido ou trocado no caminho, não uma release publicada por quem invadisse a conta do GitHub.
"""

import contextlib
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Final, Protocol
from urllib.parse import urlsplit

from prometeu.application.atualizacoes import (
    REPOSITORIO,
    SOMAS,
    AtualizacaoIndisponivel,
    Resultado,
    nome_do_instalador,
    procurar,
)

__all__ = [
    "Atualizador",
    "abrir_instalador",
    "baixar_instalador",
    "pasta_da_instalacao",
    "veio_do_deb",
]

_MAX_INSTALADOR: Final = 400 * 1024 * 1024
_MAX_SOMAS: Final = 64 * 1024
_BLOCO: Final = 256 * 1024
_PRAZO_REDE_S: Final = 30.0
_PRAZO_TOTAL_S: Final = 30 * 60.0
_PRAZO_OCUPADO_S: Final = 10 * 60.0
_PAUSA_ANTES_DE_FECHAR_S: Final = 1.5
_VERSAO: Final = re.compile(r"\d+\.\d+\.\d+")
_LINHA_SOMA: Final = re.compile(r"([0-9a-fA-F]{64}) [ *](\S+)")
# O GitHub redireciona o download para o armazenamento dele.
_DOMINIO: Final = "github.com"
_DOMINIO_ARQUIVOS: Final = ".githubusercontent.com"
_PYTHON_DO_DEB: Final = Path("/opt/prometeu/python/bin")  # apps/linux/montar.sh


class Resposta(Protocol):
    headers: Any

    def read(self, n: int = -1, /) -> bytes: ...


Abrir = Callable[[str], AbstractContextManager[Resposta]]
Andamento = Callable[[int, int | None], None]


def _endereco_permitido(url: str) -> bool:
    partes = urlsplit(url)
    host = (partes.hostname or "").lower()
    return partes.scheme == "https" and (host == _DOMINIO or host.endswith(_DOMINIO_ARQUIVOS))


class _SoGitHub(urllib.request.HTTPRedirectHandler):
    """Segue redirecionamento só em HTTPS e só para o GitHub."""

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        if not _endereco_permitido(newurl):
            raise AtualizacaoIndisponivel("O download foi desviado para fora do GitHub.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _abrir_padrao(url: str) -> AbstractContextManager[Resposta]:
    pedido = urllib.request.Request(url, headers={"User-Agent": "Prometeu"})  # noqa: S310
    abridor = urllib.request.build_opener(_SoGitHub())
    resposta: AbstractContextManager[Resposta] = abridor.open(pedido, timeout=_PRAZO_REDE_S)
    return resposta


def _url(versao: str, nome: str) -> str:
    return f"https://{_DOMINIO}/{REPOSITORIO}/releases/download/v{versao}/{nome}"


def _soma_publicada(texto: str, nome: str) -> str:
    achadas = [
        m[1].lower()
        for linha in texto.splitlines()
        if (m := _LINHA_SOMA.fullmatch(linha.strip())) is not None and m[2] == nome
    ]
    if len(achadas) != 1:
        raise AtualizacaoIndisponivel("A release não traz o SHA-256 do instalador.")
    return achadas[0]


def _eh_link(pasta: Path) -> bool:
    junction: Callable[[Path], bool] | None = getattr(os.path, "isjunction", None)  # 3.12+
    return pasta.is_symlink() or (junction is not None and junction(pasta))


def _limpar(pasta: Path) -> None:
    """Apaga só os instaladores que o próprio Prometeu baixou antes."""
    for antigo in pasta.glob("Prometeu-Setup-*.exe*"):
        with contextlib.suppress(OSError):  # em uso: fica para a próxima
            antigo.unlink()


def baixar_instalador(
    versao: str,
    pasta: Path,
    *,
    abrir: Abrir = _abrir_padrao,
    andamento: Andamento = lambda _baixado, _total: None,
    maximo: int = _MAX_INSTALADOR,
) -> Path:
    """Baixa o instalador da ``versao`` para ``pasta`` e só o devolve com o SHA-256 conferido."""
    if _VERSAO.fullmatch(versao) is None:
        raise AtualizacaoIndisponivel("A versão publicada tem um número inesperado.")
    nome = nome_do_instalador(versao)
    final = pasta / nome
    parcial = pasta / (nome + ".parcial")
    fim = time.monotonic() + _PRAZO_TOTAL_S
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        if _eh_link(pasta):
            raise AtualizacaoIndisponivel("A pasta de atualização é um link; nada foi baixado.")
        _limpar(pasta)
        with abrir(_url(versao, SOMAS)) as resposta:
            somas = resposta.read(_MAX_SOMAS + 1)
        if len(somas) > _MAX_SOMAS:
            raise AtualizacaoIndisponivel("A lista de SHA-256 veio grande demais.")
        esperada = _soma_publicada(somas.decode("utf-8", "replace"), nome)
        conta = hashlib.sha256()
        baixado = 0
        with abrir(_url(versao, nome)) as resposta, parcial.open("xb") as saida:
            tamanho = str(resposta.headers.get("Content-Length") or "")
            total = int(tamanho) if tamanho.isascii() and tamanho.isdigit() else None
            while bloco := resposta.read(_BLOCO):
                baixado += len(bloco)
                if baixado > maximo:
                    raise AtualizacaoIndisponivel("O instalador veio grande demais.")
                if time.monotonic() > fim:
                    raise TimeoutError
                conta.update(bloco)
                saida.write(bloco)
                andamento(baixado, total)
            saida.flush()
            os.fsync(saida.fileno())
        if conta.hexdigest() != esperada:
            raise AtualizacaoIndisponivel(
                "O arquivo baixado não confere com o SHA-256 da release e foi descartado."
            )
        os.replace(parcial, final)
        return final
    except urllib.error.HTTPError:
        raise AtualizacaoIndisponivel("O GitHub não entregou o instalador desta versão.") from None
    except urllib.error.URLError:
        raise AtualizacaoIndisponivel(
            "Não foi possível baixar. Confira a conexão com a internet."
        ) from None
    except OSError:
        raise AtualizacaoIndisponivel(
            "O download parou no meio. Confira a conexão e o espaço em disco."
        ) from None
    finally:
        with contextlib.suppress(OSError):
            parcial.unlink(missing_ok=True)


def pasta_da_instalacao(executavel: Path | None = None) -> Path | None:
    """Pasta onde o instalador pôs o Prometeu; ``None`` em qualquer outro jeito de rodar."""
    if sys.platform != "win32":
        return None
    pasta = (executavel or Path(sys.executable)).parent
    raiz = pasta.parent
    if pasta.name.lower() != "python" or not (raiz / "unins000.exe").is_file():
        return None
    return raiz


def veio_do_deb() -> bool:
    """Se este Prometeu roda com o Python do pacote do Linux."""
    return Path(sys.executable).parent == _PYTHON_DO_DEB


def pasta_de_downloads() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Local") / "Prometeu" / "atualizacao"


def argumentos_do_instalador(instalador: Path) -> list[str]:
    """Mostra só o andamento, fecha o que estiver usando o Prometeu e o abre de novo no fim."""
    return [
        str(instalador),
        "/SP-",
        "/SILENT",
        "/NORESTART",
        "/CLOSEAPPLICATIONS",
        "/FORCECLOSEAPPLICATIONS",
        "/REABRIR=1",
        f"/LOG={instalador.with_suffix('.log')}",
    ]


def abrir_instalador(instalador: Path) -> None:
    solto = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    # Fora da pasta do Prometeu, para não prender o que o instalador vai trocar.
    subprocess.Popen(  # noqa: S603  (arquivo conferido, argumentos fixos)
        argumentos_do_instalador(instalador),
        cwd=instalador.parent,
        creationflags=solto,
        close_fds=True,
    )


Liberar = Callable[[], None]


class Atualizador:
    """Uma atualização por vez, em segundo plano; ``estado`` alimenta a interface."""

    def __init__(
        self,
        fechar: Callable[[], None],
        *,
        pasta: Path | None = None,
        consultar: Callable[[], Resultado] = procurar,
        baixar: Callable[..., Path] = baixar_instalador,
        abrir: Callable[[Path], None] = abrir_instalador,
        pausa_s: float = _PAUSA_ANTES_DE_FECHAR_S,
        prazo_ocupado_s: float = _PRAZO_OCUPADO_S,
    ) -> None:
        self._fechar = fechar
        self._pasta = pasta
        self._consultar = consultar
        self._baixar = baixar
        self._abrir = abrir
        self._pausa_s = pausa_s
        self._prazo_ocupado_s = prazo_ocupado_s
        self._trava = threading.Lock()
        self._estado: dict[str, Any] = {"estado": "parado"}
        self._thread: threading.Thread | None = None

    @classmethod
    def da_instalacao(cls, fechar: Callable[[], None]) -> "Atualizador | None":
        return None if pasta_da_instalacao() is None else cls(fechar)

    def estado(self) -> dict[str, Any]:
        with self._trava:
            return dict(self._estado)

    def _mudar(self, estado: str, **extra: Any) -> None:
        with self._trava:
            self._estado = {"estado": estado, **extra}

    def iniciar(self, reservar: Callable[[], Liberar | None]) -> bool:
        """Começa a atualizar; ``False`` se já havia uma em andamento.

        ``reservar`` ocupa a vaga de leitura de documentos (``None`` enquanto há uma em uso):
        o Prometeu nunca fecha no meio de uma leitura feita por ele.
        """
        with self._trava:
            if self._estado["estado"] not in ("parado", "falhou"):
                return False
            self._estado = {"estado": "baixando", "baixado": 0, "total": None}
        self._thread = threading.Thread(target=self._executar, args=(reservar,), daemon=True)
        self._thread.start()
        return True

    def esperar(self, prazo_s: float) -> None:
        if self._thread is not None:
            self._thread.join(prazo_s)

    def _executar(self, reservar: Callable[[], Liberar | None]) -> None:
        try:
            self._atualizar(reservar)
        except AtualizacaoIndisponivel as erro:
            self._mudar("falhou", mensagem=str(erro))
        except Exception:  # sem texto da exceção na interface
            self._mudar("falhou", mensagem="Não foi possível abrir o instalador.")

    def _atualizar(self, reservar: Callable[[], Liberar | None]) -> None:
        nova = self._consultar()
        if not nova.ha_nova or nova.ultima is None:
            raise AtualizacaoIndisponivel("Você já está na versão mais nova.")
        if not nova.instalador:
            raise AtualizacaoIndisponivel("Esta versão não traz o instalador do Windows.")
        arquivo = self._baixar(
            nova.ultima,
            self._pasta or pasta_de_downloads(),
            andamento=lambda baixado, total: self._mudar("baixando", baixado=baixado, total=total),
        )
        fim = time.monotonic() + self._prazo_ocupado_s
        while (liberar := reservar()) is None:
            if time.monotonic() > fim:
                raise AtualizacaoIndisponivel(
                    "Ainda há um documento sendo lido. Tente de novo quando terminar."
                )
            self._mudar("esperando")
            time.sleep(0.2)
        try:
            self._mudar("instalando", versao=nova.ultima)
            self._abrir(arquivo)
        except BaseException:
            liberar()
            raise
        time.sleep(self._pausa_s)  # a interface lê "instalando" antes de a janela sumir
        self._fechar()
