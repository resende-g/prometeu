"""Regras de dependência entre pacotes (arquitetura, seção 2), conferidas por ``ast``.

Sem dependência nova: lê o código-fonte de ``src/prometeu`` e olha só os imports. Pacotes que
ainda não existem (``mcp``, ``web``) não geram caso: a regra vale quando eles aparecerem.
"""

import ast
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2] / "src" / "prometeu"
PACOTES = sorted(p.name for p in RAIZ.iterdir() if (p / "__init__.py").exists())
# pacote -> pacotes do Prometeu que ele pode importar (além dele mesmo)
PERMITIDOS: dict[str, frozenset[str]] = {
    "document": frozenset(),
    "graph": frozenset({"document", "markdown", "vault"}),
}


def _importados(arquivo: Path, *, so_topo: bool = False) -> set[tuple[str, ...]]:
    """Módulos importados, como tuplas de nomes (``("prometeu", "graph", "modelo")``)."""
    relativo = arquivo.relative_to(RAIZ.parent)
    pacote = relativo.with_suffix("").parts[:-1]  # ("prometeu", "graph")
    arvore = ast.parse(arquivo.read_text("utf-8"))
    nos = arvore.body if so_topo else list(ast.walk(arvore))
    achados: set[tuple[str, ...]] = set()
    for no in nos:
        if isinstance(no, ast.Import):
            achados.update(tuple(alias.name.split(".")) for alias in no.names)
        elif isinstance(no, ast.ImportFrom):
            base = tuple((no.module or "").split(".")) if no.module else ()
            if no.level:
                base = pacote[: len(pacote) - (no.level - 1)] + base
            achados.add(base)
            achados.update((*base, alias.name) for alias in no.names)
    return achados


def _arquivos(pacote: str) -> list[Path]:
    return sorted((RAIZ / pacote).rglob("*.py"))


def _pacotes_do_prometeu(importados: set[tuple[str, ...]]) -> set[str]:
    return {nome[1] for nome in importados if len(nome) >= 2 and nome[0] == "prometeu"}


@pytest.mark.parametrize("pacote", sorted(PERMITIDOS))
def test_pacote_so_importa_o_que_a_arquitetura_permite(pacote: str) -> None:
    assert (RAIZ / pacote).is_dir()
    for arquivo in _arquivos(pacote):
        usados = _pacotes_do_prometeu(_importados(arquivo)) - {pacote}
        proibidos = usados - PERMITIDOS[pacote]
        assert not proibidos, f"{arquivo.relative_to(RAIZ)} importa {sorted(proibidos)}"


def test_graph_nao_importa_o_trabalho_hostil() -> None:
    proibidos = {"conversion", "extraction", "supervision", "application", "cleaning", "structure"}
    for arquivo in _arquivos("graph"):
        assert not _pacotes_do_prometeu(_importados(arquivo)) & proibidos, arquivo.name


def test_mcp_e_web_nao_tocam_o_store_nem_o_sqlite() -> None:
    for pacote in (p for p in ("mcp", "web") if (RAIZ / p).is_dir()):
        for arquivo in _arquivos(pacote):
            usados = _importados(arquivo)
            assert ("prometeu", "graph", "store") not in usados, arquivo.name
            assert ("sqlite3",) not in usados, arquivo.name


@pytest.mark.parametrize("pacote", [p for p in PACOTES if p != "mcp"])
def test_sdk_mcp_so_e_importado_dentro_de_prometeu_mcp(pacote: str) -> None:
    # a CLI pode importá-lo, mas tardiamente (dentro de função): nunca no topo do módulo
    for arquivo in _arquivos(pacote):
        assert ("mcp",) not in _importados(arquivo, so_topo=True), arquivo.name
