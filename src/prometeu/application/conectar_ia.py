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
No pacote da Microsoft Store, ``<python>`` é o alias, que continua valendo depois de atualizar.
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

from prometeu.application.integracao import (
    CONFIG_DO_CLAUDE,
    Sistema,
    detectar,
    pasta_appdata,
)
from prometeu.application.loja import area_privada, caminho_do_alias, familia_do_pacote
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


def comando_mcp(
    vault: Path, python: str | None = None, *, ambiente: Mapping[str, str] | None = None
) -> list[str]:
    """O comando que o cliente roda: este Python (``python.exe`` no lugar do ``pythonw.exe``).

    O ``-P`` deixa fora do ``sys.path`` a pasta atual, que é a do projeto aberto no cliente.
    """
    exe = Path(python or sys.executable)
    if python is None and (familia := familia_do_pacote()):
        env = os.environ if ambiente is None else ambiente
        exe = caminho_do_alias(familia, pasta_appdata(Path.home(), env, "Local"))
        if not os.path.lexists(exe):
            raise ConexaoRecusada(
                "O comando do Prometeu está desligado neste Windows. Nas Configurações do Windows,"
                f" procure por “aliases de execução”, ligue {exe.name} e tente de novo."
            )
    elif exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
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


def _desviado(arquivos: Sequence[Path | None], casa: Path, ambiente: Mapping[str, str]) -> bool:
    """Se o Windows guardou ``arquivos`` na área privada do pacote da loja, onde só ele os vê.

    As cópias desviadas são apagadas: com elas, o próprio Prometeu leria que está conectado.
    """
    familia = familia_do_pacote()
    if familia is None:
        return False
    privada = area_privada(familia, pasta_appdata(casa, ambiente, "Local"))
    desviado = False
    for nome in ("Roaming", "Local"):
        base = pasta_appdata(casa, ambiente, nome)
        for arquivo in arquivos:
            if arquivo is None or not arquivo.is_relative_to(base):
                continue
            copia = privada / nome / arquivo.relative_to(base)
            if copia.is_file():
                copia.unlink()
                desviado = True
    return desviado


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


_MCP_YAML: Final = re.compile(r"mcp_servers:[ \t]*(?:#.*)?")
_MCP_YAML_VAZIO: Final = re.compile(r"(?m)^mcp_servers:[ \t]*(?:\{[ \t]*\}|null|~)[ \t]*(?=#|$)")
_MCP_YAML_OUTRO: Final = re.compile(r"(?m)^([\"']?)mcp_servers\1[ \t]*:")
_CHAVE_YAML: Final = re.compile(r"""[ ]*(["']?)([\w.$/@][\w.$/@ -]*?)\1[ ]*:(?:[ ]+(.*))?""")


@dataclass(frozen=True, slots=True)
class _ServidoresYaml:
    """Onde está o bloco ``mcp_servers``, em índices de linha (``fim`` fica fora)."""

    inicio: int
    fim: int
    recuo: int
    entradas: tuple[int, ...]  # linhas ``prometeu:``; mais de uma é arquivo inválido


def _recuo(linha: str) -> int | None:
    """Espaços antes do texto; ``None`` para linha vazia ou só de comentário."""
    texto = linha.lstrip(" ")
    return None if not texto.strip() or texto.startswith("#") else len(linha) - len(texto)


def _chave(linha: str) -> tuple[str, str] | None:
    """Nome e valor de ``chave: valor``, com valor ``""`` se só há comentário; senão ``None``."""
    achado = _CHAVE_YAML.fullmatch(linha.rstrip())
    if achado is None:
        return None
    valor = (achado[3] or "").strip()
    return achado[2], "" if valor.startswith("#") else valor


def _comeca_com_chaves(linhas: Sequence[str]) -> bool:
    return next((ln for ln in linhas if _recuo(ln) is not None), "").lstrip().startswith("{")


def _fim_do_bloco(linhas: Sequence[str], inicio: int, recuo: int) -> int:
    """Primeira linha desde ``inicio`` que não está dentro de uma chave com esse recuo."""
    return next(
        (
            i
            for i in range(inicio, len(linhas))
            if (r := _recuo(linhas[i])) is not None and r <= recuo
        ),
        len(linhas),
    )


def _servidores_yaml(linhas: Sequence[str]) -> _ServidoresYaml | None:
    inicio = next((i for i, linha in enumerate(linhas) if _MCP_YAML.fullmatch(linha)), None)
    if inicio is None:
        return None
    fim = _fim_do_bloco(linhas, inicio + 1, 0)
    recuo = next((r for i in range(inicio + 1, fim) if (r := _recuo(linhas[i])) is not None), 2)
    entradas = tuple(
        i
        for i in range(inicio + 1, fim)
        if _recuo(linhas[i]) == recuo and (_chave(linhas[i]) or ("",))[0] == NOME_SERVIDOR
    )
    return _ServidoresYaml(inicio, fim, recuo, entradas)


def _yaml_conectado(texto: str | None) -> bool:
    servidores = _servidores_yaml((texto or "").split("\n"))
    return servidores is not None and bool(servidores.entradas)


def _trocar_comando_yaml(
    linhas: Sequence[str], servidores: _ServidoresYaml, novos: Mapping[str, str]
) -> list[str] | None:
    """Troca só os valores de ``novos`` na entrada ``prometeu``; o resto das linhas fica igual.

    ``None`` se a entrada não está no formato de uma chave por linha: sem um leitor de YAML, mexer
    nela poderia deixar o arquivo inválido.
    """
    entrada, recuo = servidores.entradas[0], servidores.recuo
    if len(servidores.entradas) > 1 or _chave(linhas[entrada]) != (NOME_SERVIDOR, ""):
        return None
    fim = _fim_do_bloco(linhas, entrada + 1, recuo)
    if fim < len(linhas) and linhas[fim].rstrip() not in ("---", "..."):
        # o que vem depois é outra chave, e não o fecho de uma lista aberta na entrada
        if _recuo(linhas[fim]) not in (0, recuo) or _chave(linhas[fim]) is None:
            return None
    recuos = [r for i in range(entrada + 1, fim) if (r := _recuo(linhas[i])) is not None]
    filho = recuos[0] if recuos else recuo + 2

    trechos: dict[str, tuple[int, int]] = {}  # chave de ``novos`` → linhas que ela ocupa
    atual: str | None = None
    for i in range(entrada + 1, fim):
        r = _recuo(linhas[i])
        if r is None:
            continue
        if r < filho:
            return None
        item = r == filho and re.match(r" *-(?: |$)", linhas[i]) is not None
        if r == filho and not item:
            chave = _chave(linhas[i])
            if chave is None or chave[0] in trechos:
                return None
            atual = chave[0] if chave[0] in novos else None
            if atual is not None:
                trechos[atual] = (i, i + 1)
        elif atual is not None:  # continuação do valor: lista com hífens ou texto quebrado
            trechos[atual] = (trechos[atual][0], i + 1)

    saida = list(linhas)
    pre = " " * filho
    faltam = [f"{pre}{nome}: {valor}" for nome, valor in novos.items() if nome not in trechos]
    depois_de = max((ate for _, ate in trechos.values()), default=entrada + 1)
    saida[depois_de:depois_de] = faltam
    for nome, (de, ate) in sorted(trechos.items(), key=lambda t: t[1], reverse=True):
        saida[de:ate] = [f"{pre}{nome}: {novos[nome]}"]
    return saida


def _yaml_com_prometeu(texto: str | None, comando: Sequence[str], arquivo: Path) -> str:
    """Cria a entrada ``prometeu`` em ``mcp_servers`` ou troca o comando da que já existe."""
    atual = _MCP_YAML_VAZIO.sub("mcp_servers:", texto or "", count=1)
    if "\t" in atual:
        raise ConexaoRecusada(f"{arquivo} usa tabulação; para não quebrá-lo, edite-o à mão.")
    novos = {
        "command": json.dumps(comando[0], ensure_ascii=False),
        "args": json.dumps(list(comando[1:]), ensure_ascii=False),
    }
    em_linha = ConexaoRecusada(
        f"`mcp_servers` em {arquivo} não tem uma chave por linha; edite-o à mão."
    )
    linhas = atual.split("\n")
    servidores = _servidores_yaml(linhas)
    if servidores is None:
        if _MCP_YAML_OUTRO.search(atual) or _comeca_com_chaves(linhas):
            raise em_linha
        separador = "" if not atual or atual.endswith("\n") else "\n"
        bloco = "".join(f"    {nome}: {valor}\n" for nome, valor in novos.items())
        return f"{atual}{separador}mcp_servers:\n  prometeu:\n{bloco}"
    if servidores.entradas:
        trocadas = _trocar_comando_yaml(linhas, servidores, novos)
        if trocadas is None:
            raise ConexaoRecusada(
                f"Não deu para trocar o comando do Prometeu em {arquivo} com segurança; nada foi"
                f" alterado. Ponha à mão, na entrada `prometeu`: command: {novos['command']} e"
                f" args: {novos['args']}"
            )
        return "\n".join(trocadas)
    corpo = linhas[servidores.inicio + 1 : servidores.fim]
    if _comeca_com_chaves(corpo):
        raise em_linha
    pre = " " * servidores.recuo
    entrada = [f"{pre}prometeu:", *(f"{pre}  {nome}: {valor}" for nome, valor in novos.items())]
    return "\n".join([*linhas[: servidores.inicio + 1], *entrada, *linhas[servidores.inicio + 1 :]])


# --- clientes -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Ambiente:
    sistemas: Mapping[str, Sistema]
    casa: Path
    which: Callable[[str], str | None]
    executar: Executar
    agora: Callable[[], datetime]
    variaveis: Mapping[str, str]


def _arquivo_desktop(sistema: Sistema) -> Path | None:
    if not sistema.evidencia:
        return None
    return Path(sistema.evidencia) / CONFIG_DO_CLAUDE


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
    variaveis = os.environ if ambiente is None else ambiente
    return _Ambiente(sistemas, casa, which, executar, agora, variaveis)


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
    comando = comando_mcp(vault, python, ambiente=amb.variaveis)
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
            backup = _gravar(arquivo, texto, agora=amb.agora)
            desviado = _desviado((arquivo, backup), amb.casa, amb.variaveis)
        except OSError as erro:
            raise ConexaoRecusada(f"Não foi possível gravar {arquivo}: {erro.strerror}.") from None
        if desviado:
            raise ConexaoRecusada(
                f"O Windows guardou a configuração onde o {s.nome} não enxerga, e ela foi desfeita."
                f" Ponha à mão em {arquivo}, na entrada `prometeu` dos servidores MCP:"
                f" command: {json.dumps(comando[0], ensure_ascii=False)} e"
                f" args: {json.dumps(comando[1:], ensure_ascii=False)}"
            )
    estado = _estado(amb, cid)
    if not estado.conectado:
        raise ConexaoRecusada(f"{s.nome} não mostra o Prometeu depois da conexão; confira à mão.")
    return estado
