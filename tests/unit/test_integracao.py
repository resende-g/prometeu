"""Integração com a máquina (gate J): detecção sem rede e instalação segura das skills."""

import json
from pathlib import Path

from prometeu.application.integracao import (
    MARCADOR,
    Instalacao,
    cofres_do_obsidian,
    detectar,
    instalar_skills,
    skills_empacotadas,
)
from prometeu.cli import main


def _nada(_: str) -> None:
    return None


def _por_id(sistemas: tuple[object, ...]) -> dict[str, object]:
    return {s.id: s for s in sistemas}  # type: ignore[attr-defined]


def test_skills_empacotadas_trazem_prometeu_e_obsidian() -> None:
    skills = skills_empacotadas()
    assert {
        "prometeu",
        "obsidian-markdown",
        "obsidian-bases",
        "json-canvas",
        "obsidian-cli",
        "defuddle",
    } <= set(skills)
    for pasta in skills.values():
        cabecalho = (pasta / "SKILL.md").read_text("utf-8").split("---")[1]
        assert f"name: {pasta.name}" in cabecalho
        assert "description:" in cabecalho
    assert (skills["obsidian-markdown"].parent / "LICENSE").read_text("utf-8").startswith("MIT")


def test_detecta_pelas_pastas_e_pelo_path(tmp_path: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".claude").mkdir(parents=True)
    (casa / ".hermes").mkdir()
    vault = tmp_path / "vault"
    (vault / ".obsidian").mkdir(parents=True)

    def which(nome: str) -> str | None:
        return "/usr/bin/codex" if nome == "codex" else None

    sistemas = _por_id(
        detectar(vault=vault, home=casa, plataforma="linux", ambiente={}, which=which)
    )
    encontrados = {i for i, s in sistemas.items() if s.encontrado}  # type: ignore[attr-defined]
    assert encontrados == {"obsidian", "claude-code", "hermes", "codex"}
    assert str(vault) in sistemas["claude-code"].mcp  # type: ignore[attr-defined]
    assert sistemas["codex"].evidencia == "/usr/bin/codex"  # type: ignore[attr-defined]
    assert sistemas["claude-desktop"].skills is None  # type: ignore[attr-defined]


def test_obsidian_json_lista_os_vaults_e_tolera_lixo(tmp_path: Path) -> None:
    casa = tmp_path / "casa"
    config = casa / ".config" / "obsidian" / "obsidian.json"
    config.parent.mkdir(parents=True)
    vault = tmp_path / "vault"
    vault.mkdir()
    config.write_text(json.dumps({"vaults": {"a": {"path": str(vault)}, "b": {"x": 1}}}), "utf-8")

    assert cofres_do_obsidian(config) == (vault,)
    obsidian = _por_id(
        detectar(vault=vault, home=casa, plataforma="linux", ambiente={}, which=_nada)
    )["obsidian"]
    assert obsidian.encontrado  # type: ignore[attr-defined]
    assert "este vault está entre eles" in obsidian.mcp  # type: ignore[attr-defined]
    config.write_text("{não é json", "utf-8")
    assert cofres_do_obsidian(config) == ()


def test_instalacao_nao_sobrescreve_skill_alheia_e_atualiza_a_propria(tmp_path: Path) -> None:
    casa = tmp_path / "casa"
    (casa / ".claude" / "skills" / "obsidian-markdown").mkdir(parents=True)
    alheia = casa / ".claude" / "skills" / "obsidian-markdown" / "SKILL.md"
    alheia.write_text("minha versão", "utf-8")
    sistemas = detectar(home=casa, plataforma="linux", ambiente={}, which=_nada)

    primeira = {r.skill: r.estado for r in instalar_skills(sistemas)}
    segunda = {r.skill: r.estado for r in instalar_skills(sistemas)}

    assert primeira["prometeu"] is Instalacao.INSTALADA
    assert primeira["obsidian-markdown"] is Instalacao.MANTIDA
    assert segunda["prometeu"] is Instalacao.ATUALIZADA
    assert alheia.read_text("utf-8") == "minha versão"
    instalada = casa / ".claude" / "skills" / "prometeu"
    assert (instalada / "SKILL.md").is_file()
    assert (instalada / MARCADOR).is_file()
    assert not any(p.name.endswith(".prometeu-tmp") for p in instalada.parent.iterdir())
    # Hermes e Codex não existem nesta casa: nada é criado para eles.
    assert not (casa / ".hermes").exists()


def test_cli_integrar_so_le_sem_a_opcao(
    tmp_path: Path, monkeypatch: object, capsys: object
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))  # type: ignore[attr-defined]
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # type: ignore[attr-defined]
    (tmp_path / ".claude").mkdir()

    assert main(["integrar", "--vault", str(tmp_path)]) == 0
    saida = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "Claude Code: encontrado" in saida
    assert "claude mcp add" in saida
    assert not (tmp_path / ".claude" / "skills").exists()

    assert main(["integrar", "--instalar-skills"]) == 0
    assert (tmp_path / ".claude" / "skills" / "prometeu" / "SKILL.md").is_file()
