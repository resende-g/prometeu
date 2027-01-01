"""Conectar com IA em um clique (gate J, J9): cada cliente, backup, recusas e a API."""

import json
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from prometeu.application import conectar_ia as ci

AGORA = datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC)
# O comando registrado usa o caminho no formato do sistema (``\`` no Windows).
PY = str(Path("/opt/py/bin/python"))


def _nada(_: str) -> None:
    return None


def _nunca(_: Sequence[str]) -> "subprocess.CompletedProcess[str]":
    raise AssertionError("não devia rodar programa")


def _opcoes(casa: Path, **extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "home": casa,
        "which": _nada,
        "executar": _nunca,
        "agora": lambda: AGORA,
        "plataforma": "linux",
        "ambiente": {},
        "python": "/opt/py/bin/python",
        "mcp_instalado": lambda: True,
    }
    base.update(extra)
    return base


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    v.mkdir()
    return v


def test_comando_usa_este_python_e_troca_pythonw(tmp_path: Path, vault: Path) -> None:
    assert ci.comando_mcp(vault, "/x/python")[:5] == [
        str(Path("/x/python")),
        "-P",
        "-m",
        "prometeu",
        "mcp",
    ]
    (tmp_path / "python.exe").write_text("")
    cmd = ci.comando_mcp(vault, str(tmp_path / "pythonw.exe"))
    assert cmd[0] == str(tmp_path / "python.exe")
    assert cmd[-2:] == ["--vault", str(vault)]


def test_claude_desktop_cria_e_atualiza_o_json_com_backup(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    pasta = casa / ".config" / "Claude"
    pasta.mkdir(parents=True)
    arquivo = pasta / "claude_desktop_config.json"
    arquivo.write_text(json.dumps({"mcpServers": {"outro": {"command": "x"}}, "tema": 1}), "utf-8")

    estado = ci.conectar("claude-desktop", vault, **_opcoes(casa))  # type: ignore[arg-type]

    assert estado.conectado
    dados = json.loads(arquivo.read_text("utf-8"))
    assert dados["tema"] == 1 and dados["mcpServers"]["outro"] == {"command": "x"}
    assert dados["mcpServers"]["prometeu"]["command"] == PY
    assert dados["mcpServers"]["prometeu"]["args"][-1] == str(vault)
    (backup,) = pasta.glob("claude_desktop_config.json.prometeu-*.bak")
    assert "prometeu" not in json.loads(backup.read_text("utf-8"))["mcpServers"]


def test_json_invalido_e_recusado_sem_tocar(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".config" / "Claude").mkdir(parents=True)
    arquivo = casa / ".config" / "Claude" / "claude_desktop_config.json"
    arquivo.write_text("{quebrado", "utf-8")
    with pytest.raises(ci.ConexaoRecusada, match="JSON"):
        ci.conectar("claude-desktop", vault, **_opcoes(casa))  # type: ignore[arg-type]
    assert arquivo.read_text("utf-8") == "{quebrado"
    assert not list(arquivo.parent.glob("*.bak"))


@pytest.mark.skipif(sys.platform == "win32", reason="link simbólico exige privilégio no Windows")
def test_link_simbolico_e_recusado(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".hermes").mkdir(parents=True)
    alvo = tmp_path / "dotfiles.yaml"
    alvo.write_text("model: x\n", "utf-8")
    (casa / ".hermes" / "config.yaml").symlink_to(alvo)
    with pytest.raises(ci.ConexaoRecusada, match="link"):
        ci.conectar("hermes", vault, **_opcoes(casa))  # type: ignore[arg-type]
    assert alvo.read_text("utf-8") == "model: x\n"


def test_codex_sem_cli_acrescenta_e_depois_substitui_a_tabela(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".codex").mkdir(parents=True)
    arquivo = casa / ".codex" / "config.toml"
    arquivo.write_text('model = "o4"\n\n[mcp_servers.outro]\ncommand = "y"\n', "utf-8")

    ci.conectar("codex", vault, **_opcoes(casa))  # type: ignore[arg-type]
    outro_vault = tmp_path / "outro"
    outro_vault.mkdir()
    ci.conectar("codex", outro_vault, **_opcoes(casa, agora=lambda: AGORA.replace(minute=1)))  # type: ignore[arg-type]

    dados = tomllib.loads(arquivo.read_text("utf-8"))
    assert dados["model"] == "o4" and dados["mcp_servers"]["outro"] == {"command": "y"}
    assert dados["mcp_servers"]["prometeu"]["args"][-1] == str(outro_vault)
    assert arquivo.read_text("utf-8").count("[mcp_servers.prometeu]") == 1
    assert len(list((casa / ".codex").glob("*.bak"))) == 2


def test_caminho_do_windows_vira_toml_valido(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".codex").mkdir(parents=True)
    ci.conectar(
        "codex",
        vault,
        **_opcoes(casa, python=r"C:\Users\Atlas\AppData\Prometeu\python.exe"),  # type: ignore[arg-type]
    )
    dados = tomllib.loads((casa / ".codex" / "config.toml").read_text("utf-8"))
    assert (
        dados["mcp_servers"]["prometeu"]["command"] == r"C:\Users\Atlas\AppData\Prometeu\python.exe"
    )


@pytest.mark.parametrize(
    "inicial",
    ["", "model: hermes-3\n", "model: x\nmcp_servers:\n    github:\n        command: gh\nfim: 1\n"],
)
def test_hermes_acrescenta_prometeu_em_mcp_servers(
    tmp_path: Path, vault: Path, inicial: str
) -> None:
    casa = tmp_path / "casa"
    (casa / ".hermes").mkdir(parents=True)
    arquivo = casa / ".hermes" / "config.yaml"
    arquivo.write_text(inicial, "utf-8")
    estado = ci.conectar("hermes", vault, **_opcoes(casa))  # type: ignore[arg-type]
    texto = arquivo.read_text("utf-8")
    assert estado.conectado
    assert texto.count("prometeu:") == 1 and texto.count("mcp_servers:") == 1
    if "github" in inicial:
        assert "    prometeu:\n" in texto and "fim: 1" in texto and "github" in texto
    # segunda vez: já conectado, não duplica
    ci.conectar("hermes", vault, **_opcoes(casa))  # type: ignore[arg-type]
    assert arquivo.read_text("utf-8").count("prometeu:") == 1


def _hermes(tmp_path: Path, texto: str) -> tuple[Path, Path]:
    casa = tmp_path / "casa"
    (casa / ".hermes").mkdir(parents=True)
    arquivo = casa / ".hermes" / "config.yaml"
    arquivo.write_text(texto, "utf-8", newline="")
    return casa, arquivo


# ``@C`` e ``@A`` são o ``command`` e os ``args`` de hoje; o resto do arquivo tem de ficar igual.
@pytest.mark.parametrize(
    ("antes", "depois"),
    [
        pytest.param(
            'mcp_servers:\n  prometeu:\n    command: "/velho"\n    args: ["-m", "prometeu"]\n',
            "mcp_servers:\n  prometeu:\n    command: @C\n    args: @A\n",
            id="como-a-0.3.6-gravou",
        ),
        pytest.param(
            "model: x\nmcp_servers:\n    github:\n        command: gh\n        args: [a]\n"
            "    prometeu:\n        command: /velho\n        args: [b]\n"
            "    outro:\n        command: y\n        args: [c]\nfim: 1\n",
            "model: x\nmcp_servers:\n    github:\n        command: gh\n        args: [a]\n"
            "    prometeu:\n        command: @C\n        args: @A\n"
            "    outro:\n        command: y\n        args: [c]\nfim: 1\n",
            id="entre-outros-servidores",
        ),
        pytest.param(
            "mcp_servers:\n  prometeu:\n    args:\n      - -m\n      - prometeu\n"
            "    command: /velho\n    enabled: false\n",
            "mcp_servers:\n  prometeu:\n    args: @A\n    command: @C\n    enabled: false\n",
            id="lista-com-hifens-recuados",
        ),
        pytest.param(
            "mcp_servers:\n  prometeu:\n    command: C:\\Program Files\\velho\n      longo.exe\n"
            "    args:\n    - -m\n    - prometeu\n    env:\n      A: '1'\n  z:\n    command: z\n",
            "mcp_servers:\n  prometeu:\n    command: @C\n"
            "    args: @A\n    env:\n      A: '1'\n  z:\n    command: z\n",
            id="lista-e-quebra-de-linha-do-pyyaml",
        ),
        pytest.param(
            "mcp_servers:  # IAs\n# solto\n  # antes\n  'prometeu':  # meu\n\n    # do comando\n"
            "    command: /velho\n    # dos argumentos\n    args: [\n      b,\n      ]\n\n"
            "    # do tempo\n    timeout: 9\n# fim\nfim: 1\n",
            "mcp_servers:  # IAs\n# solto\n  # antes\n  'prometeu':  # meu\n\n    # do comando\n"
            "    command: @C\n    # dos argumentos\n    args: @A\n\n"
            "    # do tempo\n    timeout: 9\n# fim\nfim: 1\n",
            id="comentarios-e-linhas-vazias",
        ),
        pytest.param(
            "mcp_servers:\n  prometeu:\n    command: /velho",
            "mcp_servers:\n  prometeu:\n    command: @C\n    args: @A",
            id="sem-args-e-sem-fim-de-linha",
        ),
        pytest.param(
            "mcp_servers:\n  a:\n    env:\n      prometeu: 1\n  prometeu:\n  b:\n    command: b\n",
            "mcp_servers:\n  a:\n    env:\n      prometeu: 1\n  prometeu:\n"
            "    command: @C\n    args: @A\n  b:\n    command: b\n",
            id="entrada-vazia-e-homonimo-em-outro-servidor",
        ),
        pytest.param(
            "mcp_servers: {}\nfim: 1\n",
            "mcp_servers:\n  prometeu:\n    command: @C\n    args: @A\nfim: 1\n",
            id="sem-nenhum-servidor",
        ),
    ],
)
def test_hermes_reconectar_troca_so_o_comando(
    tmp_path: Path, vault: Path, antes: str, depois: str
) -> None:
    casa, arquivo = _hermes(tmp_path, antes)
    comando = ci.comando_mcp(vault, "/opt/py/bin/python")
    esperado = depois.replace("@C", json.dumps(comando[0], ensure_ascii=False)).replace(
        "@A", json.dumps(comando[1:], ensure_ascii=False)
    )

    assert ci.conectar("hermes", vault, **_opcoes(casa)).conectado  # type: ignore[arg-type]
    assert arquivo.read_text("utf-8") == esperado
    (backup,) = arquivo.parent.glob("*.bak")
    assert backup.read_text("utf-8") == antes

    ci.conectar("hermes", vault, **_opcoes(casa))  # type: ignore[arg-type]
    assert arquivo.read_text("utf-8") == esperado  # reconectar de novo não muda nem duplica


@pytest.mark.parametrize(
    "texto",
    [
        "mcp_servers:\n  prometeu: {command: /velho, args: [b]}\n",
        "mcp_servers: {prometeu: {command: /velho, args: [b]}}\n",
        "mcp_servers:\n  {prometeu: {command: /velho}}\n",
        "{model: x}\n",
        "mcp_servers:\n  prometeu: &base\n    command: /velho\n",
        "mcp_servers:\n  prometeu:\n    command: /velho\n    args: [\n      b\n    ]\n",
        "mcp_servers:\n  prometeu:\n    command: /velho\n    args: [\n      b\n  ]\n",
        "mcp_servers:\n  prometeu:\n    command: /velho\n    args: [\n      b\n]\n",
        "mcp_servers:\n  prometeu:\n    command: a\n  prometeu:\n    command: b\n",
        "mcp_servers:\n  prometeu:\n    command: a\n    command: b\n",
        "mcp_servers:\n  prometeu:\n\tcommand: a\n",
    ],
)
def test_hermes_formato_que_nao_da_para_trocar_e_recusado(
    tmp_path: Path, vault: Path, texto: str
) -> None:
    casa, arquivo = _hermes(tmp_path, texto)
    with pytest.raises(ci.ConexaoRecusada, match="à mão"):
        ci.conectar("hermes", vault, **_opcoes(casa))  # type: ignore[arg-type]
    assert arquivo.read_text("utf-8") == texto
    assert not list(arquivo.parent.glob("*.bak"))


def test_claude_code_pelo_cli_remove_e_adiciona(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".claude").mkdir(parents=True)
    chamadas: list[list[str]] = []
    registrado = {"sim": True}

    def executar(args: Sequence[str]) -> "subprocess.CompletedProcess[str]":
        chamadas.append(list(args))
        if args[1:3] == ["mcp", "get"]:
            return subprocess.CompletedProcess(args, 0 if registrado["sim"] else 1, "", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    def which(nome: str) -> str | None:
        return "/usr/bin/claude" if nome == "claude" else None

    estado = ci.conectar("claude-code", vault, **_opcoes(casa, which=which, executar=executar))  # type: ignore[arg-type]
    assert estado.conectado and estado.detalhe == "claude CLI"
    assert ["/usr/bin/claude", "mcp", "remove", "--scope", "user", "prometeu"] in chamadas
    add = next(c for c in chamadas if c[1:3] == ["mcp", "add"])
    assert add[3:7] == ["--scope", "user", "prometeu", "--"] and add[7] == PY


def test_cli_que_recusa_vira_mensagem(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"

    def executar(args: Sequence[str]) -> "subprocess.CompletedProcess[str]":
        if args[1:3] == ["mcp", "get"]:
            return subprocess.CompletedProcess(args, 1, "", "")
        return subprocess.CompletedProcess(args, 2, "", "erro: sem permissão\n")

    with pytest.raises(ci.ConexaoRecusada, match="sem permissão"):
        ci.conectar(
            "claude-code",
            vault,
            **_opcoes(
                casa, which=lambda n: "/b/claude" if n == "claude" else None, executar=executar
            ),  # type: ignore[arg-type]
        )


def test_recusas_simples(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    casa.mkdir()
    with pytest.raises(ci.ConexaoRecusada, match="desconhecido"):
        ci.conectar("outro", vault, **_opcoes(casa))  # type: ignore[arg-type]
    with pytest.raises(ci.ConexaoRecusada, match="não foi encontrado"):
        ci.conectar("hermes", vault, **_opcoes(casa))  # type: ignore[arg-type]
    with pytest.raises(ci.ConexaoRecusada, match="MCP"):
        ci.conectar("hermes", vault, **_opcoes(casa, mcp_instalado=lambda: False))  # type: ignore[arg-type]


def test_estados_mostram_quem_esta_conectado(tmp_path: Path, vault: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".hermes").mkdir(parents=True)
    (casa / ".hermes" / "config.yaml").write_text(
        "mcp_servers:\n  prometeu:\n    command: x\n", "utf-8"
    )
    por_id = {
        e.id: e
        for e in ci.estados(
            vault, home=casa, which=_nada, executar=_nunca, plataforma="linux", ambiente={}
        )
    }
    assert set(por_id) == set(ci.CLIENTES)
    assert por_id["hermes"].conectado and por_id["hermes"].pode_conectar
    assert not por_id["codex"].encontrado and not por_id["codex"].pode_conectar


def test_api_integracoes_lista_conecta_e_protege(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))
    from seg_apoio import requisitar, servidor_web

    casa = tmp_path / "casa"
    (casa / ".hermes").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(casa))
    monkeypatch.setenv("USERPROFILE", str(casa))
    monkeypatch.setattr(ci.shutil, "which", _nada)
    monkeypatch.setattr(ci, "find_spec", lambda _nome: object())
    with servidor_web(tmp_path, indexar=True) as servidor:
        lista = requisitar(servidor, "GET", "/api/integracoes")
        sem_token = requisitar(servidor, "POST", "/api/integracoes/hermes", corpo=b"", token=False)
        get_no_cliente = requisitar(servidor, "GET", "/api/integracoes/hermes")
        desconhecido = requisitar(servidor, "POST", "/api/integracoes/..%2Fetc", corpo=b"")
        conectado = requisitar(servidor, "POST", "/api/integracoes/hermes", corpo=b"")
        ausente = requisitar(servidor, "POST", "/api/integracoes/codex", corpo=b"")

    assert lista.status == 200
    ids = {c["id"] for c in lista.json()["clientes"]}
    assert ids == set(ci.CLIENTES) and "prometeu" in lista.json()["skills"]["disponiveis"]
    assert sem_token.status == 401
    assert get_no_cliente.status == 405
    assert desconhecido.status == 404
    assert conectado.status == 200 and conectado.json()["cliente"]["conectado"] is True
    assert "prometeu:" in (casa / ".hermes" / "config.yaml").read_text("utf-8")
    assert (ausente.status, ausente.json()["codigo"]) == (409, "AI_CONNECT_REFUSED")
