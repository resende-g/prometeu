"""Apoio compartilhado dos testes de segurança (este arquivo não contém testes).

Só stdlib e código que já existe (gate F). Todo módulo futuro (``prometeu.graph``,
``prometeu.mcp``, ``prometeu.web``) é importado **dentro** das funções, para que a coleta
não quebre e os testes xfail falhem depressa pelo ``ModuleNotFoundError``.

Nomes de código futuro usados aqui (a confirmar na tarefa indicada):
``prometeu.graph.store.criar_esquema`` (G9), ``prometeu.graph.indexer.indexar_vault`` (G10),
``prometeu.web.server.ServidorWeb`` com ``porta``, ``vault``, ``iniciar()``, ``parar()``,
``host``, ``porta`` e ``token`` (I5).
"""

import http.client
import json
import queue
import random
import socket
import sqlite3
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prometeu.vault.layout import VaultLayout

CANARIO = "CANARIO_PROMETEU_NAO_VAZA_2026_12_14"
SENTINELA = "x-sentinela-fora-do-vault"

_NOTA_DOCUMENTO = (
    "---\nprometeu: 1\ntipo: documento\nid: {doc_id}\ntitulo: {titulo}\n---\n"
    "# {titulo}\n\n{corpo} ^p-0001\n"
)


def escrever_nota_documento(
    vault: Path, doc_id: str, titulo: str, corpo: str, nome: str | None = None
) -> Path:
    """Nota de documento sintética em ``prometeu/documentos/`` (LF, UTF-8)."""
    destino = vault / "prometeu" / "documentos" / (nome or f"{doc_id}.md")
    destino.parent.mkdir(parents=True, exist_ok=True)
    texto = _NOTA_DOCUMENTO.format(doc_id=doc_id, titulo=titulo, corpo=corpo)
    destino.write_text(texto, encoding="utf-8", newline="\n")
    return destino


def escrever_nota_usuario(vault: Path, nome: str, corpo: str) -> Path:
    destino = vault / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(corpo, encoding="utf-8", newline="\n")
    return destino


def vault_sintetico(tmp_path: Path, *, canario: bool = False) -> Path:
    """Vault com uma nota de documento e uma nota do usuário.

    Com ``canario`` o texto ``CANARIO`` entra no corpo das duas notas (e no título da nota
    de documento), para provar que ele não vaza para logs, diagnósticos nem erros.
    """
    vault = tmp_path / "vault"
    vault.mkdir()
    VaultLayout(vault).ensure()
    marca = CANARIO if canario else "texto comum"
    escrever_nota_documento(
        vault,
        "doc-11111111",
        f"Documento de teste {marca}" if canario else "Documento de teste",
        f"Parágrafo do documento com {marca}, art. 7º da Lei 13.709/2018 e [[Minha nota]].",
    )
    escrever_nota_usuario(
        vault,
        "Minha nota.md",
        f"# Minha nota\n\nTexto do usuário com {marca} e #tag-livre.\n",
    )
    return vault


def semear_grafo(
    db: Path,
    *,
    nos: int,
    arestas_por_no: int = 5,
    titulo_extra: str = "",
    semente: int = 7,
    concentrador: bool = False,
) -> str:
    """Cria um índice com ``nos`` documentos conectados (anel + cordas) e devolve o id central.

    Usa o esquema real (``criar_esquema``) e insere linhas pelas colunas da seção 4.4 da
    arquitetura. Tudo determinístico (semente fixa).
    """
    from prometeu.graph.store import criar_esquema

    criar_esquema(db)
    sorteio = random.Random(semente)
    ids = [f"doc-{i:08x}" for i in range(nos)]
    pares: set[tuple[str, str]] = set()
    for i, origem in enumerate(ids):
        pares.add((origem, ids[(i + 1) % nos]))
        if concentrador and i > 0:  # o nó central liga a todos os outros
            pares.add((ids[0], origem))
        for _ in range(arestas_por_no - 1):
            destino = ids[sorteio.randrange(nos)]
            if destino != origem:
                pares.add((origem, destino))
    with sqlite3.connect(db) as conexao:
        conexao.execute(
            "INSERT INTO arquivos (id, caminho, mtime_ns, tamanho, sha256, origem) "
            "VALUES (1, 'prometeu/documentos/semente.md', 0, 0, ?, 'prometeu')",
            ("0" * 64,),
        )
        conexao.executemany(
            "INSERT INTO nos (id, tipo, titulo, arquivo_id, ancora, atributos) "
            "VALUES (?, 'documento', ?, NULL, NULL, '{}')",
            [(i, f"Documento {i} {titulo_extra}".strip()) for i in ids],
        )
        conexao.executemany(
            "INSERT OR IGNORE INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, "
            "inicio, fim, regra, regra_versao, prometeu_versao) "
            "VALUES (?, ?, 'linka', 1, ?, 0, 1, 'links', 1, '0.0.0-teste')",
            [(o, d, f"{o}#^p-0001") for o, d in sorted(pares)],
        )
        conexao.executemany(
            "INSERT OR IGNORE INTO sinapses (origem, destino, tipo, ocorrencias, documentos) "
            "VALUES (?, ?, 'linka', 1, 1)",
            sorted(pares),
        )
        conexao.execute(
            "INSERT INTO trechos_fts (rowid, texto, titulo) SELECT rid, titulo, titulo FROM nos"
        )
    return ids[0]


def semear_documentos(db: Path, titulos: list[str]) -> list[str]:
    """Índice com um documento por título (texto = título, indexado no FTS); devolve os ids."""
    semear_grafo(db, nos=len(titulos), arestas_por_no=1)
    ids = [f"doc-{i:08x}" for i in range(len(titulos))]
    with sqlite3.connect(db) as conexao:
        conexao.executemany(
            "UPDATE nos SET titulo = ? WHERE id = ?", list(zip(titulos, ids, strict=True))
        )
        conexao.execute("DELETE FROM trechos_fts")
        conexao.execute(
            "INSERT INTO trechos_fts (rowid, texto, titulo) SELECT rid, titulo, titulo FROM nos"
        )
    return ids


TABELAS_DO_INDICE = ("meta", "arquivos", "nos", "arestas", "links", "sinapses", "diagnosticos")
_CONTAGENS = {tabela: f"SELECT COUNT(*) FROM {tabela}" for tabela in TABELAS_DO_INDICE}


def contar_linhas(db: Path, tabelas: tuple[str, ...] = TABELAS_DO_INDICE) -> dict[str, int]:
    """Conta linhas por tabela (lista fechada), com conexão própria só de leitura."""
    contagens: dict[str, int] = {}
    conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        for tabela in tabelas:
            contagens[tabela] = int(conexao.execute(_CONTAGENS[tabela]).fetchone()[0])
    finally:
        conexao.close()
    return contagens


# --- subprocessos --------------------------------------------------------------------------


def encerrar(proc: subprocess.Popen[bytes]) -> None:
    """``terminate`` e, se não sair em 3 s, ``kill``; fecha os pipes."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
    for fluxo in (proc.stdin, proc.stdout, proc.stderr):
        if fluxo is not None:
            try:
                fluxo.close()
            except OSError:
                pass


def ler_linha(proc: subprocess.Popen[bytes], prazo_s: float = 5.0) -> bytes:
    """Lê uma linha do stdout do filho com prazo (nunca espera EOF de servidor vivo)."""
    assert proc.stdout is not None
    fluxo = proc.stdout
    fila: queue.Queue[bytes] = queue.Queue()
    threading.Thread(target=lambda: fila.put(fluxo.readline()), daemon=True).start()
    try:
        return fila.get(timeout=prazo_s)
    except queue.Empty:
        raise AssertionError(f"o processo filho não respondeu em {prazo_s} s") from None


def _enviar_jsonrpc(proc: subprocess.Popen[bytes], mensagem: dict[str, Any]) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(mensagem, separators=(",", ":")).encode("utf-8") + b"\n")
    proc.stdin.flush()


def _esperar_resposta(proc: subprocess.Popen[bytes], id_: int, prazo_s: float) -> dict[str, Any]:
    fim = time.monotonic() + prazo_s
    while True:
        restante = fim - time.monotonic()
        assert restante > 0, f"sem resposta para o id {id_} em {prazo_s} s"
        linha = ler_linha(proc, restante)
        assert linha, "o servidor fechou o stdout (EOF) antes de responder"
        try:
            mensagem = json.loads(linha)
        except ValueError:
            raise AssertionError(f"lixo no stdout (não é JSON): {linha[:60]!r}") from None
        assert isinstance(mensagem, dict) and mensagem.get("jsonrpc") == "2.0", (
            f"lixo no stdout (não é JSON-RPC): {linha[:60]!r}"
        )
        if mensagem.get("id") == id_:
            return mensagem


def conversar_mcp(
    proc: subprocess.Popen[bytes],
    chamadas: list[tuple[str, dict[str, Any]]],
    prazo_s: float = 10.0,
) -> list[dict[str, Any]]:
    """``initialize`` + ``initialized`` + cada chamada (JSON por linha, como no stdio MCP).

    Devolve as respostas (a do ``initialize`` primeiro). Toda linha do stdout que não for
    JSON-RPC 2.0 falha o teste. Nada espera EOF: cada leitura tem prazo.
    """
    inicio = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "teste-seguranca", "version": "1.0"},
        },
    }
    _enviar_jsonrpc(proc, inicio)
    respostas = [_esperar_resposta(proc, 1, prazo_s)]
    _enviar_jsonrpc(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    for numero, (metodo, params) in enumerate(chamadas, start=2):
        _enviar_jsonrpc(proc, {"jsonrpc": "2.0", "id": numero, "method": metodo, "params": params})
        respostas.append(_esperar_resposta(proc, numero, prazo_s))
    return respostas


def linhas_jsonrpc_restantes(proc: subprocess.Popen[bytes], prazo_s: float = 5.0) -> list[bytes]:
    """Fecha o stdin, espera o servidor sair e devolve o que sobrou no stdout (sem lixo)."""
    if proc.stdin is not None:
        proc.stdin.close()
        # `communicate()` chama `stdin.flush()` se `proc.stdin` existir; no POSIX isso levanta
        # "flush of closed file" num stdin já fechado. Sem o atributo, só espera e lê.
        proc.stdin = None
    saida, _ = proc.communicate(timeout=prazo_s)
    restantes = [linha for linha in saida.splitlines() if linha.strip()]
    for linha in restantes:
        mensagem = json.loads(linha)
        assert mensagem.get("jsonrpc") == "2.0", f"lixo no stdout: {linha[:60]!r}"
    return restantes


# --- servidor web (gate I) -----------------------------------------------------------------


@dataclass(frozen=True)
class Resposta:
    status: int
    cabecalhos: dict[str, str]  # nomes em minúsculas
    corpo: bytes

    def json(self) -> Any:
        return json.loads(self.corpo)


def chamar_ferramenta(consultas: Any, nome: str, argumentos: dict[str, Any]) -> tuple[bool, Any]:
    """Chama uma ferramenta MCP em processo; devolve (``isError``, corpo JSON decodificado).

    Nome a confirmar na H3: ``prometeu.mcp.ferramentas.chamar_ferramenta(consultas, nome,
    argumentos)`` devolvendo um resultado com ``isError`` (bool) e ``conteudo`` (o JSON
    compacto em texto, seção 3.5 da arquitetura).
    """
    from prometeu.mcp.ferramentas import chamar_ferramenta as chamar

    resultado = chamar(consultas, nome, argumentos)
    return bool(resultado.isError), json.loads(resultado.conteudo)


@contextmanager
def servidor_web(
    tmp_path: Path,
    *,
    indexar: bool = False,
    canario: bool = False,
    preparar: Callable[[Path], None] | None = None,
    **opcoes: Any,
) -> Iterator[Any]:
    """Sobe ``ServidorWeb`` em porta livre (``porta=0``) sobre um vault sintético.

    ``preparar(vault)`` roda antes de o servidor subir (ex.: semear um índice grande).
    """
    from prometeu.web.server import ServidorWeb

    vault = vault_sintetico(tmp_path, canario=canario)
    if preparar is not None:
        preparar(vault)
    if indexar:
        from prometeu.graph.indexer import indexar_vault

        indexar_vault(vault)
    servidor = ServidorWeb(porta=0, vault=vault, **opcoes)
    servidor.iniciar()
    try:
        yield servidor
    finally:
        servidor.parar()


def requisitar(
    servidor: Any,
    metodo: str,
    caminho: str,
    *,
    token: bool = True,
    cabecalhos: dict[str, str] | None = None,
    corpo: Any = None,
    prazo_s: float = 5.0,
) -> Resposta:
    """Requisição HTTP real contra o servidor (``Host`` é o do próprio ``http.client``)."""
    enviados = dict(cabecalhos or {})
    if token:
        enviados.setdefault("X-Prometeu-Token", servidor.token)
    conexao = http.client.HTTPConnection(servidor.host, servidor.porta, timeout=prazo_s)
    try:
        conexao.request(metodo, caminho, body=corpo, headers=enviados)
        resposta = conexao.getresponse()
        return Resposta(
            resposta.status,
            {nome.lower(): valor for nome, valor in resposta.getheaders()},
            resposta.read(),
        )
    finally:
        conexao.close()


def enviar_bruto(servidor: Any, dados: bytes, *, prazo_s: float = 5.0) -> bytes:
    """Envia bytes crus por um socket e devolve a resposta até o fechamento ou o prazo."""
    with socket.create_connection((servidor.host, servidor.porta), timeout=prazo_s) as sock:
        sock.sendall(dados)
        pedacos: list[bytes] = []
        try:
            while True:
                pedaco = sock.recv(65536)
                if not pedaco:
                    break
                pedacos.append(pedaco)
        except TimeoutError:
            pass
        return b"".join(pedacos)


def status_de(resposta_bruta: bytes) -> int:
    """Código HTTP da primeira linha de uma resposta crua (0 se vazia)."""
    primeira = resposta_bruta.split(b"\r\n", 1)[0].split(b" ")
    return int(primeira[1]) if len(primeira) >= 2 and primeira[1].isdigit() else 0
