"""Acetes: lê as coletas do painel aberto neste computador.

O Acetes coleta dados de sites e, com o painel aberto, serve cada coleta em JSON Lines em
``http://127.0.0.1:<porta>/exportar/<n>.jsonl``. O endereço e a chave do painel ficam em
``<pasta do Acetes>/painel.txt``, que só o usuário lê. Nada aqui roda sozinho: quem chama só procura
o painel depois de a pessoa clicar em **Conectar**. Quem transforma registro em nota é
``acetes_notas.py``.

A conexão é sempre com o literal ``127.0.0.1``. Do ``painel.txt`` só saem a porta e a chave, e a
chave nunca vai para log, mensagem ou resposta. O que veio de um site é hostil: cada linha tem teto
de tamanho e só vale no formato que o Acetes escreve.
"""

import hashlib
import http.client
import json
import os
import re
import select
import stat
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from prometeu.markdown.exporter import normalize_text
from prometeu.vault.layout import is_link

__all__ = [
    "MAX_LINHA_BYTES",
    "AcetesIndisponivel",
    "Acervo",
    "Coleta",
    "Painel",
    "Parar",
    "Registro",
    "achar_painel",
    "ler_acervo",
    "ler_registro",
    "linhas_da_coleta",
    "linhas_do_arquivo",
    "pasta_do_acetes",
]

MAX_LINHA_BYTES: Final = 1024 * 1024

_HOST: Final = "127.0.0.1"
_PRAZO_S: Final = 10.0
_PRAZO_EXPORTAR_S: Final = 600.0  # o Acetes monta o arquivo inteiro antes do primeiro byte
_MAX_ESTADO_BYTES: Final = 16 * 1024 * 1024
_MAX_ENDERECO_BYTES: Final = 1024
_MAX_CAMPOS: Final = 200
_ENDERECO: Final = re.compile(
    rf"http://{re.escape(_HOST)}:([1-9][0-9]{{0,4}})/entrar\?chave=([A-Za-z0-9_-]{{16,128}})"
)
_ROTA: Final = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

Parar = Callable[[], bool]


class AcetesIndisponivel(Exception):
    """O painel não respondeu como esperado; a mensagem é fixa e diz o que fazer."""

    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo


def _fechado() -> AcetesIndisponivel:
    return AcetesIndisponivel(
        "ACETES_CLOSED",
        "O Acetes não está aberto neste computador. Abra o Acetes e tente de novo.",
    )


def _estranho() -> AcetesIndisponivel:
    return AcetesIndisponivel(
        "ACETES_ERROR",
        "O Acetes respondeu de um jeito que o Prometeu não entende. Atualize os dois e tente "
        "de novo.",
    )


def _sem_banco() -> AcetesIndisponivel:
    return AcetesIndisponivel(
        "ACETES_ERROR",
        "O Acetes está aberto, mas não conseguiu ler as coletas. Veja o aviso na janela dele.",
    )


def _nao_exportou() -> AcetesIndisponivel:
    return AcetesIndisponivel(
        "ACETES_ERROR",
        "O Acetes não conseguiu exportar esta coleta. Veja, na janela dele, se ela ainda existe.",
    )


# --- painel ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Painel:
    porta: int
    chave: str = field(repr=False)


def pasta_do_acetes() -> Path:
    escolhida = os.environ.get("ACETES_HOME")
    return Path(escolhida) if escolhida else Path.home() / ".acetes"


def achar_painel(pasta: Path | None = None) -> Painel:
    """Porta e chave do painel aberto, de ``painel.txt``; o Acetes apaga o arquivo ao fechar."""
    arquivo = (pasta_do_acetes() if pasta is None else pasta) / "painel.txt"
    try:
        info = os.lstat(arquivo)
        if is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_ENDERECO_BYTES:
            raise _fechado()
        achado = _ENDERECO.fullmatch(arquivo.read_text("ascii").strip())
    except (OSError, ValueError):
        raise _fechado() from None
    if achado is None or int(achado[1]) > 65535:
        raise _fechado()
    return Painel(int(achado[1]), achado[2])


def _nunca() -> bool:
    return False


class _Resposta:
    """Um ``GET`` ao painel. Só ``127.0.0.1``, sem proxy e sem seguir redirecionamento."""

    def __init__(self, painel: Painel, caminho: str, *, prazo_s: float, parar: Parar) -> None:
        self._conexao = http.client.HTTPConnection(_HOST, painel.porta, timeout=_PRAZO_S)
        try:
            self._conexao.request(
                "GET", caminho, headers={"Cookie": f"acetes_{painel.porta}={painel.chave}"}
            )
            self.parou = not self._esperar(prazo_s, parar)
            if self.parou:
                self.fechar()
                return
            self._resposta = self._conexao.getresponse()
        except (OSError, http.client.HTTPException):
            self.fechar()
            raise _fechado() from None
        if not (self._resposta.getheader("Server") or "").startswith("Acetes"):
            self.fechar()  # o Acetes caiu e outro programa ficou com a porta dele
            raise _fechado()
        if self._resposta.status != 200:
            self.fechar()
            erros = {400: _nao_exportou, 403: _fechado, 502: _sem_banco}
            raise erros.get(self._resposta.status, _estranho)()

    def _esperar(self, prazo_s: float, parar: Parar) -> bool:
        """Espera o começo da resposta em passos curtos; ``False`` se a pessoa mandou parar."""
        fim = time.monotonic() + prazo_s
        while not parar():
            if self._conexao.sock is None or time.monotonic() > fim:
                raise _fechado()
            if select.select([self._conexao.sock], [], [], 0.25)[0]:
                return True
        return False

    def ler(self, maximo: int) -> bytes:
        try:
            return self._resposta.read(maximo)
        except (OSError, http.client.HTTPException):
            raise _fechado() from None

    def linha(self, maximo: int) -> bytes:
        try:
            return self._resposta.readline(maximo)
        except (OSError, http.client.HTTPException):
            raise _fechado() from None

    @property
    def faltou(self) -> bool:
        """O painel fechou antes de mandar tudo o que prometeu no ``Content-Length``."""
        return bool(self._resposta.length)

    def fechar(self) -> None:
        self._conexao.close()


# --- o que há para receber ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Coleta:
    id: int
    rota: str
    fonte: str
    criada_em: str
    registros: int
    por_baixar: int
    coletando: bool


@dataclass(frozen=True, slots=True)
class Acervo:
    versao: str
    pasta: Path | None
    coletas: tuple[Coleta, ...]


def _numero(valor: object) -> int:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0 else 0


def _texto_curto(valor: object, maximo: int = 200) -> str:
    return normalize_text(valor).strip()[:maximo] if isinstance(valor, str) else ""


def _mapa(valor: object) -> Mapping[str, Any]:
    return valor if isinstance(valor, dict) else {}


def _lista(valor: object) -> list[Mapping[str, Any]]:
    return [i for i in valor if isinstance(i, dict)] if isinstance(valor, list) else []


def _fontes(areas: object) -> dict[str, str]:
    """Nome do site de cada rota, quando a pessoa o arrumou numa área do Acetes."""
    nomes: dict[str, str] = {}
    for area in _lista(areas):
        for fonte in _lista(area.get("fontes")):
            bots = fonte.get("bots")
            for rota in bots if isinstance(bots, list) else []:
                if isinstance(rota, str):
                    nomes[rota] = _texto_curto(fonte.get("nome"))
    return nomes


def ler_acervo(painel: Painel) -> Acervo:
    """Versão, pasta do acervo e as coletas que o painel mostra (as 50 mais recentes)."""
    resposta = _Resposta(painel, "/api/estado", prazo_s=_PRAZO_S, parar=_nunca)
    try:
        corpo = resposta.ler(_MAX_ESTADO_BYTES + 1)
        dados = json.loads(corpo) if len(corpo) <= _MAX_ESTADO_BYTES else None
    except (ValueError, RecursionError):
        raise _estranho() from None
    finally:
        resposta.fechar()
    if not isinstance(dados, dict) or not isinstance(dados.get("versao"), str):
        raise _estranho()
    if dados.get("banco") != "pronto":
        raise _sem_banco()
    fontes = _fontes(dados.get("areas"))
    coletas: list[Coleta] = []
    for item in _lista(dados.get("coletas")):
        rota, id_ = item.get("rota"), _numero(item.get("id"))
        if not id_ or not isinstance(rota, str) or not _ROTA.fullmatch(rota):
            continue
        placar, tarefas = _mapa(item.get("placar")), _mapa(item.get("tarefas"))
        coletas.append(
            Coleta(
                id=id_,
                rota=rota,
                fonte=fontes.get(rota, ""),
                criada_em=_texto_curto(item.get("criada_em"), 40),
                registros=_numero(placar.get("coletados")),
                por_baixar=_numero(placar.get("por_baixar")),
                coletando=_numero(tarefas.get("pendente")) > 0,
            )
        )
    bruta = dados.get("acervo")
    pasta = Path(bruta) if isinstance(bruta, str) and bruta and "\x00" not in bruta else None
    versao = _texto_curto(dados["versao"], 20)
    return Acervo(versao, pasta if pasta and pasta.is_absolute() else None, tuple(coletas))


def linhas_da_coleta(painel: Painel, coleta: int, *, parar: Parar = _nunca) -> Iterator[bytes]:
    """Cada linha do JSON Lines da coleta; ``b""`` no lugar da que passa de 1 MiB."""
    caminho = f"/exportar/{coleta}.jsonl"
    resposta = _Resposta(painel, caminho, prazo_s=_PRAZO_EXPORTAR_S, parar=parar)
    if resposta.parou:
        return
    try:
        yield from _linhas(resposta.linha)
        if resposta.faltou:
            raise _fechado()
    finally:
        resposta.fechar()


def linhas_do_arquivo(dados: bytes) -> Iterator[bytes]:
    """As linhas de um ``.jsonl`` que a pessoa baixou do Acetes e escolheu na tela."""
    inicio = 3 if dados.startswith(b"\xef\xbb\xbf") else 0

    def ler(maximo: int) -> bytes:
        nonlocal inicio
        fim = dados.find(b"\n", inicio, inicio + maximo) + 1 or min(inicio + maximo, len(dados))
        linha, inicio = dados[inicio:fim], fim
        return linha

    return _linhas(ler)


def _linhas(ler: Callable[[int], bytes]) -> Iterator[bytes]:
    while linha := ler(MAX_LINHA_BYTES + 1):
        if len(linha) <= MAX_LINHA_BYTES:
            if linha.strip():
                yield linha
            continue
        while linha and not linha.endswith(b"\n"):
            linha = ler(MAX_LINHA_BYTES + 1)
        yield b""


# --- registro ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Registro:
    """Uma linha do JSON Lines, já conferida."""

    dados: tuple[tuple[str, str], ...]
    busca: tuple[str, ...]
    pagina: str
    coletado_em: str
    tem_documento: bool
    documento_url: str
    markdown: str
    """Onde está o texto convertido, relativo à pasta do acervo; vazio se ainda não há."""
    chave: str


def _valor(valor: object) -> str | None:
    """Texto do campo, ``""`` se vazio e ``None`` se não é um valor simples."""
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor
    return str(valor) if isinstance(valor, (int, float)) else None


def _valores(mapa: object) -> dict[str, str] | None:
    if not isinstance(mapa, dict) or len(mapa) > _MAX_CAMPOS:
        return None
    valores: dict[str, str] = {}
    for nome, bruto in mapa.items():
        if (valor := _valor(bruto)) is None:
            return None
        valores[nome] = valor
    return valores


def ler_registro(linha: bytes) -> Registro | None:
    """O registro da linha, ou ``None`` se ela não segue o formato do Acetes ou está vazia."""
    try:
        bruto = json.loads(linha.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(bruto, dict):
        return None
    dados, busca = _valores(bruto.get("dados")), _valores(bruto.get("parametros") or {})
    documento = bruto.get("documento") or {}
    if dados is None or busca is None or not isinstance(documento, dict):
        return None
    url, markdown = (
        valor if isinstance(valor := documento.get(nome), str) else ""
        for nome in ("documento_url", "markdown")
    )
    if not any(v.strip() for v in dados.values()) and not url:
        return None
    identidade = json.dumps([bruto["dados"], url], ensure_ascii=True, sort_keys=True)
    return Registro(
        dados=tuple((nome, valor) for nome, valor in dados.items() if valor.strip()),
        busca=tuple(v for v in map(_texto_curto, busca.values()) if v),
        pagina=_texto_curto(bruto.get("pagina_url"), 2100),
        coletado_em=_texto_curto(bruto.get("coletado_em"), 40),
        tem_documento=any(documento.values()),
        documento_url=_texto_curto(url, 2100),
        markdown=markdown,
        chave=hashlib.sha256(identidade.encode("ascii")).hexdigest()[:32],
    )
