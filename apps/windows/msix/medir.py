"""Medições do pacote MSIX, para ``docs/design/msix.md``. Quem chama é ``testar_msix.ps1``, no CI.

O mesmo arquivo roda dos dois lados: no Python de dentro do pacote e num Python comum, de fora.
Comparar as duas respostas mostra o que o Windows desviou. Cada comando imprime uma linha de JSON.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ANTES, DEPOIS = "antes", "depois"


def casos() -> dict[str, Path]:
    """Um arquivo por jeito de gravar. ``preparar`` cria os que já existiam antes do pacote."""
    roaming, local = Path(os.environ["APPDATA"]), Path(os.environ["LOCALAPPDATA"])
    rodada = os.environ.get("PROMETEU_MEDIDA", "")
    pasta = roaming / f"PrometeuMedida{rodada}"
    outro = local / "Packages" / f"Outro.Programa_medida{rodada}" / "LocalCache" / "Roaming"
    return {
        "novo, em pasta nova do AppData": roaming / f"PrometeuMedidaNova{rodada}" / "a.txt",
        "novo, em pasta nova dentro de uma que existia": pasta / "nova" / "b.txt",
        "novo, em pasta que existia no AppData": pasta / "novo.txt",
        "existente, aberto com w": pasta / "existente-w.txt",
        "existente, aberto com r+": pasta / "existente-r.txt",
        "existente, temporário ao lado e os.replace": pasta / "existente-replace.txt",
        "existente, temporário fora do AppData e os.replace": pasta / "existente-replace-fora.txt",
        "novo, temporário fora do AppData e os.replace": pasta / "novo-replace-fora.txt",
        "novo, na pasta temporária": Path(tempfile.gettempdir()) / f"prometeu-medida{rodada}.txt",
        "novo, na pasta do usuário": Path.home() / f"prometeu-medida{rodada}.txt",
        "novo, nos dados de outro pacote": outro / "novo.txt",
        "existente, nos dados de outro pacote, com w": outro / "existente-w.txt",
    }


def _ler(caminho: Path) -> str | None:
    try:
        return caminho.read_text("utf-8")
    except OSError as erro:
        return None if isinstance(erro, FileNotFoundError) else f"erro {erro.errno}"


def preparar() -> dict[str, Any]:
    for nome, caminho in casos().items():
        if nome.startswith("existente"):
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(ANTES, "utf-8")
    return ler()


def ler() -> dict[str, Any]:
    return {nome: _ler(caminho) for nome, caminho in casos().items()}


def _gravar(nome: str, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if "os.replace" in nome:
        fora = "temporário fora" in nome
        temporario = (Path.home() if fora else caminho.parent) / ".prometeu-medida.tmp"
        temporario.write_text(DEPOIS, "utf-8")
        os.replace(temporario, caminho)
    elif "r+" in nome:
        with caminho.open("r+", encoding="utf-8") as saida:
            saida.truncate(0)
            saida.write(DEPOIS)
    else:
        caminho.write_text(DEPOIS, "utf-8")


def gravar() -> dict[str, Any]:
    erros = {}
    for nome, caminho in casos().items():
        try:
            _gravar(nome, caminho)
        except OSError as erro:
            erros[nome] = f"{type(erro).__name__}: {erro}"
    return {"erros": erros, "visto": ler()}


def gravar_um(caminho: str) -> dict[str, Any]:
    Path(caminho).write_text(DEPOIS, "utf-8")
    return {**quem(), "visto": _ler(Path(caminho))}


def quem() -> dict[str, Any]:
    """Executável, pacote a que este processo pertence, e se ele é administrador ou está num Job."""
    import ctypes

    nucleo, shell = ctypes.windll.kernel32, ctypes.windll.shell32  # type: ignore[attr-defined]
    tamanho = ctypes.c_uint32(512)
    nome = ctypes.create_unicode_buffer(512)
    codigo = nucleo.GetCurrentPackageFullName(ctypes.byref(tamanho), nome)
    em_job = ctypes.c_int()
    nucleo.GetCurrentProcess.restype = ctypes.c_void_p
    nucleo.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    nucleo.IsProcessInJob(nucleo.GetCurrentProcess(), None, ctypes.byref(em_job))
    aumid = shell.SetCurrentProcessExplicitAppUserModelID("Resende.Prometeu")
    return {
        "executavel": sys.executable,
        "pacote": nome.value if codigo == 0 else None,
        "administrador": bool(shell.IsUserAnAdmin()),
        "em_job": bool(em_job.value),
        "aumid": f"0x{aumid & 0xFFFFFFFF:08X}",
    }


def filho(executavel: str, destino: str) -> dict[str, Any]:
    """O mesmo, num processo filho: um executável de fora do pacote continua dentro dele?"""
    feito = subprocess.run(
        [executavel, __file__, "gravar-um", destino], capture_output=True, text=True, check=False
    )
    resposta: dict[str, Any] = (
        json.loads(feito.stdout) if feito.returncode == 0 else {"erro": feito.stderr[-500:]}
    )
    return resposta


def conectar(vault: str) -> dict[str, Any]:
    from prometeu.application import conectar_ia

    try:
        estado = conectar_ia.conectar("claude-desktop", Path(vault))
    except conectar_ia.ConexaoRecusada as erro:
        return {"recusa": str(erro)}
    return {"conectado": estado.conectado, "arquivo": estado.detalhe}


def conectar_pela_janela(vault: str) -> dict[str, Any]:
    """O mesmo, com o ``pythonw.exe`` do pacote, que é quem atende o botão da interface."""
    janela = Path(sys.base_prefix) / "pythonw.exe"
    feito = subprocess.run(
        [str(janela), __file__, "conectar", vault], capture_output=True, text=True, check=False
    )
    resposta: dict[str, Any] = (
        json.loads(feito.stdout) if feito.returncode == 0 else {"erro": feito.stderr[-500:]}
    )
    return resposta


def desvio() -> dict[str, Any]:
    """Se o pacote enxerga a própria área privada: é assim que o Prometeu descobre um desvio."""
    from prometeu.application import loja

    familia = loja.familia_do_pacote()
    if familia is None:
        return {"familia": None}
    privada = loja.area_privada(familia, Path(os.environ["LOCALAPPDATA"])) / "Roaming"
    arquivo = casos()["novo, em pasta nova do AppData"]
    copia = privada / arquivo.relative_to(os.environ["APPDATA"])
    return {"familia": familia, "ve_a_area_privada": copia.is_file()}


def mcp(vault: str, comando: str, *argumentos: str) -> dict[str, Any]:
    return _mcp(comando, [*argumentos, "-m", "prometeu", "mcp", "serve", "--vault", vault])


def mcp_registrado(config: str) -> dict[str, Any]:
    """Abre o servidor com o que o "Conectar com IA" gravou, sem mudar nada."""
    entrada = json.loads(Path(config).read_text("utf-8"))["mcpServers"]["prometeu"]
    return {**_mcp(entrada["command"], entrada["args"]), "comando": entrada["command"]}


def _mcp(comando: str, argumentos: list[str]) -> dict[str, Any]:
    """Cliente MCP de verdade, que abre o servidor com ``comando`` e procura uma nota."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parametros = StdioServerParameters(command=comando, args=argumentos)

    async def conversar() -> dict[str, Any]:
        async with stdio_client(parametros) as (leitura, escrita):
            async with ClientSession(leitura, escrita) as cliente:
                await asyncio.wait_for(cliente.initialize(), timeout=60)
                busca = await asyncio.wait_for(
                    cliente.call_tool("buscar", {"consulta": "magnolia"}), timeout=60
                )
                itens = json.loads(busca.content[0].text)["itens"]  # type: ignore[union-attr]
                return {"respondeu": True, "achou": len(itens)}

    try:
        return asyncio.run(asyncio.wait_for(conversar(), timeout=120))
    except BaseException as erro:  # o grupo de tarefas do SDK embrulha a falha
        while isinstance(erro, BaseExceptionGroup):
            erro = erro.exceptions[0]
        return {"respondeu": False, "erro": f"{type(erro).__name__}: {erro}"[:300]}


COMANDOS = {
    "preparar": preparar,
    "gravar": gravar,
    "ler": ler,
    "gravar-um": gravar_um,
    "quem": quem,
    "filho": filho,
    "conectar": conectar,
    "conectar-pela-janela": conectar_pela_janela,
    "desvio": desvio,
    "mcp": mcp,
    "mcp-registrado": mcp_registrado,
}

if __name__ == "__main__":
    print(json.dumps(COMANDOS[sys.argv[1]](*sys.argv[2:])))  # type: ignore[operator]
