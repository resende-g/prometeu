"""Conectar com IA com pacotes MSIX: o Prometeu da Microsoft Store e o Claude Desktop atual."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from prometeu.application import conectar_ia as ci
from prometeu.application import loja

RAIZ = Path(__file__).resolve().parents[2]
FAMILIA = "Resende.Prometeu_ejwej6fv8xebw"
CLAUDE = "Claude_pzs8sxrjxfjjc"
CONFIG = "claude_desktop_config.json"


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    v.mkdir()
    return v


@pytest.fixture
def ambiente(tmp_path: Path) -> dict[str, str]:
    dados = tmp_path / "AppData"
    for nome in ("Roaming", "Local"):
        (dados / nome).mkdir(parents=True)
    return {"APPDATA": str(dados / "Roaming"), "LOCALAPPDATA": str(dados / "Local")}


@pytest.fixture
def pacote(tmp_path: Path, ambiente: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> Path:
    """O Prometeu instalado pela loja; devolve o alias que o Windows cria."""
    pasta = tmp_path / "WindowsApps" / "Resende.Prometeu_1.4.0.0_x64__ejwej6fv8xebw"
    (pasta / "python").mkdir(parents=True)
    (pasta / "AppxManifest.xml").write_text("<Package/>", "utf-8")
    for nome in ("python.exe", "pythonw.exe"):
        (pasta / "python" / nome).write_bytes(b"")
    monkeypatch.setattr(sys, "base_prefix", str(pasta / "python"))
    monkeypatch.setattr(sys, "executable", str(pasta / "python" / "pythonw.exe"))
    alias = Path(ambiente["LOCALAPPDATA"], "Microsoft", "WindowsApps", FAMILIA, loja.ALIAS)
    alias.parent.mkdir(parents=True)
    alias.write_bytes(b"")
    return alias


def _conectar(vault: Path, ambiente: dict[str, str], **extra: object) -> ci.EstadoCliente:
    opcoes: dict[str, object] = {
        "home": vault.parent / "casa",
        "which": lambda _nome: None,
        "agora": lambda: datetime(2027, 1, 2, tzinfo=UTC),
        "plataforma": "win32",
        "ambiente": ambiente,
        "mcp_instalado": lambda: True,
        **extra,
    }
    return ci.conectar("claude-desktop", vault, **opcoes)  # type: ignore[arg-type]


def _pastas(ambiente: dict[str, str], familia: str = CLAUDE) -> dict[str, Path]:
    """Os três lugares onde o Claude Desktop pode guardar a configuração no Windows."""
    local = Path(ambiente["LOCALAPPDATA"])
    return {
        "fora": local / "Claude-Data" / familia,
        "pacote": local / "Packages" / familia / "LocalCache" / "Roaming" / "Claude",
        "roaming": Path(ambiente["APPDATA"]) / "Claude",
    }


def test_no_pacote_da_loja_o_comando_e_o_alias(
    pacote: Path, vault: Path, ambiente: dict[str, str]
) -> None:
    comando = ci.comando_mcp(vault, ambiente=ambiente)
    assert comando == [str(pacote), "-P", "-m", "prometeu", "mcp", "serve", "--vault", str(vault)]
    assert "1.4.0.0" not in comando[0]  # o caminho com a versão some na próxima atualização

    pasta = _pastas(ambiente)["roaming"]
    pasta.mkdir()
    assert _conectar(vault, ambiente).conectado
    gravado = json.loads((pasta / CONFIG).read_text("utf-8"))["mcpServers"]["prometeu"]
    assert [gravado["command"], *gravado["args"]] == comando


def test_o_alias_e_o_do_manifesto() -> None:
    manifesto = (RAIZ / "apps/windows/msix/AppxManifest.xml").read_text("utf-8")
    assert f'<uap5:ExecutionAlias Alias="{loja.ALIAS}" />' in manifesto


def test_alias_desligado_no_windows_e_recusado_sem_gravar(
    pacote: Path, vault: Path, ambiente: dict[str, str]
) -> None:
    pacote.unlink()
    pasta = _pastas(ambiente)["roaming"]
    pasta.mkdir()
    with pytest.raises(ci.ConexaoRecusada, match="aliases de execução"):
        _conectar(vault, ambiente)
    assert not list(pasta.iterdir())


@pytest.mark.parametrize(
    "prefixo",
    [
        "Programs/Prometeu/python",  # instalador do GitHub
        "WindowsApps/PythonSoftwareFoundation.Python.3.13_3.13.3056.0_x64__qbz5n2kfra8p0",
    ],
)
def test_fora_do_pacote_do_prometeu_o_comando_e_este_python(
    prefixo: str,
    tmp_path: Path,
    vault: Path,
    ambiente: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pasta = tmp_path / prefixo
    pasta.mkdir(parents=True)
    (pasta / "AppxManifest.xml").write_text("<Package/>", "utf-8")
    monkeypatch.setattr(sys, "base_prefix", str(pasta))
    monkeypatch.setattr(sys, "executable", str(pasta / "python.exe"))
    assert loja.familia_do_pacote() is None
    assert ci.comando_mcp(vault, ambiente=ambiente)[0] == str(pasta / "python.exe")


@pytest.mark.parametrize("existia", [False, True])
def test_configuracao_desviada_pelo_windows_e_recusada(
    existia: bool,
    pacote: Path,
    vault: Path,
    ambiente: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dentro do pacote, o Windows pode guardar a gravação onde o Claude Desktop não enxerga."""
    pasta = _pastas(ambiente)["roaming"]
    pasta.mkdir()
    antes = '{"mcpServers": {"outro": {"command": "x"}}}'
    if existia:
        (pasta / CONFIG).write_text(antes, "utf-8")
    privada = Path(ambiente["LOCALAPPDATA"], "Packages", FAMILIA, "LocalCache", "Roaming", "Claude")
    gravar = ci._gravar

    def desviado(arquivo: Path, texto: str, *, agora: object) -> Path | None:
        privada.mkdir(parents=True)
        (privada / CONFIG).write_text(antes, "utf-8")
        copia = gravar(privada / arquivo.name, texto, agora=agora)  # type: ignore[arg-type]
        return None if copia is None else arquivo.with_name(copia.name)

    monkeypatch.setattr(ci, "_gravar", desviado)
    with pytest.raises(ci.ConexaoRecusada, match="não enxerga") as recusa:
        _conectar(vault, ambiente)
    assert json.dumps(str(pacote)) in str(recusa.value)  # o que pôr à mão
    assert not list(privada.iterdir())  # senão o Prometeu leria esta cópia e diria "conectado"
    assert [p.read_text("utf-8") for p in pasta.iterdir()] == ([antes] if existia else [])


@pytest.mark.parametrize(
    ("existem", "escolhida"),
    [
        (["roaming"], "roaming"),
        (["pacote"], "pacote"),
        (["pacote", "roaming"], "pacote"),
        (["pacote", "roaming/config"], "roaming"),  # o pacote lê o de fora se não tem o seu
        (["pacote/config", "roaming/config"], "pacote"),
        (["fora/perfil", "pacote/config", "roaming/config"], "fora"),
        (["fora", "pacote"], "pacote"),  # mudança para fora ainda não feita
    ],
)
@pytest.mark.parametrize("familia", [CLAUDE, "AnthropicPBC.Claude_fnn82j28hfe8t"])
def test_acha_a_configuracao_que_o_claude_desktop_le(
    existem: list[str], escolhida: str, familia: str, vault: Path, ambiente: dict[str, str]
) -> None:
    pastas = _pastas(ambiente, familia)
    outro = '{"mcpServers": {"outro": {"command": "x"}}}'
    for item in existem:
        nome, _, com = item.partition("/")
        pastas[nome].mkdir(parents=True)
        if com == "config":
            (pastas[nome] / CONFIG).write_text(outro, "utf-8")
        elif com == "perfil":
            (pastas[nome] / "Local State").write_text("{}", "utf-8")

    estado = _conectar(vault, ambiente, python="C:/p/python.exe")

    arquivo = pastas[escolhida] / CONFIG
    assert estado.detalhe == str(arquivo)
    assert "prometeu" in json.loads(arquivo.read_text("utf-8"))["mcpServers"]
    intocados = [p / CONFIG for n, p in pastas.items() if n != escolhida and (p / CONFIG).exists()]
    assert all(p.read_text("utf-8") == outro for p in intocados)


def test_sem_claude_desktop_continua_nao_instalado(vault: Path, ambiente: dict[str, str]) -> None:
    (Path(ambiente["LOCALAPPDATA"]) / "Packages").mkdir()
    with pytest.raises(ci.ConexaoRecusada, match="não foi encontrado"):
        _conectar(vault, ambiente, python="C:/p/python.exe")
