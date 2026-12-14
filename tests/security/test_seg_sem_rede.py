"""Testes de segurança T14: nenhum acesso à rede.

Dois mecanismos, porque ``monkeypatch`` de ``socket`` só vale no processo de teste:

- ``sem_rede()``: no processo do teste, troca ``socket.socket.connect``/``connect_ex``,
  ``socket.create_connection`` e ``socket.getaddrinfo`` por erro e **registra** cada tentativa
  (o código testado pode engolir o ``OSError``; a lista de tentativas não mente). Só o literal
  ``127.0.0.1`` pode ser liberado (``localhost`` e ``::1`` ficam bloqueados).
- ``ambiente_sem_rede()``: para subprocessos (indexador, MCP), um ``sitecustomize.py`` num
  diretório temporário, posto no ``PYTHONPATH`` do filho, faz o mesmo **dentro do filho** e
  anota as tentativas num arquivo que o teste confere.

O teste de navegador (nenhuma requisição fora de 127.0.0.1 no front) não é do pytest: é o
Playwright de ``web/frontend/e2e/rede_externa.spec.ts`` (gate I, tarefa I12).
"""

import os
import socket
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from seg_apoio import (
    conversar_mcp,
    encerrar,
    escrever_nota_usuario,
    linhas_jsonrpc_restantes,
    requisitar,
    servidor_web,
    vault_sintetico,
)
from tests.support.docx import paragraph, write_docx
from tests.support.epub import EpubChapter, write_epub
from tests.support.pdf import TextLine, write_pdf

from prometeu.application.ingest import IngestPipeline
from prometeu.document.contracts import ConversionLimits
from prometeu.document.ingest import IngestRequest, IngestStatus

_LOOPBACK = "127.0.0.1"
_NOTA_COM_URLS = (
    "# Com URLs\n\nVeja http://exemplo.invalid/pagina e [site](https://exemplo.invalid/x).\n"
)


@contextmanager
def sem_rede(*, permitir_loopback: bool = False) -> Iterator[list[str]]:
    """Bloqueia a rede no processo atual; devolve a lista de tentativas bloqueadas."""
    tentativas: list[str] = []
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_create_connection = socket.create_connection
    original_getaddrinfo = socket.getaddrinfo

    def liberado(host: object) -> bool:
        return permitir_loopback and host == _LOOPBACK

    def bloquear(operacao: str, destino: object) -> None:
        tentativas.append(f"{operacao} {destino!r}")
        raise OSError("Acesso à rede bloqueado pelo teste de segurança (T14)")

    def connect(self: socket.socket, address: object) -> None:
        if isinstance(address, tuple) and not liberado(address[0]):
            bloquear("connect", address)
        return original_connect(self, address)

    def connect_ex(self: socket.socket, address: object) -> int:
        if isinstance(address, tuple) and not liberado(address[0]):
            bloquear("connect_ex", address)
        return original_connect_ex(self, address)

    def create_connection(address: tuple[str, int], *args: object, **kwargs: object) -> object:
        if not liberado(address[0]):
            bloquear("create_connection", address)
        return original_create_connection(address, *args, **kwargs)

    def getaddrinfo(host: object, *args: object, **kwargs: object) -> object:
        if not liberado(host):
            bloquear("getaddrinfo", host)
        return original_getaddrinfo(host, *args, **kwargs)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.create_connection = create_connection
    socket.getaddrinfo = getaddrinfo
    try:
        yield tentativas
    finally:
        socket.socket.connect = original_connect
        socket.socket.connect_ex = original_connect_ex
        socket.create_connection = original_create_connection
        socket.getaddrinfo = original_getaddrinfo


_SITECUSTOMIZE = """\
import os
import socket

_LOG = os.environ["PROMETEU_TESTE_REDE_LOG"]
_LOOPBACK = os.environ.get("PROMETEU_TESTE_REDE_LOOPBACK") == "1"
_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex
_original_create_connection = socket.create_connection
_original_getaddrinfo = socket.getaddrinfo


def _liberado(host):
    return _LOOPBACK and host == "127.0.0.1"


def _bloquear(operacao, destino):
    with open(_LOG, "a", encoding="utf-8") as arquivo:
        arquivo.write(f"{operacao} {destino!r}\\n")
    raise OSError("Acesso à rede bloqueado pelo teste de segurança (T14)")


def _connect(self, address):
    if isinstance(address, tuple) and not _liberado(address[0]):
        _bloquear("connect", address)
    return _original_connect(self, address)


def _connect_ex(self, address):
    if isinstance(address, tuple) and not _liberado(address[0]):
        _bloquear("connect_ex", address)
    return _original_connect_ex(self, address)


def _create_connection(address, *args, **kwargs):
    if not _liberado(address[0]):
        _bloquear("create_connection", address)
    return _original_create_connection(address, *args, **kwargs)


def _getaddrinfo(host, *args, **kwargs):
    if not _liberado(host):
        _bloquear("getaddrinfo", host)
    return _original_getaddrinfo(host, *args, **kwargs)


socket.socket.connect = _connect
socket.socket.connect_ex = _connect_ex
socket.create_connection = _create_connection
socket.getaddrinfo = _getaddrinfo
"""


def ambiente_sem_rede(
    pasta: Path, *, permitir_loopback: bool = False
) -> tuple[dict[str, str], Path]:
    """Ambiente de subprocesso com a rede bloqueada **no filho**; devolve (env, log).

    ``permitir_loopback`` libera só o literal ``127.0.0.1``. O MCP precisa dele no Windows:
    o ``asyncio`` cria o ``socketpair`` do laço de eventos por uma conexão em 127.0.0.1.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "sitecustomize.py").write_text(_SITECUSTOMIZE, encoding="utf-8", newline="\n")
    log = pasta / "tentativas_rede.log"
    log.write_text("", encoding="utf-8")
    ambiente = dict(os.environ)
    anterior = ambiente.get("PYTHONPATH")
    ambiente["PYTHONPATH"] = str(pasta) + (os.pathsep + anterior if anterior else "")
    ambiente["PROMETEU_TESTE_REDE_LOG"] = str(log)
    ambiente["PROMETEU_TESTE_REDE_LOOPBACK"] = "1" if permitir_loopback else "0"
    ambiente["PYTHONUTF8"] = "1"
    return ambiente, log


class TestFixtureSemRede:
    """A própria fixture bloqueia o que diz bloquear (já vale hoje)."""

    def test_bloqueia_destino_externo_e_registra_cada_tentativa(self) -> None:
        original = socket.create_connection
        with sem_rede() as tentativas:
            with pytest.raises(OSError):
                socket.create_connection(("192.0.2.1", 9), timeout=1)
            with pytest.raises(OSError):
                socket.getaddrinfo("exemplo.invalid", 80)
            with pytest.raises(OSError):
                socket.socket(socket.AF_INET).connect(("192.0.2.1", 9))
        assert len(tentativas) == 3
        assert socket.create_connection is original  # restaurada

    def test_sem_loopback_ate_127_0_0_1_e_bloqueado(self) -> None:
        with sem_rede() as tentativas, pytest.raises(OSError):
            socket.create_connection((_LOOPBACK, 9), timeout=1)
        assert tentativas == ["create_connection ('127.0.0.1', 9)"]

    def test_libera_somente_o_literal_127_0_0_1(self) -> None:
        with socket.socket(socket.AF_INET) as escuta:
            escuta.bind((_LOOPBACK, 0))
            escuta.listen(1)
            porta = escuta.getsockname()[1]
            with sem_rede(permitir_loopback=True) as tentativas:
                socket.create_connection((_LOOPBACK, porta), timeout=2).close()
                for host in ("localhost", "::1", "0.0.0.0"):
                    with pytest.raises(OSError):
                        socket.create_connection((host, porta), timeout=1)
                with pytest.raises(OSError):
                    socket.socket(socket.AF_INET).connect(("::1", porta))
            assert len(tentativas) == 4
            assert not any(_LOOPBACK in t for t in tentativas)


class TestHarnessSubprocesso:
    """O ``sitecustomize`` bloqueia e registra **dentro do filho** (já vale hoje)."""

    _SCRIPT = textwrap.dedent(
        """\
        import socket
        saidas = []
        for chamada in (
            lambda: socket.create_connection(("192.0.2.1", 9), timeout=1),
            lambda: socket.getaddrinfo("exemplo.invalid", 80),
            lambda: socket.socket().connect(("192.0.2.1", 9)),
        ):
            try:
                chamada()
                saidas.append("conectou")
            except OSError:
                saidas.append("bloqueado")
        print(",".join(saidas))
        """
    )

    def test_filho_nao_conecta_e_o_log_registra_as_tentativas(self, tmp_path: Path) -> None:
        ambiente, log = ambiente_sem_rede(tmp_path / "rede")
        resultado = subprocess.run(
            [sys.executable, "-c", self._SCRIPT],
            env=ambiente,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert resultado.stdout.strip() == "bloqueado,bloqueado,bloqueado"
        assert len(log.read_text(encoding="utf-8").splitlines()) == 3

    def test_filho_so_alcanca_127_0_0_1_quando_liberado(self, tmp_path: Path) -> None:
        script = textwrap.dedent(
            """\
            import socket, sys
            porta = int(sys.argv[1])
            socket.create_connection(("127.0.0.1", porta), timeout=2).close()
            try:
                socket.create_connection(("localhost", porta), timeout=2)
            except OSError:
                print("ok")
            """
        )
        ambiente, log = ambiente_sem_rede(tmp_path / "rede", permitir_loopback=True)
        with socket.socket(socket.AF_INET) as escuta:
            escuta.bind((_LOOPBACK, 0))
            escuta.listen(1)
            resultado = subprocess.run(
                [sys.executable, "-c", script, str(escuta.getsockname()[1])],
                env=ambiente,
                capture_output=True,
                text=True,
                timeout=30,
            )
        assert resultado.stdout.strip() == "ok"
        assert len(log.read_text(encoding="utf-8").splitlines()) == 1  # só o "localhost"


class TestSemRedeIngestao:
    """Ingestão não acessa a rede (já vale hoje).

    ``sem_rede()`` cobre o processo do teste; o worker supervisionado é um filho do qual
    o código de ingestão não abre sockets (o worker não tem nenhum módulo de rede).
    """

    def test_ingestao_pdf_local_sem_rede(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        pdf = write_pdf(
            tmp_path / "doc.pdf",
            [[TextLine("Capítulo 1", 72, 770, 20, bold=True), TextLine("Texto.", 72, 730)]],
            {"Title": "Obra"},
        )
        with sem_rede() as tentativas:
            resultado = IngestPipeline().run(IngestRequest((pdf,), vault))
        assert resultado.files[0].status is IngestStatus.INGESTED
        assert tentativas == []

    def test_ingestao_epub_local_sem_rede(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        epub = tmp_path / "livro.epub"
        write_epub(epub, (EpubChapter("c1.xhtml", "<p>Texto.</p>"),))
        with sem_rede() as tentativas:
            resultado = IngestPipeline().run(IngestRequest((epub,), vault, ConversionLimits()))
        assert resultado.files[0].status is IngestStatus.INGESTED
        assert tentativas == []

    def test_ingestao_docx_local_sem_rede(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        docx = tmp_path / "doc.docx"
        write_docx(docx, paragraph("Texto."))
        with sem_rede() as tentativas:
            resultado = IngestPipeline().run(IngestRequest((docx,), vault))
        assert resultado.files[0].status is IngestStatus.INGESTED
        assert tentativas == []


class TestSemRedeURLsEmDocumentos:
    """URLs encontradas em documentos nunca são acessadas."""

    def test_urls_em_documento_nao_sao_acessadas_durante_ingestao(self, tmp_path: Path) -> None:
        vault = tmp_path / "vault"
        vault.mkdir()
        epub = tmp_path / "com_url.epub"
        write_epub(
            epub,
            (
                EpubChapter(
                    "c1.xhtml",
                    '<p>Veja <a href="http://exemplo.invalid/pagina">link</a> e '
                    "https://exemplo.invalid/solta.</p>",
                ),
            ),
        )
        with sem_rede() as tentativas:
            resultado = IngestPipeline().run(IngestRequest((epub,), vault))
        assert resultado.files[0].status is IngestStatus.INGESTED
        assert tentativas == []

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas não acessam URLs do índice")
    def test_urls_no_indice_nao_sao_acessadas_durante_consulta(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.graph.indexer import indexar_vault

        from prometeu.graph.modelo import TipoNo

        vault = vault_sintetico(tmp_path)
        escrever_nota_usuario(vault, "Com URLs.md", _NOTA_COM_URLS)
        with sem_rede() as tentativas:
            indexar_vault(vault)
            consultas = ConsultasSQLite(vault / ".prometeu" / "indice.sqlite")
            urls = consultas.listar_entidades(TipoNo("url"), limite=10)
            encontrados = consultas.buscar("exemplo", limite=10)
        assert len(urls.itens) == 2  # as duas URLs viraram nós, e só isso
        assert isinstance(encontrados.itens, tuple)
        assert tentativas == []


class TestSemRedeIndexador:
    """Indexador (gate G): nenhuma tentativa de rede, medida **no filho**."""

    _SCRIPT = textwrap.dedent(
        """\
        import sys
        from pathlib import Path
        from prometeu.graph.indexer import indexar_vault

        indexar_vault(Path(sys.argv[1]))
        """
    )

    @pytest.mark.xfail(strict=True, reason="gate G: G10 indexador sem rede (subprocesso)")
    def test_indexador_varre_vault_com_urls_sem_tentar_rede(self, tmp_path: Path) -> None:
        vault = vault_sintetico(tmp_path)
        escrever_nota_usuario(vault, "Com URLs.md", _NOTA_COM_URLS)
        ambiente, log = ambiente_sem_rede(tmp_path / "rede")

        resultado = subprocess.run(
            [sys.executable, "-c", self._SCRIPT, str(vault)],
            env=ambiente,
            capture_output=True,
            timeout=60,
        )

        assert resultado.returncode == 0
        assert (vault / ".prometeu" / "indice.sqlite").is_file()
        assert log.read_text(encoding="utf-8") == ""


class TestSemRedeConsultas:
    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas sem rede")
    def test_consultas_sem_rede(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from seg_apoio import semear_grafo

        db = tmp_path / "indice.sqlite"
        semear_grafo(db, nos=20)
        consultas = ConsultasSQLite(db)
        with sem_rede() as tentativas:
            resultado = consultas.buscar("Documento", limite=10)
        assert 0 < len(resultado.itens) <= 10
        assert tentativas == []


class TestSemRedeMCP:
    """MCP (gate H): o servidor stdio fala só por stdin/stdout; nenhuma tentativa de rede."""

    @pytest.mark.xfail(strict=True, reason="gate H: H2 MCP stdio sem rede (subprocesso)")
    def test_mcp_servidor_stdio_nao_tenta_rede(self, tmp_path: Path) -> None:
        vault = vault_sintetico(tmp_path)
        escrever_nota_usuario(vault, "Com URLs.md", _NOTA_COM_URLS)
        ambiente, log = ambiente_sem_rede(tmp_path / "rede", permitir_loopback=True)
        proc = subprocess.Popen(
            [sys.executable, "-m", "prometeu", "mcp", "serve", "--vault", str(vault)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=ambiente,
        )
        try:
            respostas = conversar_mcp(
                proc,
                [
                    ("tools/list", {}),
                    ("tools/call", {"name": "buscar", "arguments": {"consulta": "exemplo"}}),
                ],
            )
            assert all("error" not in resposta for resposta in respostas)
            assert proc.stdin is not None
            proc.stdin.close()
            linhas_jsonrpc_restantes(proc)
        finally:
            encerrar(proc)
        assert log.read_text(encoding="utf-8") == ""


class TestSemRedeWeb:
    """Web (gate I): o servidor só liga em 127.0.0.1 e atende o cliente local sem outra rede."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 web só 127.0.0.1, sem outra rede")
    def test_web_so_loopback_e_sem_tentativas_externas(self, tmp_path: Path) -> None:
        with sem_rede(permitir_loopback=True) as tentativas:
            with servidor_web(tmp_path, indexar=True) as servidor:
                assert servidor.host == _LOOPBACK
                resposta = requisitar(servidor, "GET", "/api/config")
                estatico = requisitar(servidor, "GET", "/", token=False)
        assert resposta.status == 200
        assert estatico.status == 200
        assert tentativas == []  # nenhuma conexão além de 127.0.0.1, nem DNS
