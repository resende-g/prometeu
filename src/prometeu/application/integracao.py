"""Integração com o que já está na máquina: Obsidian, Claude, Hermes, Codex (gate J).

O Prometeu é um complemento, não um substituto: o vault continua sendo do Obsidian e os
agentes continuam sendo os do usuário. Este módulo só **detecta** o que existe (pastas de
configuração e executáveis no ``PATH``, sem rede e sem executar nada) e, a pedido, **copia** as
skills empacotadas para as pastas de skills dos agentes encontrados.

Regras de escrita:

- só escreve dentro de ``<pasta de skills do agente>/<nome da skill>/``;
- nunca sobrescreve uma skill que não foi instalada pelo Prometeu (sem o marcador
  ``.prometeu-skill``): ela é mantida e reportada;
- a configuração MCP de cada cliente **não** é editada: o comando ou trecho é impresso para o
  usuário aplicar (cada cliente tem o seu formato e o arquivo é do usuário).
"""

import json
import os
import shutil
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, Literal

from prometeu.application.loja import area_privada

__all__ = [
    "CONFIG_DO_CLAUDE",
    "MARCADOR",
    "Instalacao",
    "ResultadoInstalacao",
    "Sistema",
    "cofres_do_obsidian",
    "detectar",
    "instalar_skills",
    "pasta_appdata",
    "pasta_das_skills",
    "skills_empacotadas",
]

MARCADOR: Final = ".prometeu-skill"
_MAX_CONFIG_BYTES: Final = 1024 * 1024
_PLACEHOLDER_VAULT: Final = "<caminho-do-vault>"
CONFIG_DO_CLAUDE: Final = "claude_desktop_config.json"
# Pacotes MSIX do Claude Desktop: o baixado do site e o da Microsoft Store.
_PACOTES_DO_CLAUDE: Final = ("Claude_pzs8sxrjxfjjc", "AnthropicPBC.Claude_fnn82j28hfe8t")


@dataclass(frozen=True, slots=True)
class Sistema:
    id: str
    nome: str
    encontrado: bool
    evidencia: str | None  # o que indicou a presença (pasta ou executável); None se ausente
    skills: Path | None  # pasta de skills do agente; None se ele não lê skills de uma pasta
    mcp: str  # como ligar o MCP do Prometeu neste cliente


class Instalacao(StrEnum):
    INSTALADA = "instalada"
    ATUALIZADA = "atualizada"
    MANTIDA = "mantida"  # já existe e não é do Prometeu: nada foi tocado


@dataclass(frozen=True, slots=True)
class ResultadoInstalacao:
    sistema: str
    skill: str
    destino: Path
    estado: Instalacao


def pasta_das_skills() -> Path:
    """Skills empacotadas com o Prometeu (``prometeu/skills``)."""
    return Path(__file__).resolve().parent.parent / "skills"


def skills_empacotadas(raiz: Path | None = None) -> dict[str, Path]:
    """Nome → pasta de cada skill (toda pasta com ``SKILL.md``), em ordem de nome."""
    base = pasta_das_skills() if raiz is None else raiz
    achadas = {p.parent.name: p.parent for p in base.rglob("SKILL.md") if p.is_file()}
    return dict(sorted(achadas.items()))


def pasta_appdata(
    casa: Path, ambiente: Mapping[str, str], nome: Literal["Roaming", "Local"]
) -> Path:
    valor = ambiente.get("APPDATA" if nome == "Roaming" else "LOCALAPPDATA")
    return Path(valor) if valor else casa / "AppData" / nome


def _claude_no_windows(casa: Path, ambiente: Mapping[str, str]) -> Path:
    """Pasta de onde o Claude Desktop lê a configuração (conferido no pacote 20.12914).

    As versões novas passam os dados para ``Local/Claude-Data``. Antes disso, o pacote lê o
    arquivo da área privada dele e, se não houver, o do ``AppData`` comum, que é também o lugar
    de quem ainda tem a versão sem pacote.
    """
    local = pasta_appdata(casa, ambiente, "Local")
    for familia in _PACOTES_DO_CLAUDE:
        fora = local / "Claude-Data" / familia
        if (fora / "Local State").is_file():  # o Claude Desktop já abriu com esta pasta
            return fora
    comum = pasta_appdata(casa, ambiente, "Roaming") / "Claude"
    pastas = [
        *(area_privada(f, local) / "Roaming" / "Claude" for f in _PACOTES_DO_CLAUDE),
        comum,
    ]
    com_arquivo = (p for p in pastas if (p / CONFIG_DO_CLAUDE).is_file())
    return next(com_arquivo, None) or next((p for p in pastas if p.is_dir()), comum)


def _config_do_obsidian(home: Path, plataforma: str, ambiente: Mapping[str, str]) -> Path:
    if plataforma == "darwin":
        return home / "Library" / "Application Support" / "obsidian" / "obsidian.json"
    if plataforma.startswith("win"):
        return pasta_appdata(home, ambiente, "Roaming") / "obsidian" / "obsidian.json"
    xdg = ambiente.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else home / ".config") / "obsidian" / "obsidian.json"


def cofres_do_obsidian(config: Path) -> tuple[Path, ...]:
    """Vaults registrados no ``obsidian.json`` (só leitura; arquivo ruim = nenhum vault)."""
    try:
        if config.stat().st_size > _MAX_CONFIG_BYTES:
            return ()
        dados = json.loads(config.read_text("utf-8"))
    except (OSError, ValueError):
        return ()
    cofres = dados.get("vaults") if isinstance(dados, dict) else None
    if not isinstance(cofres, dict):
        return ()
    caminhos = (v.get("path") for v in cofres.values() if isinstance(v, dict))
    return tuple(sorted(Path(c) for c in caminhos if isinstance(c, str) and c))


def _mcp_claude_code(vault: str) -> str:
    return f"claude mcp add --transport stdio prometeu -- prometeu mcp serve --vault {vault}"


def _mcp_codex(vault: str) -> str:
    return f"codex mcp add prometeu -- prometeu mcp serve --vault {vault}"


def _mcp_hermes(vault: str) -> str:
    return (
        "em ~/.hermes/config.yaml: mcp_servers: { prometeu: { command: prometeu, "
        f'args: [mcp, serve, --vault, "{vault}"] }} }}'
    )


def _mcp_json(vault: str) -> str:
    args = json.dumps(["mcp", "serve", "--vault", vault], ensure_ascii=False)
    return f'"mcpServers": {{"prometeu": {{"command": "prometeu", "args": {args}}}}}'


def _primeira(candidatos: Iterable[tuple[bool, str]]) -> str | None:
    return next((evidencia for presente, evidencia in candidatos if presente), None)


def detectar(
    *,
    vault: Path | None = None,
    home: Path | None = None,
    plataforma: str = sys.platform,
    ambiente: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> tuple[Sistema, ...]:
    """O que existe nesta máquina, sem rede e sem executar nada."""
    casa = Path.home() if home is None else home
    env = os.environ if ambiente is None else ambiente
    alvo = _PLACEHOLDER_VAULT if vault is None else str(vault)

    def pasta(*partes: str) -> tuple[bool, str]:
        caminho = casa.joinpath(*partes)
        return caminho.is_dir(), str(caminho)

    def executavel(nome: str) -> tuple[bool, str]:
        achado = which(nome)
        return achado is not None, achado or nome

    config_obsidian = _config_do_obsidian(casa, plataforma, env)
    cofres = cofres_do_obsidian(config_obsidian)
    obsidian_no_vault = vault is not None and (vault / ".obsidian").is_dir()
    evidencia_obsidian = _primeira(
        (
            (obsidian_no_vault, str(vault / ".obsidian") if vault else ""),
            (config_obsidian.is_file(), str(config_obsidian)),
            executavel("obsidian"),
        )
    )
    if plataforma == "darwin":
        desktop = casa / "Library" / "Application Support" / "Claude"
    elif plataforma.startswith("win"):
        desktop = _claude_no_windows(casa, env)
    else:
        desktop = casa / ".config" / "Claude"

    def sistema(
        id_: str, nome: str, evidencia: str | None, skills: Path | None, mcp: str
    ) -> Sistema:
        return Sistema(id_, nome, evidencia is not None, evidencia, skills, mcp)

    nota_obsidian = (
        f"{len(cofres)} vault(s) registrado(s) no Obsidian"
        + ("; este vault está entre eles" if vault is not None and _contem(cofres, vault) else "")
        + ". O Prometeu escreve só em prometeu/ e .prometeu/ do vault."
    )
    return (
        sistema("obsidian", "Obsidian", evidencia_obsidian, None, nota_obsidian),
        sistema(
            "claude-code",
            "Claude Code",
            _primeira((pasta(".claude"), executavel("claude"))),
            casa / ".claude" / "skills",
            _mcp_claude_code(alvo),
        ),
        sistema(
            "claude-desktop",
            "Claude Desktop",
            _primeira(((desktop.is_dir(), str(desktop)),)),
            None,
            f"em {desktop / CONFIG_DO_CLAUDE}: {_mcp_json(alvo)}",
        ),
        sistema(
            "hermes",
            "Hermes Agent",
            _primeira((pasta(".hermes"), executavel("hermes"))),
            casa / ".hermes" / "skills",
            _mcp_hermes(alvo),
        ),
        sistema(
            "codex",
            "Codex",
            _primeira((pasta(".codex"), executavel("codex"))),
            casa / ".codex" / "skills",
            _mcp_codex(alvo),
        ),
        sistema(
            "agents",
            "Outros agentes (~/.agents/skills)",
            _primeira((pasta(".agents"),)),
            casa / ".agents" / "skills",
            "configure o MCP pelo comando: prometeu mcp serve --vault " + alvo,
        ),
    )


def _contem(cofres: Iterable[Path], vault: Path) -> bool:
    try:
        alvo = vault.resolve()
    except OSError:
        return False
    for c in cofres:
        try:
            if c.resolve() == alvo:
                return True
        except OSError:
            continue
    return False


def _copiar(origem: Path, destino: Path) -> None:
    """Copia a skill para um temporário ao lado e troca de uma vez (sem pasta pela metade)."""
    temporario = destino.with_name(f".{destino.name}.prometeu-tmp")
    if temporario.exists():
        shutil.rmtree(temporario)
    shutil.copytree(origem, temporario, symlinks=False)
    (temporario / MARCADOR).write_text(
        "Instalada por `prometeu integrar --instalar-skills`; pode ser atualizada por ele.\n",
        "utf-8",
    )
    if destino.exists():
        shutil.rmtree(destino)
    temporario.rename(destino)


def instalar_skills(
    sistemas: Iterable[Sistema],
    *,
    skills: Mapping[str, Path] | None = None,
) -> tuple[ResultadoInstalacao, ...]:
    """Copia as skills para cada sistema encontrado que lê skills de uma pasta.

    Uma skill com o mesmo nome que não tenha o marcador do Prometeu é mantida intacta.
    Destino que seja link simbólico também é mantido (não seguimos links para escrever).
    """
    fontes = skills_empacotadas() if skills is None else skills
    resultados: list[ResultadoInstalacao] = []
    for s in sistemas:
        if not s.encontrado or s.skills is None:
            continue
        s.skills.mkdir(parents=True, exist_ok=True)
        for nome, origem in fontes.items():
            destino = s.skills / nome
            if destino.is_symlink() or (destino.exists() and not (destino / MARCADOR).is_file()):
                resultados.append(ResultadoInstalacao(s.id, nome, destino, Instalacao.MANTIDA))
                continue
            estado = Instalacao.ATUALIZADA if destino.exists() else Instalacao.INSTALADA
            _copiar(origem, destino)
            resultados.append(ResultadoInstalacao(s.id, nome, destino, estado))
    return tuple(resultados)
