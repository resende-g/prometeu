"""``gerar_notas_entidade`` com teto: o índice só entrega o teto e a nota diz "e mais N"."""

from pathlib import Path

import pytest

from prometeu.graph.entidades import gerar_notas_entidade
from prometeu.graph.store import IndiceEscrita, abrir_escrita
from prometeu.vault.layout import VaultLayout

ENTIDADE = "norma-lei-1"


def _indice_com_citacoes(tmp_path: Path, quantas: int) -> IndiceEscrita:
    indice = abrir_escrita(tmp_path / "indice.sqlite")
    conexao = indice.conexao
    conexao.execute(
        "INSERT INTO nos (id, tipo, titulo, arquivo_id) VALUES (?, 'norma', 'Lei 1', NULL)",
        (ENTIDADE,),
    )
    cursor = conexao.execute(
        "INSERT INTO arquivos (caminho, mtime_ns, tamanho, sha256, origem) "
        "VALUES ('prometeu/documentos/a.md', 0, 0, ?, 'usuario')",
        ("0" * 64,),
    )
    for numero in range(1, quantas + 1):
        for inicio in (0, 10):  # a mesma ocorrência gravada duas vezes
            conexao.execute(
                "INSERT INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, inicio, "
                "fim, regra, regra_versao, prometeu_versao) "
                "VALUES ('doc-aaaaaaaa', ?, 'cita', ?, ?, ?, ?, 'r', 1, '0')",
                (ENTIDADE, cursor.lastrowid, f"doc-aaaaaaaa#^p-{numero:04d}", inicio, inicio + 1),
            )
    return indice


def test_so_o_teto_sai_do_indice_e_o_resto_vira_e_mais_n(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    layout = VaultLayout(vault)
    layout.ensure()
    indice = _indice_com_citacoes(tmp_path, 50)
    entregues: list[int] = []
    original = IndiceEscrita.citacoes_da_entidade

    def espiar(
        self: IndiceEscrita, id_no: str, limite: int | None = None
    ) -> tuple[tuple[str, str], ...]:
        achadas = original(self, id_no, limite=limite)
        entregues.append(len(achadas))
        return achadas

    monkeypatch.setattr(IndiceEscrita, "citacoes_da_entidade", espiar)
    try:
        resultado = gerar_notas_entidade(indice, layout, {ENTIDADE}, max_citado_em=3)
    finally:
        indice.fechar()

    assert entregues == [3]  # nada além do teto foi materializado
    assert resultado.escritas == ("prometeu/normas/lei-1.md",)
    texto = (vault / "prometeu" / "normas" / "lei-1.md").read_text(encoding="utf-8")
    assert texto.count("[[prometeu/documentos/a") == 3
    assert "… e mais 47" in texto
    assert "^p-0001" in texto
    assert "^p-0004" not in texto


def test_dentro_do_teto_nao_tem_e_mais(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    layout = VaultLayout(vault)
    layout.ensure()
    indice = _indice_com_citacoes(tmp_path, 3)
    try:
        gerar_notas_entidade(indice, layout, {ENTIDADE}, max_citado_em=3)
    finally:
        indice.fechar()

    texto = (vault / "prometeu" / "normas" / "lei-1.md").read_text(encoding="utf-8")
    assert texto.count("[[prometeu/documentos/a") == 3
    assert "e mais" not in texto
