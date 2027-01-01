"""Um painel do Acetes de mentira: mesmas regras de ``Host`` e cookie, mesmos JSON Lines.

Segue o que o Acetes 0.0.11 serve em ``/api/estado`` e ``/exportar/<n>.jsonl``. Os dados são
inventados.
"""

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

CHAVE = "chave-de-teste-0123456789abcdefghij"


def registro(numero: int, **mudancas: Any) -> dict[str, Any]:
    """Uma linha exportada de uma rota sem documento."""
    return {
        "dados": {
            "processo": f"Processo {numero}",
            "relator": "Des. Fictício",
            "ementa": "Texto da ementa. " * 20,
        },
        "parametros": {"termo": "lgpd"},
        "pagina_url": f"https://tribunal.example/busca?p={numero}",
        "coletado_em": "2026-12-01T10:00:00-03:00",
        **mudancas,
    }


def jsonl(*registros: object) -> bytes:
    return b"".join(json.dumps(r, ensure_ascii=False).encode() + b"\n" for r in registros)


class PainelFalso:
    def __init__(self, casa: Path) -> None:
        self.casa = casa
        self.acervo = casa / "acervo"
        self.coletas: dict[int, tuple[str, bytes]] = {}
        self.pedidos: list[tuple[str, str | None]] = []  # (caminho, Cookie)
        self.banco = "pronto"
        self.servidor = "Acetes"
        self.demora_s = 0.0
        self.cortar_em: int | None = None  # fecha a conexão depois destes bytes
        self.porta = 0

    def estado(self) -> dict[str, Any]:
        return {
            "versao": "0.0.11",
            "banco": self.banco,
            "acervo": str(self.acervo),
            "areas": [
                {"id": 1, "nome": "Justiça", "fontes": [{"nome": "Tribunal", "bots": ["julgados"]}]}
            ],
            "coletas": [
                {
                    "id": id_,
                    "rota": rota,
                    "criada_em": "2026-12-01T10:00:00-03:00",
                    "placar": {"coletados": corpo.count(b"\n"), "por_baixar": 0},
                    "tarefas": {"concluida": 1},
                }
                for id_, (rota, corpo) in sorted(self.coletas.items(), reverse=True)
            ],
        }

    def publicar_endereco(self, porta: int | None = None, chave: str = CHAVE) -> None:
        self.casa.mkdir(parents=True, exist_ok=True)
        (self.casa / "painel.txt").write_text(
            f"http://127.0.0.1:{porta or self.porta}/entrar?chave={chave}\n", "ascii"
        )


@contextmanager
def painel_falso(casa: Path) -> Iterator[PainelFalso]:
    painel = PainelFalso(casa)

    class Pedido(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            painel.pedidos.append((self.path, self.headers.get("Cookie")))
            if self.headers.get("Host") != f"127.0.0.1:{painel.porta}":
                return self._responder(421, b"")
            if self.headers.get("Cookie") != f"acetes_{painel.porta}={CHAVE}":
                return self._responder(403, b"")
            if self.path == "/api/estado":
                return self._responder(200, json.dumps(painel.estado()).encode())
            achada = painel.coletas.get(int(self.path.split("/")[-1].removesuffix(".jsonl")))
            time.sleep(painel.demora_s)
            if achada is None:
                return self._responder(400, b'{"erro": "COLETA_INEXISTENTE"}')
            return self._responder(200, achada[1], cortar=painel.cortar_em)

        def _responder(self, status: int, corpo: bytes, cortar: int | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo[:cortar])

        def version_string(self) -> str:
            return painel.servidor

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

    class Servidor(ThreadingHTTPServer):
        def handle_error(self, request: Any, client_address: Any) -> None:
            """Quem parou de ler no meio fecha a conexão: não é erro do teste."""

    servidor = Servidor(("127.0.0.1", 0), Pedido)
    servidor.daemon_threads = True
    painel.porta = servidor.server_address[1]
    painel.publicar_endereco()
    linha = threading.Thread(target=servidor.serve_forever, args=(0.05,), daemon=True)
    linha.start()
    try:
        yield painel
    finally:
        servidor.shutdown()
        servidor.server_close()
        linha.join(5)
