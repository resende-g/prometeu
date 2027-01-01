"""Ingestão automática de ``prometeu/_entrada/``: desligada por padrão, ligada por um clique.

Uma varredura a cada 2 s procura PDF, EPUB, DOCX e Markdown novos na pasta. Um arquivo só é lido
quando tamanho e data ficam iguais em duas varreduras seguidas (cópia terminada) e passa pelo mesmo
caminho e pela mesma vaga única do upload. O que já foi lido fica em
``.prometeu/entrada-automatica.json`` com a assinatura (data e tamanho): sucesso e falha não se
repetem enquanto o arquivo não mudar. O que já estava na pasta ao ligar não é tocado. O arquivo
original nunca é movido nem apagado.
"""

import json
import os
import re
import secrets
import stat
import threading
from collections import deque
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from prometeu.application.notas_recebidas import e_markdown, receber_da_entrada
from prometeu.document.contracts import PrometeuError
from prometeu.vault.layout import INDEX_FOLDER, ROOT_FOLDER, VaultLayout, is_link
from prometeu.web.middleware import ErroWeb
from prometeu.web.upload import (
    IngestaoManager,
    Ingestor,
    LeitorEmSubprocesso,
    LeituraInterrompida,
)

__all__ = ["ARQUIVO_ESTADO", "EntradaAutomatica"]

ARQUIVO_ESTADO: Final = "entrada-automatica.json"
INTERVALO_S: Final = 2.0
_PASTA: Final = "_entrada"
_MAX_ESTADO_BYTES: Final = 16 * 1024 * 1024
_MAX_FALHAS: Final = 20
_MAX_RECENTES: Final = 5
_CODIGO: Final = re.compile(r"[A-Z][A-Z0-9_]{0,63}")

Assinatura = tuple[int, int]  # (mtime_ns, tamanho)


@dataclass(frozen=True, slots=True)
class _Visto:
    assinatura: Assinatura
    codigo: str | None = None  # código da falha; ``None`` = nada a mostrar


@dataclass(slots=True)
class _Estado:
    ligada: bool = False
    vistos: dict[str, _Visto] = field(default_factory=dict)


def _inteiro(valor: object) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _interpretar(corpo: bytes) -> _Estado:
    """Estado gravado; qualquer coisa fora do formato vale como desligada."""
    try:
        dados = json.loads(corpo.decode("utf-8"))
    except (ValueError, RecursionError):
        return _Estado()
    if not isinstance(dados, dict) or dados.get("ligada") is not True:
        return _Estado()
    brutos = dados.get("vistos")
    vistos: dict[str, _Visto] = {}
    for nome, item in brutos.items() if isinstance(brutos, dict) else ():
        if not (isinstance(item, list) and len(item) == 3 and all(map(_inteiro, item[:2]))):
            continue
        codigo = item[2] if isinstance(item[2], str) and _CODIGO.fullmatch(item[2]) else None
        vistos[nome] = _Visto((item[0], item[1]), codigo)
    return _Estado(True, vistos)


class EntradaAutomatica:
    """Liga, desliga e executa a ingestão automática de um vault (uma thread por servidor)."""

    def __init__(
        self,
        vault: Path,
        ingestoes: IngestaoManager,
        *,
        ingestor: Ingestor | None = None,
        intervalo_s: float = INTERVALO_S,
    ) -> None:
        self._vault = vault
        self._layout = VaultLayout(vault)
        self._ingestoes = ingestoes
        self._ingestor: Ingestor = ingestor if ingestor is not None else LeitorEmSubprocesso()
        self._intervalo_s = intervalo_s
        self._trava = threading.Lock()  # protege o arquivo de estado e os campos abaixo
        self._processando: str | None = None
        self._recentes: deque[dict[str, str]] = deque(maxlen=_MAX_RECENTES)
        self._convertidas = 0
        # Só a thread da varredura usa os dois abaixo.
        self._anteriores: dict[str, Assinatura] = {}
        self._sem_registro: dict[str, Assinatura] = {}  # lidos, mas o estado não pôde ser gravado
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    # --- estado em disco (relido sempre: outro processo pode ter ligado ou desligado) ----------

    def _ler(self) -> _Estado:
        try:
            caminho = self._layout.directory(INDEX_FOLDER) / ARQUIVO_ESTADO
            info = os.lstat(caminho)
            if is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_ESTADO_BYTES:
                return _Estado()
            return _interpretar(caminho.read_bytes())
        except (PrometeuError, OSError):
            return _Estado()

    def _gravar(self, estado: _Estado) -> None:
        """Troca atômica; levanta ``OSError``/``PrometeuError`` se não der para gravar."""
        pasta = self._layout.directory(INDEX_FOLDER, create=True)
        corpo = {
            "ligada": estado.ligada,
            "vistos": {n: [*v.assinatura, v.codigo] for n, v in sorted(estado.vistos.items())},
        }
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

    # --- interface web -------------------------------------------------------------------------

    def estado(self) -> dict[str, Any]:
        with self._trava:
            gravado = self._ler()
            falhas = [
                {"nome": nome, "codigo": visto.codigo}
                for nome, visto in sorted(gravado.vistos.items())
                if visto.codigo is not None
            ]
            return {
                "ligada": gravado.ligada,
                "processando": self._processando,
                "convertidas": self._convertidas,
                "recentes": list(self._recentes),
                "falhas": falhas[:_MAX_FALHAS],
                "total_falhas": len(falhas),
            }

    def ligar(self) -> None:
        """Passa a ler o que chegar daqui em diante; o que já está na pasta fica como está."""
        self._trocar(True)

    def desligar(self) -> None:
        """Para de ler (o arquivo em andamento termina) e esquece o que foi visto."""
        self._trocar(False)

    def _trocar(self, ligada: bool) -> None:
        with self._trava:
            if self._ler().ligada is ligada:
                return
            try:
                vistos: dict[str, _Visto] = {}
                if ligada:
                    self._layout.directory(ROOT_FOLDER, _PASTA, create=True)
                    vistos = {nome: _Visto(a) for nome, a in self._varrer().items()}
                self._gravar(_Estado(ligada, vistos))
            except (PrometeuError, OSError):
                raise ErroWeb(
                    503, "FILESYSTEM_ERROR", "Não foi possível gravar a escolha no vault."
                ) from None

    def tentar_de_novo(self) -> None:
        """Esquece as falhas: a próxima varredura lê esses arquivos outra vez."""
        with self._trava:
            estado = self._ler()
            vistos = {nome: v for nome, v in estado.vistos.items() if v.codigo is None}
            if len(vistos) == len(estado.vistos):
                return
            try:
                self._gravar(_Estado(estado.ligada, vistos))
            except (PrometeuError, OSError):
                raise ErroWeb(
                    503, "FILESYSTEM_ERROR", "Não foi possível gravar a escolha no vault."
                ) from None

    def registrar(self, nome: str) -> None:
        """Arquivo que o upload acabou de depositar: quem o lê é o próprio upload."""
        with suppress(PrometeuError, OSError):
            info = os.lstat(self._layout.entrada_path(nome))
            self._anotar(nome, _Visto((info.st_mtime_ns, info.st_size)))

    def esquecer(self, nome: str) -> None:
        """Upload interrompido pelo fim do servidor: a varredura da próxima vez o lê."""
        with suppress(PrometeuError, OSError), self._trava:
            estado = self._ler()
            if estado.vistos.pop(nome, None) is not None:
                self._gravar(estado)

    def _anotar(self, nome: str, visto: _Visto) -> None:
        with self._trava:
            estado = self._ler()
            if estado.ligada:
                estado.vistos[nome] = visto
                self._gravar(estado)

    # --- varredura -----------------------------------------------------------------------------

    def _varrer(self) -> dict[str, Assinatura]:
        """Arquivos comuns e visíveis da pasta, sem seguir links."""
        pasta = self._layout.directory(ROOT_FOLDER, _PASTA)
        achados: dict[str, Assinatura] = {}
        with os.scandir(pasta) as entradas:
            nomes = [entrada.name for entrada in entradas]
        for nome in nomes:
            if nome.startswith((".", "~$")):  # ocultos e temporários do Word
                continue
            try:
                nome.encode("utf-8")
                info = os.lstat(pasta / nome)
            except (OSError, UnicodeEncodeError):
                continue
            if stat.S_ISREG(info.st_mode) and not is_link(info):
                achados[nome] = (info.st_mtime_ns, info.st_size)
        return achados

    def passada(self) -> None:
        """Uma varredura: lê, um por vez, os arquivos novos que já pararam de mudar."""
        with self._trava:
            estado = self._ler()
            if not estado.ligada:
                self._anteriores = {}
                return
            atuais = self._varrer()
            sumidos = estado.vistos.keys() - atuais.keys()
            if sumidos:  # quem sai da pasta é esquecido; se voltar, é lido de novo
                for nome in sumidos:
                    del estado.vistos[nome]
                self._gravar(estado)
        prontos = [
            nome
            for nome, assinatura in sorted(atuais.items())
            if self._anteriores.get(nome) == assinatura
            and self._sem_registro.get(nome) != assinatura
            and not self._ja_visto(estado, nome, assinatura)
        ]
        self._anteriores = atuais
        for nome in prontos:
            if self._parar.is_set() or not self._ingerir(nome, atuais[nome]):
                return

    @staticmethod
    def _ja_visto(estado: _Estado, nome: str, assinatura: Assinatura) -> bool:
        visto = estado.vistos.get(nome)
        return visto is not None and visto.assinatura == assinatura

    def _ingerir(self, nome: str, assinatura: Assinatura) -> bool:
        """Lê um arquivo; ``False`` encerra a passada (vaga ocupada ou opção desligada)."""
        from prometeu.application.ingest import arquivo_visivel, parece_documento

        caminho = self._vault / ROOT_FOLDER / _PASTA / nome
        documento = parece_documento(caminho)
        if not documento and not (e_markdown(nome) and arquivo_visivel(caminho)):
            return True
        try:
            id_ = self._ingestoes.iniciar(nome)
        except ErroWeb:  # upload em andamento: fica para a próxima passada
            return False
        try:
            with self._trava:
                estado = self._ler()  # pode ter mudado enquanto a vaga estava com o upload
                if not estado.ligada:
                    return False
                if self._ja_visto(estado, nome, assinatura):
                    return True
                self._processando = nome
            self._ingestoes.processando(id_)
            try:
                nota, codigo = self._executar(nome) if documento else self._guardar(nome)
            except LeituraInterrompida:  # sem anotação, ele é relido na próxima vez
                return False
            try:
                self._anotar(nome, _Visto(assinatura, codigo))
            except (PrometeuError, OSError):  # disco cheio: não reler a cada 2 s
                self._sem_registro[nome] = assinatura
            if codigo is not None:
                self._ingestoes.falhar(id_, codigo)
                return True
            with self._trava:
                self._convertidas += 1
                self._recentes.appendleft({"nome": nome, "nota": nota or ""})
            self._ingestoes.concluir(id_, nota=nota)
            return True
        finally:
            with self._trava:
                self._processando = None
            self._ingestoes.finalizar(id_)

    def _executar(self, nome: str) -> tuple[str | None, str | None]:
        """``(nota, None)`` se deu certo; ``(None, código)`` se falhou."""
        try:
            resultado = self._ingestor(self._vault, nome)
        except LeituraInterrompida:
            raise
        except Exception:  # noqa: BLE001  (código fixo, sem texto da exceção)
            return None, "INGEST_FAILED"
        if resultado.get("status") == "failed":
            codigo = str(resultado.get("codigo") or "")
            return None, codigo if _CODIGO.fullmatch(codigo) else "INGEST_FAILED"
        nota = resultado.get("nota")
        return (str(nota) if nota else None), None

    def _guardar(self, nome: str) -> tuple[str | None, str | None]:
        """Como ``_executar``, para o Markdown, que entra na pasta de notas sem conversão."""
        try:
            return receber_da_entrada(self._vault, nome), None
        except PrometeuError as erro:
            return None, erro.code if _CODIGO.fullmatch(erro.code) else "INGEST_FAILED"
        except OSError:
            return None, "INGEST_FAILED"

    # --- thread --------------------------------------------------------------------------------

    def iniciar(self) -> None:
        self._parar.clear()
        self._thread = threading.Thread(target=self._laco, daemon=True)
        self._thread.start()

    def _laco(self) -> None:
        while not self._parar.wait(self._intervalo_s):
            # Pasta sumida, disco cheio, arquivo preso: a próxima passada tenta de novo.
            with suppress(PrometeuError, OSError):
                self.passada()

    def parar(self) -> None:
        """Para a varredura, sem esperar um documento em leitura (quem a encerra é o leitor)."""
        self._parar.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
            self._thread = None
