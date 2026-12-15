"""Indexador incremental (G10): arquitetura, seção 5, passos 1 a 7 e 9.

Cada teste monta um vault sintético em ``tmp_path``, indexa e confere o índice por consultas
``mode=ro``. Nenhum texto real; o canário e os testes de segurança vivem em ``tests/security``.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_dump import dump_canonico

from prometeu.document.contracts import GraphIndexError
from prometeu.graph.modelo import LimitesIndice
from prometeu.vault.layout import VaultLayout

DB = Path(".prometeu") / "indice.sqlite"


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    VaultLayout(vault).ensure()
    return vault


def _nota(vault: Path, nome: str, texto: str) -> Path:
    destino = vault / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8", newline="\n")
    return destino


def _doc(vault: Path, doc_id: str, titulo: str, corpo: str, nome: str | None = None) -> Path:
    texto = (
        f"---\nprometeu: 1\ntipo: documento\nid: {doc_id}\ntitulo: {titulo}\n---\n"
        f"# {titulo}\n\n{corpo} ^p-0001\n"
    )
    return _nota(vault, f"prometeu/documentos/{nome or doc_id}.md", texto)


def _sql(vault: Path, sql: str, *params: object) -> list[tuple[Any, ...]]:
    conexao = sqlite3.connect(f"file:{(vault / DB).as_posix()}?mode=ro", uri=True)
    try:
        return conexao.execute(sql, params).fetchall()
    finally:
        conexao.close()


def _geracao(vault: Path) -> int:
    return int(_sql(vault, "SELECT valor FROM meta WHERE chave = 'geracao'")[0][0])


def _ids_documentos(vault: Path) -> list[str]:
    return [
        linha[0] for linha in _sql(vault, "SELECT id FROM nos WHERE tipo = 'documento' ORDER BY id")
    ]


def _linkas(vault: Path) -> list[tuple[str, str]]:
    return [
        (linha[0], linha[1])
        for linha in _sql(
            vault,
            "SELECT origem, destino FROM arestas WHERE tipo = 'linka' ORDER BY origem, destino",
        )
    ]


def _diagnosticos(vault: Path, codigo: str) -> int:
    return int(
        _sql(vault, "SELECT COALESCE(SUM(contagem), 0) FROM diagnosticos WHERE codigo = ?", codigo)[
            0
        ][0]
    )


def _codigos(resultado: Any) -> list[str]:
    return [aviso.code for aviso in resultado]


def _sem_pontas_soltas(vault: Path) -> None:
    from prometeu.graph.store import abrir_escrita

    with abrir_escrita(vault / DB) as indice:
        assert indice.arestas_sem_no() == ()
        faltando = indice.conexao.execute(
            "SELECT COUNT(*) FROM sinapses s "
            "WHERE NOT EXISTS (SELECT 1 FROM nos WHERE id = s.origem)"
        ).fetchone()[0]
        assert faltando == 0


# --- passo 4: detecção ------------------------------------------------------------------------


def test_sem_mudanca_nao_reescreve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from prometeu.graph.indexer import indexar_vault
    from prometeu.graph.store import IndiceEscrita

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Primeira", "Texto da primeira, art. 7º da Lei 13.709/2018.")
    _doc(vault, "doc-bbbbbbbb", "Segunda", "Texto da segunda.")
    _nota(vault, "Minha nota.md", "# Minha nota\n\nTexto livre.\n")

    primeira = indexar_vault(vault)
    assert (primeira.novos, primeira.alterados, primeira.removidos) == (3, 0, 0)
    assert primeira.inalterados == 0
    assert not primeira.reconstruido
    geracao = _geracao(vault)
    assert geracao >= 3
    antes = dump_canonico(vault / DB)

    escritas: list[int] = []
    original = IndiceEscrita.transacao

    def espiao(self: IndiceEscrita) -> Any:
        escritas.append(1)
        return original(self)

    monkeypatch.setattr(IndiceEscrita, "transacao", espiao)
    segunda = indexar_vault(vault)

    assert (segunda.novos, segunda.alterados, segunda.removidos) == (0, 0, 0)
    assert segunda.inalterados == 5  # 3 notas + as 2 notas de entidade do passo 8 (G11)
    assert list(segunda) == []
    assert escritas == []  # nenhuma transação aberta: nada reescrito
    assert _geracao(vault) == geracao
    assert dump_canonico(vault / DB) == antes


def test_toque_sem_mudar_o_conteudo_so_atualiza_mtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    from prometeu.graph.indexer import indexar_vault
    from prometeu.graph.store import IndiceEscrita

    vault = _vault(tmp_path)
    nota = _nota(vault, "Nota.md", "# Nota\n\nTexto.\n")
    indexar_vault(vault)
    geracao = _geracao(vault)
    antigo = nota.stat().st_mtime_ns
    os.utime(nota, ns=(antigo + 5_000_000_000, antigo + 5_000_000_000))

    parseadas: list[str] = []
    original = IndiceEscrita.apagar_derivado

    def espiao(self: IndiceEscrita, arquivo_id: int) -> Any:
        parseadas.append("apagou")
        return original(self, arquivo_id)

    monkeypatch.setattr(IndiceEscrita, "apagar_derivado", espiao)
    resultado = indexar_vault(vault)

    assert (resultado.novos, resultado.alterados, resultado.inalterados) == (0, 0, 1)
    assert parseadas == []  # o hash é igual: o derivado não foi refeito
    assert _sql(vault, "SELECT mtime_ns FROM arquivos")[0][0] == nota.stat().st_mtime_ns
    assert _geracao(vault) == geracao


def test_rebuild_muda_geracao(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Primeira", "Texto, art. 7º da Lei 13.709/2018.")
    _nota(vault, "Minha nota.md", "# Minha nota\n\nVeja [[Ausente]].\n")
    indexar_vault(vault)
    geracao = _geracao(vault)
    antes = dump_canonico(vault / DB)

    resultado = indexar_vault(vault, reconstruir=True)

    sobras = [p.name for p in (vault / ".prometeu").iterdir() if p.suffix in (".tmp", ".new")]
    assert sobras == []
    assert not (vault / ".prometeu" / "indice.sqlite-wal").exists()
    assert resultado.reconstruido
    assert _codigos(resultado).count("INDEX_SCHEMA_REBUILT") == 1
    assert _geracao(vault) > geracao  # leitores e cursores antigos percebem a troca
    assert resultado.geracao == _geracao(vault)
    assert dump_canonico(vault / DB) == antes  # mesmo conteúdo


@pytest.mark.parametrize(
    "chave", ["esquema_versao", "prometeu_versao", "regras"], ids=["esquema", "prometeu", "regras"]
)
def test_versao_diferente_reconstroi_com_aviso(tmp_path: Path, chave: str) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Primeira", "Texto.")
    indexar_vault(vault)
    antes = dump_canonico(vault / DB)
    conexao = sqlite3.connect(vault / DB)
    conexao.execute("UPDATE meta SET valor = ? WHERE chave = ?", ("versao-velha", chave))
    conexao.commit()
    conexao.close()

    resultado = indexar_vault(vault)

    assert _codigos(resultado).count("INDEX_SCHEMA_REBUILT") == 1
    assert dump_canonico(vault / DB) == antes  # o meta volta ao valor do código
    assert _codigos(indexar_vault(vault)) == []  # e a passada seguinte é incremental


def test_primeira_indexacao_nao_avisa_reconstrucao(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Primeira", "Texto.")

    resultado = indexar_vault(vault)

    assert "INDEX_SCHEMA_REBUILT" not in _codigos(resultado)
    meta = dict(_sql(vault, "SELECT chave, valor FROM meta"))
    regras = json.loads(meta["regras"])
    assert {"estrutura", "links", "tags", "urls", "normas", "julgados"} <= set(regras)
    assert meta["atualizado_em"]


# --- passo 5: edição, renomeação, remoção ------------------------------------------------------


def test_edicao_refaz_so_a_nota_editada(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    editada = _doc(vault, "doc-aaaaaaaa", "Primeira", "Cita o art. 7º da Lei 13.709/2018.")
    _doc(vault, "doc-bbbbbbbb", "Segunda", "Cita o art. 7º da Lei 13.709/2018 também.")
    indexar_vault(vault)
    origens = {linha[0] for linha in _sql(vault, "SELECT origem FROM sinapses WHERE tipo = 'cita'")}
    assert origens == {"doc-aaaaaaaa", "doc-bbbbbbbb"}
    geracao = _geracao(vault)

    _doc(vault, "doc-aaaaaaaa", "Primeira editada", "Agora sem citação nenhuma.")
    resultado = indexar_vault(vault)

    assert (resultado.novos, resultado.alterados, resultado.removidos) == (0, 1, 0)
    assert resultado.inalterados == 3  # o outro documento e as 2 notas de entidade (G11)
    assert _sql(vault, "SELECT titulo FROM nos WHERE id = 'doc-aaaaaaaa'") == [
        ("Primeira editada",)
    ]
    assert _geracao(vault) > geracao
    # a sinapse do documento editado sumiu; a do outro permanece
    origens = {linha[0] for linha in _sql(vault, "SELECT origem FROM sinapses WHERE tipo = 'cita'")}
    assert origens == {"doc-bbbbbbbb"}
    assert editada.exists()
    _sem_pontas_soltas(vault)


def test_renomear_remove_o_antigo_e_cria_o_novo(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    antigo = _nota(vault, "Antiga.md", "# Antiga\n\nTexto.\n")
    indexar_vault(vault)
    antigo.rename(vault / "Nova.md")

    resultado = indexar_vault(vault)

    assert (resultado.novos, resultado.removidos) == (1, 1)
    assert [linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")] == ["Nova.md"]
    assert [
        linha[0] for linha in _sql(vault, "SELECT titulo FROM nos WHERE tipo = 'documento'")
    ] == [
        "Nova"  # nota do usuário: o título é o nome do arquivo
    ]
    _sem_pontas_soltas(vault)


def test_remocao_apaga_o_derivado_e_as_entidades_orfas(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    cita = _doc(vault, "doc-aaaaaaaa", "Cita", "Veja o art. 7º da Lei 13.709/2018.")
    _doc(vault, "doc-bbbbbbbb", "Neutra", "Sem citação.")
    indexar_vault(vault)
    assert _sql(vault, "SELECT COUNT(*) FROM nos WHERE tipo = 'norma'")[0][0] >= 1
    assert _sql(vault, "SELECT COUNT(*) FROM trechos_fts")[0][0] >= 1

    cita.unlink()
    resultado = indexar_vault(vault)

    assert (resultado.novos, resultado.alterados, resultado.removidos) == (0, 0, 1)
    # as notas de entidade (órfãs, nunca apagadas: P8) também são notas do índice (G11)
    assert [i for i in _ids_documentos(vault) if i.startswith("doc-")] == ["doc-bbbbbbbb"]
    assert _sql(vault, "SELECT COUNT(*) FROM nos WHERE tipo = 'norma'")[0][0] == 0  # órfã
    assert _sql(vault, "SELECT COUNT(*) FROM sinapses WHERE origem = 'doc-aaaaaaaa'")[0][0] == 0
    assert _sql(vault, "SELECT COUNT(*) FROM arestas WHERE origem LIKE 'doc-aaaaaaaa%'")[0][0] == 0
    assert (
        _sql(vault, "SELECT COUNT(*) FROM trechos_fts WHERE trechos_fts MATCH 'citacao'")[0][0] == 1
    )  # só a nota restante (sem diacrítico)
    _sem_pontas_soltas(vault)


def test_sinapse_acumula_ocorrencias_e_documentos(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "A", "Cita o art. 7º da Lei 13.709/2018.")
    _doc(vault, "doc-bbbbbbbb", "B", "Cita o art. 7º da Lei 13.709/2018.")
    indexar_vault(vault)

    pesos = _sql(
        vault,
        "SELECT origem, ocorrencias, documentos FROM sinapses WHERE tipo = 'cita' ORDER BY origem",
    )
    assert [p[0] for p in pesos] == ["doc-aaaaaaaa", "doc-bbbbbbbb"]
    assert all(p[1] >= 1 and p[2] == 1 for p in pesos)


# --- falha de nota: vira aviso, nunca para o indexador ----------------------------------------


def test_nota_ruim_vira_aviso_e_as_outras_seguem(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Boa", "Texto bom.")
    ruim = _nota(vault, "Ruim.md", "# Ruim\n\nTexto.\n")
    ruim.write_bytes(b"\xff\xfe\x00 nao e UTF-8")

    resultado = indexar_vault(vault)

    assert _codigos(resultado).count("INDEX_NOTE_SKIPPED") == 1
    assert (resultado.novos, resultado.inalterados) == (2, 0)
    assert _ids_documentos(vault) == ["doc-aaaaaaaa"]
    assert _diagnosticos(vault, "INDEX_NOTE_SKIPPED") == 1
    assert "Ruim.md" in {linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")}

    segunda = indexar_vault(vault)  # a nota continua ruim e igual: não é relida nem reavisada
    assert list(segunda) == [] and segunda.inalterados == 2

    _nota(vault, "Ruim.md", "# Ruim consertada\n\nAgora sim.\n")
    terceira = indexar_vault(vault)
    assert (terceira.alterados, list(terceira)) == (1, [])
    assert len(_ids_documentos(vault)) == 2
    assert _diagnosticos(vault, "INDEX_NOTE_SKIPPED") == 0


def test_nota_que_deixa_de_ser_valida_perde_o_derivado_antigo(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    nota = _doc(vault, "doc-aaaaaaaa", "Vai quebrar", "Cita o art. 7º da Lei 13.709/2018.")
    _doc(vault, "doc-bbbbbbbb", "Outra", "Texto.")
    indexar_vault(vault)
    assert _sql(vault, "SELECT COUNT(*) FROM nos WHERE arquivo_id IS NOT NULL")[0][0] >= 4

    nota.write_bytes(b"---\nprometeu: 1\nsem fechamento do frontmatter\n")
    resultado = indexar_vault(vault)

    # + o aviso do passo 8: as duas entidades da nota perdida ficaram órfãs (G11, P8)
    assert _codigos(resultado) == ["INDEX_NOTE_SKIPPED", "INDEX_ENTITY_ORPHAN"]
    docs = [i for i in _ids_documentos(vault) if i.startswith("doc-")]
    assert docs == ["doc-bbbbbbbb"]  # fora do índice até ser corrigida
    assert _sql(vault, "SELECT COUNT(*) FROM nos WHERE tipo = 'norma'")[0][0] == 0
    assert _sql(vault, "SELECT COUNT(*) FROM sinapses WHERE origem = 'doc-aaaaaaaa'")[0][0] == 0
    _sem_pontas_soltas(vault)


def test_nota_maior_que_o_teto_vira_INDEX_LIMIT_sem_ser_lida(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Pequena.md", "# Pequena\n\nOk.\n")
    _nota(vault, "Grande.md", "# Grande\n\n" + "texto " * 200 + "\n")

    resultado = indexar_vault(vault, limites=LimitesIndice(max_nota_bytes=300))

    assert _codigos(resultado) == ["INDEX_LIMIT"]
    assert [
        linha[0] for linha in _sql(vault, "SELECT titulo FROM nos WHERE tipo = 'documento'")
    ] == ["Pequena"]
    assert indexar_vault(vault, limites=LimitesIndice(max_nota_bytes=300)).inalterados == 2


def test_regras_acima_do_orcamento_de_tempo_viram_INDEX_LIMIT(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prometeu.graph import indexer

    vault = _vault(tmp_path)
    _nota(vault, "Lenta.md", "# Lenta\n\nTexto.\n")
    relogio = iter(range(0, 1000, 5))  # cada leitura do relógio avança 5 s
    monkeypatch.setattr(indexer, "_agora", lambda: float(next(relogio)))

    resultado = indexer.indexar_vault(vault, limites=LimitesIndice(orcamento_regras_s=2.0))

    assert _codigos(resultado) == ["INDEX_LIMIT"]
    assert _ids_documentos(vault) == []


# --- passo 6: resolução de links ---------------------------------------------------------------


def test_link_quebrado_e_consertado_ao_criar_a_nota_alvo(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    origem = _nota(vault, "Origem.md", "# Origem\n\nVeja [[Destino]] e [[Outro]].\n")
    primeira = indexar_vault(vault)
    assert _codigos(primeira).count("LINK_TARGET_MISSING") >= 1
    assert _diagnosticos(vault, "LINK_TARGET_MISSING") == 2
    assert _linkas(vault) == []

    _nota(vault, "pasta/Destino.md", "# Destino\n\nTexto.\n")
    segunda = indexar_vault(vault)

    assert (segunda.novos, segunda.alterados) == (1, 0)  # a Origem não foi relida
    assert _diagnosticos(vault, "LINK_TARGET_MISSING") == 1  # só [[Outro]]
    ligacoes = _linkas(vault)
    assert len(ligacoes) == 1
    assert ligacoes[0][0].startswith("nota-") and ligacoes[0][1].startswith("nota-")
    assert _sql(vault, "SELECT ocorrencias, documentos FROM sinapses WHERE tipo = 'linka'") == [
        (1, 1)
    ]
    _sem_pontas_soltas(vault)

    (vault / "pasta" / "Destino.md").unlink()
    terceira = indexar_vault(vault)
    assert terceira.removidos == 1
    assert _linkas(vault) == []
    assert _diagnosticos(vault, "LINK_TARGET_MISSING") == 2
    assert _sql(vault, "SELECT COUNT(*) FROM sinapses WHERE tipo = 'linka'")[0][0] == 0
    assert origem.exists()
    _sem_pontas_soltas(vault)


def test_renomear_a_nota_alvo_reatribui_os_links(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Origem.md", "# Origem\n\nVeja [[Alvo velho]].\n")
    alvo = _nota(vault, "Alvo velho.md", "# Alvo velho\n\nTexto.\n")
    indexar_vault(vault)
    assert len(_linkas(vault)) == 1

    alvo.rename(vault / "Alvo novo.md")
    indexar_vault(vault)

    assert _linkas(vault) == []  # o link continua apontando para o nome antigo
    assert _diagnosticos(vault, "LINK_TARGET_MISSING") == 1
    _nota(vault, "Origem.md", "# Origem\n\nVeja [[Alvo novo]].\n")
    indexar_vault(vault)
    assert len(_linkas(vault)) == 1
    assert _diagnosticos(vault, "LINK_TARGET_MISSING") == 0


def test_nome_ambiguo_nao_liga_e_deixa_de_ser_ambiguo_ao_remover(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "A/Mesmo nome.md", "# A\n")
    segunda = _nota(vault, "B/Mesmo nome.md", "# B\n")
    _nota(vault, "Origem.md", "# Origem\n\nVeja [[Mesmo nome]] e [[b/mesmo NOME]].\n")

    resultado = indexar_vault(vault)

    assert _codigos(resultado).count("LINK_TARGET_AMBIGUOUS") == 1
    assert _diagnosticos(vault, "LINK_TARGET_AMBIGUOUS") == 1
    assert len(_linkas(vault)) == 1  # só o de caminho exato (sem distinguir maiúsculas)

    segunda.unlink()
    indexar_vault(vault)
    assert _diagnosticos(vault, "LINK_TARGET_AMBIGUOUS") == 0
    assert _diagnosticos(vault, "LINK_TARGET_MISSING") == 1  # o [[b/mesmo NOME]] sumiu
    assert len(_linkas(vault)) == 1


def test_caminho_exato_vence_o_nome_unico(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Nota.md", "# Raiz\n")
    _nota(vault, "pasta/Nota.md", "# Dentro\n")
    _nota(vault, "Origem.md", "# Origem\n\nVeja [[Nota]] e [[pasta/Nota]].\n")

    resultado = indexar_vault(vault)

    assert "LINK_TARGET_AMBIGUOUS" not in _codigos(resultado)  # "Nota" é o caminho exato da raiz
    assert len(_linkas(vault)) == 2


def test_link_para_secao_e_bloco_da_nota_alvo(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Alvo", "Texto do alvo.", nome="Alvo")
    _nota(
        vault,
        "Origem.md",
        "# Origem\n\nVeja [[Alvo#Alvo]], [[Alvo#^p-0001]], [[Alvo#Inexistente]] e [[Alvo]].\n",
    )

    indexar_vault(vault)

    destinos = sorted(destino for _, destino in _linkas(vault))
    assert "doc-aaaaaaaa#^p-0001" in destinos  # bloco
    assert "doc-aaaaaaaa#s-0001" in destinos  # seção pelo título
    assert destinos.count("doc-aaaaaaaa") == 2  # sem âncora e âncora que não existe
    _sem_pontas_soltas(vault)


def test_edicao_do_alvo_reajusta_os_links_com_ancora(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Alvo.md", "# Alvo\n\n## Detalhe\n\nTexto.\n")
    _nota(vault, "Origem.md", "# Origem\n\nVeja [[Alvo#Detalhe]].\n")
    indexar_vault(vault)
    assert any(destino.endswith("#s-0002") for _, destino in _linkas(vault))

    _nota(vault, "Alvo.md", "# Alvo\n\n## Novo\n\nTexto.\n\n## Detalhe\n\nMais.\n")
    indexar_vault(vault)

    assert any(destino.endswith("#s-0003") for _, destino in _linkas(vault))
    _sem_pontas_soltas(vault)


def test_link_externo_e_para_a_propria_nota_nao_geram_aviso(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(
        vault,
        "Origem.md",
        "# Origem\n\n## Fim\n\nVeja [site](https://exemplo.invalid/x) e [[#Fim]].\n",
    )

    resultado = indexar_vault(vault)

    assert _codigos(resultado) == []
    destinos = [destino for _, destino in _linkas(vault)]
    assert len(destinos) == 1 and "#s-" in destinos[0]  # [[#Fim]] liga à seção da própria nota


def test_link_relativo_com_ponto_resolve_a_partir_da_pasta_da_nota(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "a/irma.md", "# Irmã\n")
    _nota(vault, "b/irma.md", "# Outra\n")
    _nota(
        vault,
        "a/Origem.md",
        "# Origem\n\nVeja [x](./irma.md), [y](../b/irma.md), [z](../../fora.md).\n",
    )

    resultado = indexar_vault(vault)

    assert len(_linkas(vault)) == 2
    assert _codigos(resultado).count("LINK_TARGET_MISSING") == 1


# --- passo 3: varredura ----------------------------------------------------------------------


def test_ignorados_fixos_ocultos_e_so_md(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Visivel.md", "# Visível\n")
    _nota(vault, "pasta/Dentro.md", "# Dentro\n")
    for ignorado in (
        ".obsidian/config.md",
        ".trash/velha.md",
        ".git/x.md",
        ".prometeu/qualquer.md",
        "prometeu/_entrada/entrada.md",
        "prometeu/anexos/doc/anexo.md",
        ".oculta.md",
        "pasta/.oculta.md",
        "pasta/.Dentro.md.0123456789ab.tmp",
        "texto.txt",
        "pasta/imagem.png",
        "sem-extensao",
    ):
        _nota(vault, ignorado, "# Não entra\n")

    resultado = indexar_vault(vault)

    assert resultado.novos == 2
    assert [linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")] == [
        "Visivel.md",
        "pasta/Dentro.md",
    ]
    assert list(resultado) == []


def test_arquivo_ignorar_do_usuario(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Publica.md", "# Pública\n")
    _nota(vault, "privado/Segredo.md", "# Segredo\n")
    _nota(vault, "privado/fundo/Outro.md", "# Outro\n")
    _nota(vault, "Rascunho.rascunho.md", "# Rascunho\n")
    _nota(vault, "Diario/2026.md", "# Diário\n")
    _nota(vault, ".prometeu/ignorar", "# notas privadas\n\nprivado/*\n*.rascunho.md\n  Diario/  \n")

    indexar_vault(vault)

    assert [linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")] == ["Publica.md"]

    # tirar o padrão traz as notas de volta; pôr de novo as retira do índice (privacidade)
    _nota(vault, ".prometeu/ignorar", "privado/*\n")
    indexar_vault(vault)
    assert [linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")] == [
        "Diario/2026.md",
        "Publica.md",
        "Rascunho.rascunho.md",
    ]
    _nota(vault, ".prometeu/ignorar", "*\n")
    resultado = indexar_vault(vault)
    assert resultado.removidos == 3
    assert _sql(vault, "SELECT COUNT(*) FROM nos")[0][0] == 0


def test_so_a_nota_com_link_simbolico_e_pulada(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    fora = tmp_path / "fora"
    fora.mkdir()
    (fora / "segredo.md").write_text("# Segredo\n", encoding="utf-8")
    (fora / "pasta-secreta").mkdir()
    (fora / "pasta-secreta" / "x.md").write_text("# X\n", encoding="utf-8")
    _nota(vault, "Dentro.md", "# Dentro\n")
    try:
        (vault / "Ligada.md").symlink_to(fora / "segredo.md")
        (vault / "pasta-ligada").symlink_to(fora / "pasta-secreta", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink sem privilégio nesta plataforma")

    resultado = indexar_vault(vault)

    assert _codigos(resultado).count("INDEX_NOTE_SKIPPED") == 2
    assert [linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")] == ["Dentro.md"]


# --- passo 1: trava ---------------------------------------------------------------------------


def test_trava_ocupada_recusa_com_INDEX_LOCKED_e_nao_escreve(tmp_path: Path) -> None:
    from prometeu.graph.indexer import TravaIndice, indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Primeira.md", "# Primeira\n")
    indexar_vault(vault)
    _nota(vault, "Segunda.md", "# Segunda\n")

    trava = TravaIndice(vault)
    trava.adquirir()
    try:
        with pytest.raises(GraphIndexError) as erro:
            indexar_vault(vault)
        with pytest.raises(GraphIndexError) as outra:
            TravaIndice(vault).adquirir()
    finally:
        trava.liberar()

    assert erro.value.code == outra.value.code == "INDEX_LOCKED"
    assert erro.value.exit_code == 8
    assert _sql(vault, "SELECT COUNT(*) FROM arquivos")[0][0] == 1
    assert indexar_vault(vault).novos == 1  # solta a trava, a passada seguinte funciona


def test_trava_e_solta_quando_a_passada_falha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prometeu.graph import indexer

    vault = _vault(tmp_path)
    _nota(vault, "Nota.md", "# Nota\n")

    def falha(*_: object, **__: object) -> None:
        raise RuntimeError("falha de teste")

    monkeypatch.setattr(indexer, "_processar_arquivo", falha)
    with pytest.raises(RuntimeError):
        indexer.indexar_vault(vault)
    monkeypatch.undo()

    assert indexer.indexar_vault(vault).novos == 1  # a trava não ficou presa


def test_trava_como_gerenciador_de_contexto(tmp_path: Path) -> None:
    from prometeu.graph.indexer import TravaIndice

    vault = _vault(tmp_path)
    with TravaIndice(vault):
        with pytest.raises(GraphIndexError):
            TravaIndice(vault).adquirir()
    with TravaIndice(vault):
        pass


def test_indice_adulterado_sem_rebuild_nao_e_apagado(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, "Nota.md", "# Nota\n")
    indexar_vault(vault)
    conexao = sqlite3.connect(vault / DB)
    conexao.execute("CREATE TRIGGER t AFTER INSERT ON meta BEGIN SELECT 1; END")
    conexao.commit()
    conexao.close()
    bytes_antes = (vault / DB).read_bytes()

    with pytest.raises(GraphIndexError) as erro:
        indexar_vault(vault)

    assert erro.value.code == "INDEX_CORRUPT"
    assert (vault / DB).read_bytes() == bytes_antes
    assert indexar_vault(vault, reconstruir=True).reconstruido  # só o --rebuild reconstrói


# --- identidade: ids duplicados ----------------------------------------------------------------


def test_id_duplicado_a_primeira_em_ordem_de_caminho_fica_com_o_id(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    original = _doc(vault, "doc-aaaaaaaa", "Original", "Texto.", nome="b-original")
    copia = _doc(vault, "doc-aaaaaaaa", "Original", "Texto.", nome="c-copia")
    resultado = indexar_vault(vault)

    assert _codigos(resultado).count("INDEX_ID_DUPLICATE") == 1
    ids = _ids_documentos(vault)
    assert "doc-aaaaaaaa" in ids and len(ids) == 2
    dono = _sql(
        vault,
        "SELECT a.caminho FROM nos n JOIN arquivos a ON a.id = n.arquivo_id WHERE n.id = ?",
        "doc-aaaaaaaa",
    )
    assert dono == [("prometeu/documentos/b-original.md",)]
    assert original.exists() and copia.exists()

    # um arquivo que ordena antes passa a ser o dono; o antigo dono perde o id
    _doc(vault, "doc-aaaaaaaa", "Original", "Texto.", nome="a-primeira")
    indexar_vault(vault)
    dono = _sql(
        vault,
        "SELECT a.caminho FROM nos n JOIN arquivos a ON a.id = n.arquivo_id WHERE n.id = ?",
        "doc-aaaaaaaa",
    )
    assert dono == [("prometeu/documentos/a-primeira.md",)]
    assert _diagnosticos(vault, "INDEX_ID_DUPLICATE") == 2

    # ao remover o dono, o próximo em ordem de caminho assume o id
    (vault / "prometeu/documentos/a-primeira.md").unlink()
    indexar_vault(vault)
    dono = _sql(
        vault,
        "SELECT a.caminho FROM nos n JOIN arquivos a ON a.id = n.arquivo_id WHERE n.id = ?",
        "doc-aaaaaaaa",
    )
    assert dono == [("prometeu/documentos/b-original.md",)]
    assert _diagnosticos(vault, "INDEX_ID_DUPLICATE") == 1
    _sem_pontas_soltas(vault)


def test_nota_de_entidade_nao_toma_o_id_da_entidade(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Cita", "Veja o art. 7º da Lei 13.709/2018.")
    _nota(
        vault,
        "prometeu/normas/lei-13709-2018-art-7.md",
        "---\nprometeu: 1\ntipo: norma\nid: norma-lei-13709-2018-art-7\ntitulo: Lei\n---\n# Lei\n",
    )

    resultado = indexar_vault(vault)

    # a nota sem `gerado_sha256` não é "gerada": o passo 8 não a reescreve e avisa (G11)
    assert _codigos(resultado) == ["INDEX_ENTITY_NOTE_EDITED"]
    assert _sql(vault, "SELECT tipo FROM nos WHERE id = 'norma-lei-13709-2018-art-7'") == [
        ("norma",)
    ]  # o id da entidade continua sendo da entidade
    assert _sql(  # a nota do usuário segue como estava; a da norma-mãe é gerada (G11)
        vault,
        "SELECT caminho, origem FROM arquivos WHERE caminho LIKE 'prometeu/normas/%' "
        "ORDER BY caminho",
    ) == [
        ("prometeu/normas/lei-13709-2018-art-7.md", "entidade"),
        ("prometeu/normas/lei-13709-2018.md", "entidade"),
    ]
    _sem_pontas_soltas(vault)


def test_nota_gravada_pelo_proprio_indexador_nunca_fica_no_vault(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", "Cita", "Veja o art. 7º da Lei 13.709/2018.")
    _nota(vault, "Nota.md", "# Nota\n")
    antes = sorted(
        (p.relative_to(vault).as_posix(), p.stat().st_mtime_ns, p.stat().st_size)
        for p in vault.rglob("*")
        if p.is_file() and ".prometeu" not in p.parts
    )

    indexar_vault(vault)
    indexar_vault(vault, reconstruir=True)

    depois = sorted(
        (p.relative_to(vault).as_posix(), p.stat().st_mtime_ns, p.stat().st_size)
        for p in vault.rglob("*")
        if p.is_file() and ".prometeu" not in p.parts
    )
    # o indexador só escreve em .prometeu/ e nas notas de entidade (G11): o que já existia
    # fica como estava e o que apareceu está nas 5 pastas de entidade
    assert [linha for linha in depois if linha in antes] == antes
    novas = [linha[0] for linha in depois if linha not in antes]
    assert novas and all(
        caminho.startswith(
            tuple(f"prometeu/{p}/" for p in ("normas", "julgados", "orgaos", "obras", "pessoas"))
        )
        for caminho in novas
    )


def test_vault_inexistente_e_recusado(tmp_path: Path) -> None:
    from prometeu.document.contracts import InputError
    from prometeu.graph.indexer import indexar_vault

    with pytest.raises(InputError) as erro:
        indexar_vault(tmp_path / "nao-existe")

    assert erro.value.code == "VAULT_NOT_FOUND"


# --- ``somente`` (``--watch``), leitura que falha e códigos -----------------------------------


def test_somente_so_processa_o_que_tem_a_assinatura_pedida(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault, varrer_vault

    vault = _vault(tmp_path)
    _nota(vault, "Estavel.md", "# Estável\n")
    _nota(vault, "Escrevendo.md", "# Escrevendo\n")
    assinaturas = dict(varrer_vault(vault).arquivos)

    primeira = indexar_vault(vault, somente={"Estavel.md": assinaturas["Estavel.md"]})

    assert (primeira.novos, primeira.adiados) == (1, 1)
    assert [linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")] == ["Estavel.md"]
    segunda = indexar_vault(vault, somente={"Escrevendo.md": (1, 1)})  # assinatura que não bate
    assert (segunda.novos, segunda.adiados, segunda.inalterados) == (0, 1, 1)
    terceira = indexar_vault(vault, somente=assinaturas)
    assert (terceira.novos, terceira.adiados) == (1, 0)


def test_arquivo_que_some_entre_a_varredura_e_a_leitura_vira_aviso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prometeu.graph import indexer

    vault = _vault(tmp_path)
    _nota(vault, "Fica.md", "# Fica\n")
    sumida = _nota(vault, "Some.md", "# Some\n")
    indexer.indexar_vault(vault)
    _nota(vault, "Some.md", "# Some editada\n")
    original = indexer._ler_arquivo

    def le_ou_falha(caminho: Path, maximo: int) -> tuple[bytes, tuple[int, int]]:
        if caminho == sumida:
            raise indexer._ArquivoIlegivel
        return original(caminho, maximo)

    monkeypatch.setattr(indexer, "_ler_arquivo", le_ou_falha)
    resultado = indexer.indexar_vault(vault)

    assert _codigos(resultado) == ["INDEX_NOTE_SKIPPED"]
    assert [linha[0] for linha in _sql(vault, "SELECT caminho FROM arquivos")] == ["Fica.md"]


def test_codigos_do_indexador_estao_registrados_e_documentados() -> None:
    from prometeu.document.codes import NEW_ERROR_CODES, NEW_WARNING_CODES

    novos = {"INDEX_FILE_CHANGED", "INDEX_ID_DUPLICATE", "LINK_TARGET_AMBIGUOUS"}
    assert novos <= NEW_WARNING_CODES
    assert not novos & set(NEW_ERROR_CODES)
    guia = (Path(__file__).resolve().parents[2] / "docs" / "guia-de-manutencao.md").read_text(
        encoding="utf-8"
    )
    assert all(f"`{codigo}`" in guia for codigo in novos)
