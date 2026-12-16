"""README: seção MCP com a configuração de cada cliente de IA (H9)."""

import json
import re
import tomllib
from pathlib import Path

README = Path(__file__).resolve().parents[2] / "README.md"
TITULO = "### Conectar com IA (MCP)"


def _secao() -> str:
    texto = README.read_text("utf-8")
    inicio = texto.index(TITULO)
    resto = texto[inicio + len(TITULO) :]
    fim = re.search(r"^#{1,3} ", resto, re.MULTILINE)
    return resto[: fim.start()] if fim else resto


def _bloco(titulo: str) -> str:
    secao = _secao()
    inicio = secao.index(f"#### {titulo}")
    resto = secao[inicio + len(titulo) + 5 :]
    fim = re.search(r"^#{1,4} ", resto, re.MULTILINE)
    return resto[: fim.start()] if fim else resto


def _cercas(bloco: str, lingua: str) -> list[str]:
    padrao = rf"```{lingua}\n(.*?)```"
    return re.findall(padrao, bloco, re.DOTALL)


def test_readme_tem_secao_mcp():
    assert TITULO in README.read_text("utf-8")


def test_readme_tem_config_claude_code():
    bloco = _bloco("Claude Code")
    assert "claude mcp add --transport stdio prometeu -- prometeu mcp serve" in bloco
    assert "--vault" in bloco


def test_readme_tem_config_claude_desktop():
    bloco = _bloco("Claude Desktop")
    assert "claude_desktop_config.json" in bloco
    (json_bruto,) = _cercas(bloco, "json")
    config = json.loads(json_bruto)
    servidor = config["mcpServers"]["prometeu"]
    assert servidor["command"] == "prometeu"
    assert servidor["args"][:2] == ["mcp", "serve"]
    assert "--vault" in servidor["args"]


def test_readme_tem_config_codex():
    bloco = _bloco("Codex")
    assert "~/.codex/config.toml" in bloco
    (toml_bruto,) = _cercas(bloco, "toml")
    config = tomllib.loads(toml_bruto)
    servidor = config["mcp_servers"]["prometeu"]
    assert servidor["command"] == "prometeu"
    assert servidor["args"][:2] == ["mcp", "serve"]
    assert "--vault" in servidor["args"]


def test_readme_tem_config_hermes():
    bloco = _bloco("Hermes")
    assert "~/.hermes/config.yaml" in bloco
    assert "mcp_servers:" in bloco
    assert "prometeu:" in bloco
    assert "mcp" in bloco and "serve" in bloco and "--vault" in bloco
