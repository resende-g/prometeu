"""Gate I fechado (I14): o app web de ponta a ponta, só em 127.0.0.1 e sem rede externa."""

import re
import socket
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import requisitar, servidor_web  # noqa: E402
from tests.support.docx import paragraph, write_docx  # noqa: E402

_CABECALHOS = {"Content-Type": "application/octet-stream", "X-Prometeu-Nome": "parecer.docx"}
_CANARIO = "paradigmaxyzwebe2e"
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_URL_EXTERNA = re.compile(r"""(?:https?:)?//(?!127\.0\.0\.1|localhost)[\w.-]+\.[a-z]{2,}""", re.I)
# URIs de namespace (SVG, XHTML) são identificadores, não requisições.
# O React de produção monta ``https://react.dev/errors/<código>`` só como texto
# de mensagem de erro; nunca é buscado. Lista fechada: qualquer outro host falha.
_NAMESPACES = ("www.w3.org/", "react.dev/errors/")


@contextmanager
def _sem_rede_externa() -> Iterator[list[Any]]:
    """Registra todo ``connect`` para fora do loopback e o recusa."""
    tentativas: list[Any] = []
    original_connect = socket.socket.connect
    original_ex = socket.socket.connect_ex

    def _fora(endereco: Any) -> bool:
        return not (isinstance(endereco, tuple) and str(endereco[0]) in _LOOPBACK)

    def conectar(self: socket.socket, endereco: Any) -> None:
        if _fora(endereco):
            tentativas.append(endereco)
            raise OSError("Rede externa bloqueada pelo teste I14")
        original_connect(self, endereco)

    def conectar_ex(self: socket.socket, endereco: Any) -> int:
        if _fora(endereco):
            tentativas.append(endereco)
            return 1
        return original_ex(self, endereco)

    socket.socket.connect = conectar  # type: ignore[method-assign]
    socket.socket.connect_ex = conectar_ex  # type: ignore[method-assign]
    try:
        yield tentativas
    finally:
        socket.socket.connect = original_connect  # type: ignore[method-assign]
        socket.socket.connect_ex = original_ex  # type: ignore[method-assign]


def _esperar(servidor: Any, id_: str, prazo_s: float = 60.0) -> dict[str, Any]:
    fim = time.monotonic() + prazo_s
    while time.monotonic() < fim:
        estado = requisitar(servidor, "GET", f"/api/ingestoes/{id_}").json()
        if estado["estado"] in ("concluida", "falhou"):
            return estado
        time.sleep(0.1)
    raise AssertionError("a ingestão não terminou no prazo")


def test_upload_indice_api(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    docx = write_docx(tmp_path / "origem.docx", paragraph(f"Parecer sobre {_CANARIO}."))

    with _sem_rede_externa() as tentativas, servidor_web(tmp_path) as servidor:
        envio = requisitar(
            servidor, "POST", "/api/upload", cabecalhos=_CABECALHOS, corpo=docx.read_bytes()
        )
        assert envio.status == 202
        estado = _esperar(servidor, envio.json()["id"])
        assert estado["estado"] == "concluida", estado
        indexar_vault(servidor.vault)
        busca = requisitar(servidor, "GET", f"/api/buscar?q={_CANARIO}")
        nota = requisitar(servidor, "GET", f"/api/no/{busca.json()['itens'][0]['id']}")

    assert busca.status == 200
    assert busca.json()["itens"], "a nota ingerida deveria aparecer na busca"
    assert nota.status == 200
    assert nota.json()["caminho"] == estado["nota"]
    assert tentativas == []


def test_app_abre_em_127_0_0_1_sem_requisicao_externa(tmp_path: Path) -> None:
    with _sem_rede_externa() as tentativas, servidor_web(tmp_path, indexar=True) as servidor:
        host, porta = servidor.endereco_escuta()
        pagina = requisitar(servidor, "GET", "/", token=False)
        config = requisitar(servidor, "GET", "/api/config")
        grafo = requisitar(servidor, "GET", "/api/grafo")
        estaticos = {nome: corpo for nome, (corpo, _) in servidor.estaticos.items()}

    assert (host, porta) == ("127.0.0.1", servidor.porta)
    assert servidor.url_inicial.startswith(f"http://127.0.0.1:{servidor.porta}/")
    assert pagina.status == 200
    assert config.status == 200 and grafo.status == 200
    assert tentativas == []
    assert estaticos, "o app empacotado deveria ter ao menos o index.html"
    for nome, corpo in estaticos.items():
        if not nome.endswith((".html", ".js", ".css", ".svg", ".json")):
            continue
        texto = corpo.decode("utf-8", errors="replace")
        achados = [
            m.group(0)
            for m in _URL_EXTERNA.finditer(texto)
            if not any(ns in texto[m.start() : m.end() + 20] for ns in _NAMESPACES)
        ]
        assert achados == [], f"{nome} referencia endereço externo: {achados[:3]}"


@pytest.mark.parametrize("rota", ["/api/config", "/api/estatisticas"])
def test_api_exige_token_mesmo_em_loopback(tmp_path: Path, rota: str) -> None:
    with servidor_web(tmp_path) as servidor:
        assert requisitar(servidor, "GET", rota, token=False).status == 401
