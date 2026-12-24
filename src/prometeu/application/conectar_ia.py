"""Conectar com IA em um clique (gate J, J9): registra o MCP do Prometeu nos clientes.

Antes, ``prometeu integrar`` só imprimia o comando para o usuário colar. Aqui, a pedido do
Gabriel, o próprio Prometeu grava a configuração, **sempre depois de um clique** na interface
(``POST /api/integracoes/<cliente>``) e só nos lugares fixos de cada cliente conhecido:

========== ============================================ ==========================================
Cliente    Com o programa no ``PATH``                   Sem ele (só a pasta de configuração)
========== ============================================ ==========================================
claude-code ``claude mcp add --scope user prometeu``    ``~/.claude.json`` (chave ``mcpServers``)
claude-desktop —                                        ``claude_desktop_config.json``
codex      ``codex mcp add prometeu``                   ``~/.codex/config.toml``
hermes     —                                            ``~/.hermes/config.yaml``
========== ============================================ ==========================================

Regras: nenhum caminho vem da interface (a lista é fechada); antes de mudar um arquivo, ele é
copiado para ``<arquivo>.prometeu-<data>.bak``; a escrita é atômica (temporário ao lado +
``os.replace``); arquivo que é link simbólico, inválido ou grande demais é recusado sem tocar
em nada; só a entrada ``prometeu`` é criada ou atualizada, o resto do arquivo fica como estava.
O servidor MCP registrado é o deste Python: ``<python> -P -m prometeu mcp serve --vault <vault>``.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Final

from prometeu.application.integracao import Sistema, detectar
from prometeu.application.processo import SEM_JANELA

__all__ = [
    "CLIENTES",
    "ConexaoRecusada",
    "EstadoCliente",
    "comando_mcp",
    "conectar",
    "estados",
]

NOME_SERVIDOR: Final = "prometeu"
CLIENTES: Final = ("claude-code", "claude-desktop", "codex", "hermes")
_MAX_CONFIG_BYTES: Final = 4 * 1024 * 1024
_PRAZO_CLI_S: Final = 30.0

Executar = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


class ConexaoRecusada(Exception):
    """A conexão não foi feita; a mensagem diz por quê e o que fazer (nada foi alterado)."""


@dataclass(frozen=True, slots=True)
class EstadoCliente:
    id: str
    nome: str
    encontrado: bool
    conectado: bool
    pode_conectar: bool
    detalhe: str


def _executar_padrao(argumentos: Sequence[str]) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(  # noqa: S603  (lista fechada de programas, sem shell)
        list(argumentos),
        capture_output=True,
        text=True,
        timeout=_PRAZO_CLI_S,
        check=False,
        stdin=subprocess.DEVNULL,
        creationflags=SEM_JANELA,
    )


def comando_mcp(vault: Path, python: str | None = None) -> list[str]:
    """O comando que o cliente roda: este Python (``python.exe`` no lugar do ``pythonw.exe``).

    O ``-P`` deixa fora do ``sys.path`` a pasta atual, que é a do projeto aberto no cliente.
    """
    exe = Path(python or sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
        exe = exe.parent / "python.exe"
    return [str(exe), "-P", "-m", "prometeu", "mcp", "serve", "--vault", str(vault)]


# --- arquivos -----------------------------------------------------------------------------------


def _ler_texto(arquivo: Path) -> str | None:
    """Texto do arquivo, ``None`` se não existe; link, grande demais ou não-UTF-8 é recusado."""
    try:
        if arquivo.is_symlink():
            raise ConexaoRecusada(
                f"{arquivo} é um link simbólico; para não alterar o destino, edite-o à mão."
            )
        if not arquivo.exists():
            return None
        if not arquivo.is_file() or arquivo.stat().st_size > _MAX_CONFIG_BYTES:
            raise ConexaoRecusada(f"{arquivo} não é um arquivo de configuração que dê para ler.")
        return arquivo.read_text("utf-8-sig")
    except UnicodeDecodeError:
        raise ConexaoRecusada(f"{arquivo} não está em UTF-8; nada foi alterado.") from None
    except OSError as erro:
        raise ConexaoRecusada(f"Não foi possível ler {arquivo}: {erro.strerror}.") from None


def _gravar(arquivo: Path, texto: str, *, agora: Callable[[], datetime]) -> Path | None:
    """Backup do original (se houver) e escrita atômica; devolve o caminho do backup."""
    backup = None
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    if arquivo.exists():
        carimbo = agora().strftime("%Y%m%d-%H%M%S")
        backup = arquivo.with_name(f"{arquivo.name}.prometeu-{carimbo}.bak")
        shutil.copy2(arquivo, backup)
    temporario = arquivo.with_name(f".{arquivo.name}.prometeu.tmp")
    try:
        temporario.write_text(texto, "utf-8", newline="")
        os.replace(temporario, arquivo)
    finally:
        temporario.unlink(missing_ok=True)
    return backup


def _entrada_json(comando: Sequence[str]) -> dict[str, Any]:
    return {"type": "stdio", "command": comando[0], "args": list(comando[1:])}


def _json_conectado(texto: str | None) -> bool:
    if not texto:
        return False
    try:
        dados = json.loads(texto)
    except ValueError:
        return False
    servidores = dados.get("mcpServers") if isinstance(dados, dict) else None
    return isinstance(servidores, dict) and NOME_SERVIDOR in servidores


def _json_com_prometeu(texto: str | None, comando: Sequence[str], arquivo: Path) -> str:
    try:
        dados = {} if not texto or not texto.strip() else json.loads(texto)
    except ValueError:
        raise ConexaoRecusada(f"{arquivo} não é JSON válido; nada foi alterado.") from None
    if not isinstance(dados, dict):
        raise ConexaoRecusada(f"{arquivo} não tem um objeto JSON na raiz; nada foi alterado.")
    servidores = dados.setdefault("mcpServers", {})
    if not isinstance(servidores, dict):
        raise ConexaoRecusada(f"`mcpServers` em {arquivo} não é um objeto; nada foi alterado.")
    servidores[NOME_SERVIDOR] = _entrada_json(comando)
    return json.dumps(dados, ensure_ascii=False, indent=2) + "\n"


_TABELA_TOML: Final = re.compile(r"(?m)^\[mcp_servers\.prometeu\][^\n]*\n(?:(?!\[)[^\n]*\n?)*")


def _toml_conectado(texto: str | None) -> bool:
    if not texto:
        return False
    try:
        dados = tomllib.loads(texto)
    except tomllib.TOMLDecodeError:
        return False
    servidores = dados.get("mcp_servers")
    return isinstance(servidores, dict) and NOME_SERVIDOR in servidores


def _toml_com_prometeu(texto: str | None, comando: Sequence[str], arquivo: Path) -> str:
    atual = texto or ""
    if atual:
        try:
            tomllib.loads(atual)
        except tomllib.TOMLDecodeError:
            raise ConexaoRecusada(f"{arquivo} não é TOML válido; nada foi alterado.") from None
    # JSON de strings e listas de strings é TOML válido (mesmas regras de escape).
    bloco = (
        "[mcp_servers.prometeu]\n"
        f"command = {json.dumps(comando[0], ensure_ascii=False)}\n"
        f"args = {json.dumps(list(comando[1:]), ensure_ascii=False)}\n"
    )
    if _TABELA_TOML.search(atual):
        novo = _TABELA_TOML.sub(lambda _m: bloco, atual, count=1)
    else:
        separador = (
            ""
            if not atual or atual.endswith("\n\n")
            else ("\n" if atual.endswith("\n") else "\n\n")
        )
        novo = atual + separador + bloco
    if not _toml_conectado(novo):  # conferência: o resultado continua TOML e tem a entrada
        raise ConexaoRecusada(f"Não deu para atualizar {arquivo} com segurança; nada foi alterado.")
    return novo


_MCP_YAML: Final = re.compile(r"(?m)^mcp_servers:[ \t]*(?:#.*)?$")


def _yaml_conectado(texto: str | None) -> bool:
    if not texto or not _MCP_YAML.search(texto):
        return False
    depois = texto[_MCP_YAML.search(texto).end() :]  # type: ignore[union-attr]
    for linha in depois.splitlines()[1:]:
        if linha.strip() and not linha[:1].isspace():
            break  # outra chave de primeiro nível: acabou mcp_servers
        if re.match(r"^\s+prometeu:\s*(#.*)?$", linha):
            return True
    return False


def _yaml_com_prometeu(texto: str | None, comando: Sequence[str], arquivo: Path) -> str:
    """Acrescenta a entrada ``prometeu`` em ``mcp_servers`` (estilo de fluxo, válido em YAML)."""
    atual = texto or ""
    if _yaml_conectado(atual):
        return atual
    if "\t" in atual:
        raise ConexaoRecusada(f"{arquivo} usa tabulação; para não quebrá-lo, edite-o à mão.")
    args = json.dumps(list(comando[1:]), ensure_ascii=False)
    achado = _MCP_YAML.search(atual)
    if achado is None:
        separador = "" if not atual or atual.endswith("\n") else "\n"
        bloco = (
            "mcp_servers:\n  prometeu:\n"
            f"    command: {json.dumps(comando[0], ensure_ascii=False)}\n    args: {args}\n"
        )
        return atual + separador + bloco
    resto = atual[achado.end() :]
    linhas = resto.split("\n")
    recuo = next(
        (len(ln) - len(ln.lstrip(" ")) for ln in linhas[1:] if ln.strip() and ln[:1] == " "), 2
    )
    if resto.strip().startswith("{"):
        raise ConexaoRecusada(f"`mcp_servers` em {arquivo} está em uma linha só; edite-o à mão.")
    pre = " " * recuo
    bloco = (
        f"\n{pre}prometeu:\n{pre}  command: {json.dumps(comando[0], ensure_ascii=False)}\n"
        f"{pre}  args: {args}"
    )
    return atual[: achado.end()] + bloco + resto


# --- clientes -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Ambiente:
    sistemas: Mapping[str, Sistema]
    casa: Path
    which: Callable[[str], str | None]
    executar: Executar
    agora: Callable[[], datetime]


def _arquivo_desktop(sistema: Sistema) -> Path | None:
    if not sistema.evidencia:
        return None
    return Path(sistema.evidencia) / "claude_desktop_config.json"


def _cli(amb: _Ambiente, programa: str) -> str | None:
    return amb.which(programa)


def _estado(amb: _Ambiente, cid: str) -> EstadoCliente:
    s = amb.sistemas[cid]
    try:
        if cid == "claude-code":
            cli = _cli(amb, "claude")
            if cli:
                feito = amb.executar([cli, "mcp", "get", NOME_SERVIDOR])
                return EstadoCliente(cid, s.nome, True, feito.returncode == 0, True, "claude CLI")
            arquivo = amb.casa / ".claude.json"
            conectado = _json_conectado(_ler_texto(arquivo))
            return EstadoCliente(cid, s.nome, s.encontrado, conectado, s.encontrado, str(arquivo))
        if cid == "claude-desktop":
            desktop = _arquivo_desktop(s)
            if desktop is None:
                return EstadoCliente(cid, s.nome, False, False, False, "não instalado")
            conectado = _json_conectado(_ler_texto(desktop))
            return EstadoCliente(cid, s.nome, True, conectado, True, str(desktop))
        if cid == "codex":
            arquivo = amb.casa / ".codex" / "config.toml"
            conectado = _toml_conectado(_ler_texto(arquivo))
            return EstadoCliente(cid, s.nome, s.encontrado, conectado, s.encontrado, str(arquivo))
        arquivo = amb.casa / ".hermes" / "config.yaml"
        conectado = _yaml_conectado(_ler_texto(arquivo))
        return EstadoCliente(cid, s.nome, s.encontrado, conectado, s.encontrado, str(arquivo))
    except (ConexaoRecusada, subprocess.SubprocessError, OSError) as erro:
        return EstadoCliente(cid, s.nome, s.encontrado, False, False, str(erro))


def _ambiente(
    vault: Path | None,
    home: Path | None,
    which: Callable[[str], str | None],
    executar: Executar,
    agora: Callable[[], datetime],
    plataforma: str,
    ambiente: Mapping[str, str] | None,
) -> _Ambiente:
    casa = Path.home() if home is None else home
    sistemas = {
        s.id: s
        for s in detectar(
            vault=vault, home=casa, plataforma=plataforma, ambiente=ambiente, which=which
        )
    }
    return _Ambiente(sistemas, casa, which, executar, agora)


def estados(
    vault: Path | None = None,
    *,
    home: Path | None = None,
    which: Callable[[str], str | None] = shutil.which,
    executar: Executar = _executar_padrao,
    agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    plataforma: str = sys.platform,
    ambiente: Mapping[str, str] | None = None,
) -> tuple[EstadoCliente, ...]:
    amb = _ambiente(vault, home, which, executar, agora, plataforma, ambiente)
    return tuple(_estado(amb, cid) for cid in CLIENTES)


def _rodar(amb: _Ambiente, argumentos: Sequence[str]) -> None:
    try:
        feito = amb.executar(argumentos)
    except (subprocess.SubprocessError, OSError) as erro:
        raise ConexaoRecusada(
            f"Não foi possível rodar {Path(argumentos[0]).name}: {erro}"
        ) from None
    if feito.returncode != 0:
        detalhe = (feito.stderr or feito.stdout or "").strip().splitlines()[-1:] or [""]
        raise ConexaoRecusada(f"{Path(argumentos[0]).name} recusou: {detalhe[0][:200]}")


def conectar(
    cid: str,
    vault: Path,
    *,
    home: Path | None = None,
    which: Callable[[str], str | None] = shutil.which,
    executar: Executar = _executar_padrao,
    agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    plataforma: str = sys.platform,
    ambiente: Mapping[str, str] | None = None,
    python: str | None = None,
    mcp_instalado: Callable[[], bool] = lambda: find_spec("mcp") is not None,
) -> EstadoCliente:
    """Registra (ou atualiza) o servidor ``prometeu`` no cliente ``cid``.

    Qualquer recusa é ``ConexaoRecusada``, com a mensagem do que fazer; nada fica pela metade.
    """
    if cid not in CLIENTES:
        raise ConexaoRecusada("Cliente desconhecido.")
    if not vault.is_dir():
        raise ConexaoRecusada("A pasta do vault não existe.")
    if not mcp_instalado():
        raise ConexaoRecusada(
            "O suporte MCP não está instalado neste Prometeu; instale o extra `prometeu[mcp]`."
        )
    amb = _ambiente(vault, home, which, executar, agora, plataforma, ambiente)
    comando = comando_mcp(vault, python)
    s = amb.sistemas[cid]
    if cid == "claude-code" and (cli := _cli(amb, "claude")):
        if amb.executar([cli, "mcp", "get", NOME_SERVIDOR]).returncode == 0:
            _rodar(amb, [cli, "mcp", "remove", "--scope", "user", NOME_SERVIDOR])
        _rodar(amb, [cli, "mcp", "add", "--scope", "user", NOME_SERVIDOR, "--", *comando])
    elif cid == "codex" and (cli := _cli(amb, "codex")):
        if _toml_conectado(_ler_texto(amb.casa / ".codex" / "config.toml")):
            _rodar(amb, [cli, "mcp", "remove", NOME_SERVIDOR])
        _rodar(amb, [cli, "mcp", "add", NOME_SERVIDOR, "--", *comando])
    else:
        if not s.encontrado:
            raise ConexaoRecusada(f"{s.nome} não foi encontrado neste computador.")
        if cid == "claude-code":
            arquivo = amb.casa / ".claude.json"
            texto = _json_com_prometeu(_ler_texto(arquivo), comando, arquivo)
        elif cid == "claude-desktop":
            caminho = _arquivo_desktop(s)
            assert caminho is not None
            arquivo = caminho
            texto = _json_com_prometeu(_ler_texto(arquivo), comando, arquivo)
        elif cid == "codex":
            arquivo = amb.casa / ".codex" / "config.toml"
            texto = _toml_com_prometeu(_ler_texto(arquivo), comando, arquivo)
        else:
            arquivo = amb.casa / ".hermes" / "config.yaml"
            texto = _yaml_com_prometeu(_ler_texto(arquivo), comando, arquivo)
        try:
            _gravar(arquivo, texto, agora=amb.agora)
        except OSError as erro:
            raise ConexaoRecusada(f"Não foi possível gravar {arquivo}: {erro.strerror}.") from None
    estado = _estado(amb, cid)
    if not estado.conectado:
        raise ConexaoRecusada(f"{s.nome} não mostra o Prometeu depois da conexão; confira à mão.")
    return estado
