"""Leitura do título da nota de entidade órfã sem corrida (TOCTOU) com link simbólico.

A nota é trocada por um link para fora do vault entre a checagem e a abertura (e entre a
abertura e o fim da leitura): o conteúdo externo nunca é lido, nem copiado para a nota
regenerada.
"""

import os
from pathlib import Path

import pytest

from prometeu.graph import entidades
from prometeu.graph.entidades import gerar_notas_entidade
from prometeu.graph.store import IndiceEscrita
from prometeu.vault.layout import VaultLayout
from prometeu.vault.publish import _Pinned

ENTIDADE = "norma-lei-1"
SEGREDO = "SEGREDO_EXTERNO_NAO_PUBLICAR"
NOTA = f"---\nprometeu: 1\ntipo: norma\nid: {ENTIDADE}\ntitulo: Titulo Legitimo\n---\n# x\n"
EXTERNA = f"---\nprometeu: 1\ntipo: norma\nid: {ENTIDADE}\ntitulo: {SEGREDO}\n---\n# x\n"


class _IndiceSemEntidade:
    """Entidade que perdeu todas as citações: o índice não tem mais o nó (órfã, P8)."""

    def titulo_da_entidade(self, id_no: str) -> None:
        return None


def _preparar(tmp_path: Path) -> tuple[VaultLayout, Path, Path]:
    vault = tmp_path / "vault"
    vault.mkdir()
    layout = VaultLayout(vault)
    layout.ensure()
    nota = layout.note_path("normas", "lei-1.md")
    nota.write_text(NOTA, encoding="utf-8", newline="\n")
    fora = tmp_path / "fora.md"
    fora.write_text(EXTERNA, encoding="utf-8", newline="\n")
    return layout, nota, fora


def _trocar_por_link(nota: Path, fora: Path) -> None:
    nota.unlink()
    try:
        os.symlink(fora, nota)
    except (OSError, NotImplementedError):
        pytest.skip("sem privilégio para criar link simbólico")


def _trocar_na_n_esima_checagem(
    monkeypatch: pytest.MonkeyPatch, nota: Path, fora: Path, n: int
) -> None:
    """Na ``n``-ésima ``lstat`` da pasta fixada a nota vira link: para ``n == 1`` depois de a
    checagem ver a nota regular; para ``n > 1`` antes da checagem (a de depois da leitura)."""
    original = _Pinned.lstat
    chamadas = {"total": 0}

    def lstat(self: _Pinned, name: str) -> os.stat_result | None:
        trocar = False
        if name == nota.name:
            chamadas["total"] += 1
            trocar = chamadas["total"] == n
        if trocar and n > 1:
            _trocar_por_link(nota, fora)
        visto = original(self, name)
        if trocar and n == 1:
            _trocar_por_link(nota, fora)
        return visto

    monkeypatch.setattr(_Pinned, "lstat", lstat)


def test_link_no_lugar_da_nota_depois_da_checagem_nao_e_lido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, nota, fora = _preparar(tmp_path)
    _trocar_na_n_esima_checagem(monkeypatch, nota, fora, 1)

    assert entidades._titulo_da_nota_existente(layout, ENTIDADE) is None
    assert fora.read_text(encoding="utf-8") == EXTERNA  # e o alvo externo não foi tocado


def test_link_no_lugar_da_nota_durante_a_leitura_descarta_o_que_foi_lido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, nota, fora = _preparar(tmp_path)
    _trocar_na_n_esima_checagem(monkeypatch, nota, fora, 2)  # a checagem de depois da leitura

    assert entidades._titulo_da_nota_existente(layout, ENTIDADE) is None


def test_titulo_do_arquivo_externo_nunca_chega_a_nota_regenerada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, nota, fora = _preparar(tmp_path)
    _trocar_na_n_esima_checagem(monkeypatch, nota, fora, 1)
    indice: IndiceEscrita = _IndiceSemEntidade()  # type: ignore[assignment]

    resultado = gerar_notas_entidade(indice, layout, {ENTIDADE})

    assert SEGREDO not in "".join(d.message for d in resultado.avisos)
    assert fora.read_text(encoding="utf-8") == EXTERNA  # nada foi escrito pelo link
    assert not list(fora.parent.glob("*.tmp"))


def test_nota_regular_continua_com_o_titulo_lido(tmp_path: Path) -> None:
    layout, _, _ = _preparar(tmp_path)

    assert entidades._titulo_da_nota_existente(layout, ENTIDADE) == "Titulo Legitimo"


def test_nota_acima_do_limite_nao_e_lida(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout, _, _ = _preparar(tmp_path)
    monkeypatch.setattr(entidades.limites, "MAX_NOTA_BYTES", 10)

    assert entidades._titulo_da_nota_existente(layout, ENTIDADE) is None


def test_nota_que_cresce_alem_do_limite_durante_a_leitura_e_descartada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, nota, _ = _preparar(tmp_path)
    tamanho = nota.stat().st_size
    monkeypatch.setattr(entidades.limites, "MAX_NOTA_BYTES", tamanho + 4)
    original = _Pinned.lstat
    chamadas = {"total": 0}

    def lstat(self: _Pinned, name: str) -> os.stat_result | None:
        visto = original(self, name)
        chamadas["total"] += 1
        if chamadas["total"] == 1:  # depois da checagem de tamanho, antes da abertura
            with nota.open("ab") as arquivo:
                arquivo.write(b"x" * 100)
        return visto

    monkeypatch.setattr(_Pinned, "lstat", lstat)

    assert entidades._titulo_da_nota_existente(layout, ENTIDADE) is None
