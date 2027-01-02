"""Rotas e verificações da API (``/api/*``).

I5: token, ``Host``, ``/api/config`` e ``/api/anexo``. I6: leitura do grafo (``/api/grafo``,
``/api/no/<id>``, ``/api/buscar``, ``/api/estatisticas``) sempre por ``ConsultasGrafo``; J: o
mapa do vault (``/api/mapa``), que a tela Universo usa para nomear as órbitas. I7: o
upload vive em ``web/upload.py`` e é reexportado aqui.
"""

import enum
import json
import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path
from urllib.parse import parse_qsl, unquote

import prometeu
from prometeu.document.contracts import GraphIndexError, InputError
from prometeu.document.ingest import is_safe_attachment_name
from prometeu.graph.consultas import ConsultasGrafo, ConsultasSQLite, FiltroGrafo
from prometeu.graph.indexer import caminho_do_indice
from prometeu.graph.limites import (
    LIMITE_MAPA_DOCUMENTOS_PADRAO,
    LIMITE_NOS_GRAFO_PADRAO,
    PRAZO_CONSULTA_WEB_S,
    TETO_RESPOSTA_WEB_BYTES,
)
from prometeu.graph.modelo import TipoAresta, TipoNo
from prometeu.vault.layout import ROOT_FOLDER, caminho_real
from prometeu.web.leitor import abrir_nota
from prometeu.web.middleware import ErroWeb, verificar_csrf, verificar_host
from prometeu.web.token import comparar_token
from prometeu.web.upload import (
    LIMITE_UPLOAD_BYTES,
    IngestaoManager,
    ServicoUpload,
    detectar_formato_upload,
    ler_corpo_upload,
    validar_nome_upload,
    validar_upload,
)

__all__ = [
    "LIMITE_UPLOAD_BYTES",
    "ErroWeb",
    "IngestaoManager",
    "LeituraGrafo",
    "RespostaApi",
    "ServicoUpload",
    "config",
    "detectar_formato_upload",
    "ler_anexo",
    "ler_corpo_upload",
    "parametros",
    "validar_nome_anexo",
    "validar_nome_upload",
    "validar_upload",
    "verificar_csrf",
    "verificar_host",
    "verificar_host_estatico",
    "verificar_token",
]

TAMANHO_MAXIMO_ANEXO = 16 * 1024 * 1024
_TIPOS_DE_IMAGEM = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


@dataclass(frozen=True)
class RespostaApi:
    corpo: bytes
    tipo: str


def verificar_token(recebido: str | None, esperado: str) -> None:
    """Token do cabeçalho ``X-Prometeu-Token`` igual ao da execução; senão 401."""
    if not comparar_token(recebido, esperado):
        raise ErroWeb(401, "WEB_TOKEN_INVALID", "Token de acesso ausente ou inválido.")


def verificar_host_estatico(host: str | None, porta: int) -> None:
    """Estáticos não exigem token, mas o ``Host`` continua conferido."""
    verificar_host(host, porta)


def config(
    vault: Path, *, watch: bool, pode_trocar: bool = False, movel: bool = False
) -> dict[str, object]:
    """``GET /api/config``: só leitura. ``movel``: a interface esconde o que o celular não faz."""
    return {
        "vault": str(vault),
        "watch": watch,
        "limite_upload_bytes": LIMITE_UPLOAD_BYTES,
        "versao": prometeu.__version__,
        "pode_trocar_vault": pode_trocar,
        "movel": movel,
    }


def _eh_link(caminho: Path) -> bool:
    junction: Callable[[str], bool] | None = getattr(os.path, "isjunction", None)
    return caminho.is_symlink() or (junction is not None and junction(str(caminho)))


def _invalido() -> ErroWeb:
    return ErroWeb(400, "WEB_REQUEST_INVALID", "Requisição inválida.")


def _nao_encontrado() -> ErroWeb:
    return ErroWeb(404, "WEB_NOT_FOUND", "Recurso não encontrado.")


def validar_nome_anexo(doc: str, nome: str) -> None:
    """Documento e nome de imagem simples (sem ``..``, barra, nome reservado do Windows)."""
    if (
        len(doc) > 128
        or not is_safe_attachment_name(f"{doc}.png")
        or not is_safe_attachment_name(nome)
    ):
        raise InputError("WEB_REQUEST_INVALID", "Requisição inválida.")


def ler_anexo(vault: Path, resto: str) -> RespostaApi:
    """``/api/anexo/<doc>/<nome>``: imagem de ``prometeu/anexos/<doc>/``, nunca fora dela.

    ``resto`` é o caminho cru depois de ``/api/anexo/`` (ainda codificado). Documento e nome
    são validados antes de tocar o disco; link simbólico ou junção em qualquer nível é 404.
    """
    partes = resto.split("/")
    if len(partes) != 2:
        raise _invalido()
    try:
        doc, nome = (unquote(parte, errors="strict") for parte in partes)
        validar_nome_anexo(doc, nome)
    except (InputError, UnicodeDecodeError):
        raise _invalido() from None
    raiz = vault / ROOT_FOLDER / "anexos"
    pasta = raiz / doc
    arquivo = pasta / nome
    try:
        if any(_eh_link(p) for p in (vault / ROOT_FOLDER, raiz, pasta, arquivo)):
            raise _nao_encontrado()
        contido = caminho_real(arquivo).is_relative_to(caminho_real(raiz))
        if not contido or not arquivo.is_file() or arquivo.stat().st_size > TAMANHO_MAXIMO_ANEXO:
            raise _nao_encontrado()
        dados = arquivo.read_bytes()
    except OSError:
        raise _nao_encontrado() from None
    return RespostaApi(dados, _TIPOS_DE_IMAGEM[arquivo.suffix.lower()])


# --- leitura do grafo (I6) ---------------------------------------------------------------------

_MAX_PARAMETROS = 16
_PARAMETROS_GRAFO = {
    "tipos",
    "tipos_aresta",
    "tag",
    "intensidade_min",
    "foco",
    "saltos",
    "limite_nos",
}
_PARAMETROS_BUSCA = {"q", "tipos", "tag", "limite", "cursor", "prefixo"}
_PARAMETROS_NO = {"cursor"}
_PARAMETROS_MAPA = {"documentos"}


def _consulta_invalida(mensagem: str) -> InputError:
    return InputError("QUERY_INVALID", mensagem)


def parametros(query: str, permitidos: set[str]) -> dict[str, str]:
    """Query string estrita: sem repetição, sem nome desconhecido, UTF-8 válido."""
    try:
        pares = parse_qsl(
            query, keep_blank_values=True, errors="strict", max_num_fields=_MAX_PARAMETROS
        )
    except ValueError:
        raise _consulta_invalida("Os parâmetros da consulta são inválidos.") from None
    achados: dict[str, str] = {}
    for nome, valor in pares:
        if nome not in permitidos or nome in achados:
            raise _consulta_invalida("Os parâmetros da consulta são inválidos.")
        achados[nome] = valor
    return achados


def _id_do_caminho(resto: str) -> str:
    if not resto or "/" in resto:
        raise _nao_encontrado()
    try:
        return unquote(resto, errors="strict")
    except UnicodeDecodeError:
        raise _consulta_invalida("O id informado é inválido.") from None


def _inteiro(valor: str | None, nome: str, padrao: int) -> int:
    if valor is None:
        return padrao
    if not valor.isascii() or not valor.isdigit():
        raise _consulta_invalida(f"O parâmetro {nome} deve ser um número inteiro.")
    return int(valor)


def _decimal(valor: str | None, nome: str, padrao: float) -> float:
    if valor is None:
        return padrao
    try:
        return float(valor)
    except ValueError:
        raise _consulta_invalida(f"O parâmetro {nome} deve ser um número.") from None


def _lista(valor: str | None) -> list[str]:
    return [] if not valor else valor.split(",")


def _jsonavel(valor: object) -> object:
    if isinstance(valor, enum.Enum):
        return valor.value
    if is_dataclass(valor) and not isinstance(valor, type):
        corpo = {campo.name: _jsonavel(getattr(valor, campo.name)) for campo in fields(valor)}
        if hasattr(valor, "parcial"):
            corpo["parcial"] = valor.parcial
        return corpo
    if isinstance(valor, Mapping):
        return {str(k): _jsonavel(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set, frozenset)):
        return [_jsonavel(v) for v in valor]
    return valor


def traduzir_erro(erro: Exception) -> ErroWeb | None:
    """Erro de consulta → resposta HTTP com o código estável; ``None`` se não for nosso."""
    if isinstance(erro, InputError):
        status = 404 if erro.code == "QUERY_NOT_FOUND" else 400
        return ErroWeb(status, erro.code, str(erro))
    if isinstance(erro, GraphIndexError):
        status = 504 if erro.code == "QUERY_TIMEOUT" else 503
        return ErroWeb(status, erro.code, str(erro))
    return None


class LeituraGrafo:
    """Rotas de leitura sobre ``ConsultasGrafo``; abre o índice na primeira consulta."""

    def __init__(
        self,
        vault: Path,
        *,
        prazo_s: float = PRAZO_CONSULTA_WEB_S,
        teto_bytes: int = TETO_RESPOSTA_WEB_BYTES,
        consultas: ConsultasGrafo | None = None,
    ) -> None:
        self._vault = vault
        self._db = caminho_do_indice(vault)
        self._prazo_s = prazo_s
        self._teto_bytes = teto_bytes
        self._consultas = consultas
        self._trava = threading.Lock()

    def abrir(self) -> ConsultasGrafo:
        with self._trava:
            if self._consultas is None:  # erro ao abrir não fica guardado: o índice pode surgir
                self._consultas = ConsultasSQLite(self._db, prazo_s=self._prazo_s)
            return self._consultas

    def responder(self, rota: str, resto: str, query: str) -> RespostaApi:
        """``rota``: grafo, no, nota, buscar, mapa ou estatisticas; ``resto``: o id cru."""
        try:
            dados = self._consultar(rota, resto, query)
        except (InputError, GraphIndexError) as erro:
            traduzido = traduzir_erro(erro)
            assert traduzido is not None
            raise traduzido from None
        corpo = json.dumps(_jsonavel(dados), ensure_ascii=False, separators=(",", ":")).encode()
        if len(corpo) > self._teto_bytes:
            raise ErroWeb(
                500,
                "WEB_RESPONSE_TOO_LARGE",
                "A resposta passou do teto permitido; reduza o limite ou use filtros.",
            )
        return RespostaApi(corpo, "application/json")

    def _consultar(self, rota: str, resto: str, query: str) -> object:
        if rota == "grafo":
            return self._grafo(parametros(query, _PARAMETROS_GRAFO))
        if rota == "no":
            cursor = parametros(query, _PARAMETROS_NO).get("cursor")
            return self.abrir().ler_nota(_id_do_caminho(resto), cursor=cursor)
        if rota == "nota":
            parametros(query, set())
            return abrir_nota(self._vault, self.abrir(), _id_do_caminho(resto))
        if rota == "buscar":
            return self._buscar(parametros(query, _PARAMETROS_BUSCA))
        if rota == "mapa":
            p = parametros(query, _PARAMETROS_MAPA)
            return self.abrir().mapa(
                documentos=_inteiro(
                    p.get("documentos"), "documentos", LIMITE_MAPA_DOCUMENTOS_PADRAO
                )
            )
        parametros(query, set())
        return self.abrir().estatisticas()

    def _grafo(self, p: dict[str, str]) -> object:
        try:
            tipos = frozenset(TipoNo(t) for t in _lista(p.get("tipos")))
            tipos_aresta = frozenset(TipoAresta(t) for t in _lista(p.get("tipos_aresta")))
        except ValueError:
            raise _consulta_invalida("O filtro tem um valor fora da ontologia.") from None
        filtro = FiltroGrafo(
            tipos=tipos,
            tipos_aresta=tipos_aresta,
            tag=p.get("tag") or None,
            intensidade_min=_decimal(p.get("intensidade_min"), "intensidade_min", 0.0),
            foco=p.get("foco") or None,
            saltos=_inteiro(p.get("saltos"), "saltos", FiltroGrafo().saltos),
        )
        limite = _inteiro(p.get("limite_nos"), "limite_nos", LIMITE_NOS_GRAFO_PADRAO)
        return self.abrir().subgrafo(filtro, limite_nos=limite)

    def _buscar(self, p: dict[str, str]) -> object:
        if "q" not in p:
            raise _consulta_invalida("Falta o parâmetro q com o texto da busca.")
        try:
            tipos = frozenset(TipoNo(t) for t in _lista(p.get("tipos")))
        except ValueError:
            raise _consulta_invalida("O filtro tem um valor fora da ontologia.") from None
        argumentos: dict[str, object] = {"tipos": tipos, "tag": p.get("tag") or None}
        if "limite" in p:
            argumentos["limite"] = _inteiro(p["limite"], "limite", 0)
        if "cursor" in p:
            argumentos["cursor"] = p["cursor"]
        if "prefixo" in p:
            if p["prefixo"] not in ("0", "1"):
                raise _consulta_invalida("O parâmetro prefixo deve ser 0 ou 1.")
            argumentos["prefixo"] = p["prefixo"] == "1"
        return self.abrir().buscar(p["q"], **argumentos)  # type: ignore[arg-type]
