"""Notas de entidade pelo indexador (G11): arquitetura, seção 5, passo 8, e P8.

Cada teste monta um vault sintético em ``tmp_path``, indexa e confere as notas geradas e o
índice. Nenhum texto real; o canário só prova que texto de documento não vaza para logs nem
avisos.
"""

import logging
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_dump import dump_canonico

from prometeu.graph.modelo import LimitesIndice
from prometeu.markdown.exporter import SENTINEL, verify_generated_hash
from prometeu.vault.layout import VaultLayout

DB = Path(".prometeu") / "indice.sqlite"
NORMA = "prometeu/normas/lei-13709-2018-art-7.md"
PAI = "prometeu/normas/lei-13709-2018.md"
CITA = "Veja o art. 7º da Lei 13.709/2018."
CANARIO = "CANARIO_PROMETEU_NAO_VAZA_2026_12_14"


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


def _doc(vault: Path, doc_id: str, *paragrafos: str, titulo: str = "Doc", extra: str = "") -> Path:
    """Nota de documento com um parágrafo âncorado (``^p-0001``, ``^p-0002``…) por texto."""
    corpo = "\n\n".join(f"{texto} ^p-{n:04d}" for n, texto in enumerate(paragrafos, start=1))
    texto = (
        f"---\nprometeu: 1\ntipo: documento\nid: {doc_id}\ntitulo: {titulo}\n{extra}---\n"
        f"# {titulo}\n\n{corpo}\n"
    )
    return _nota(vault, f"prometeu/documentos/{doc_id}.md", texto)


def _sql(vault: Path, sql: str, *params: object) -> list[tuple[Any, ...]]:
    conexao = sqlite3.connect(f"file:{(vault / DB).as_posix()}?mode=ro", uri=True)
    try:
        return conexao.execute(sql, params).fetchall()
    finally:
        conexao.close()


def _codigos(resultado: Any) -> list[str]:
    return [aviso.code for aviso in resultado]


def _ler(vault: Path, relativo: str) -> str:
    return (vault / relativo).read_text(encoding="utf-8")


def _itens(texto: str) -> list[str]:
    return [linha for linha in texto.splitlines() if linha.startswith("- ")]


def _alias(item: str) -> str:
    return item.split("|")[1].split("]]")[0]


def _fotografia(vault: Path) -> dict[str, tuple[bytes, int]]:
    """Todo arquivo do vault fora de ``.prometeu/``: caminho → (bytes, mtime_ns)."""
    return {
        p.relative_to(vault).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in vault.rglob("*")
        if p.is_file() and ".prometeu" not in p.relative_to(vault).parts
    }


# --- testes que falham primeiro (plano G11) ----------


def test_entidade_nao_sobrescreve_editada(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", CITA)
    indexar_vault(vault)
    editado = _ler(vault, NORMA).replace("## Citado em", "## Citado em (meu)", 1)
    (vault / NORMA).write_bytes(editado.encode("utf-8"))
    _doc(vault, "doc-bbbbbbbb", CITA)  # muda o que a nota deveria dizer

    resultado = indexar_vault(vault)

    assert (vault / NORMA).read_bytes() == editado.encode("utf-8")  # nem um byte mudou
    avisos = [a for a in resultado if a.code == "INDEX_ENTITY_NOTE_EDITED"]
    assert len(avisos) == 1 and NORMA in avisos[0].message
    assert "doc-bbbbbbbb" not in _ler(vault, NORMA)
    assert not list((vault / ".prometeu").rglob("*.md"))  # nada trocado, nenhum backup


def test_citado_em_ordenado(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-bbbbbbbb", "Texto sem citação.", CITA, CITA)  # p-0002 e p-0003
    _doc(vault, "doc-aaaaaaaa", CITA)  # criado depois, mas ordena antes

    indexar_vault(vault)

    itens = _itens(_ler(vault, NORMA))
    assert [_alias(i) for i in itens] == [
        "doc-aaaaaaaa ^p-0001",
        "doc-bbbbbbbb ^p-0002",
        "doc-bbbbbbbb ^p-0003",
    ]
    assert itens[0].startswith("- [[prometeu/documentos/doc-aaaaaaaa#^p-0001|")
    # a norma-mãe (parte_de) é citada nos mesmos trechos
    assert [_alias(i) for i in _itens(_ler(vault, PAI))] == [
        "doc-aaaaaaaa ^p-0001",
        "doc-bbbbbbbb ^p-0002",
        "doc-bbbbbbbb ^p-0003",
    ]


# --- teto ----------


def test_citado_em_respeita_o_teto_e_diz_quantos_faltam(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    for numero in range(5):
        _doc(vault, f"doc-{numero:08x}", CITA)

    indexar_vault(vault, limites=LimitesIndice(max_citado_em=3))

    texto = _ler(vault, NORMA)
    assert [_alias(i) for i in _itens(texto)] == [f"doc-{n:08x} ^p-0001" for n in range(3)]
    assert "… e mais 2" in texto.splitlines()
    assert "doc-00000003" not in texto


# --- pasta por tipo ----------


def test_cada_tipo_vai_para_a_pasta_do_tipo_e_so_para_ela(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(
        vault,
        "prometeu/documentos/doc-aaaaaaaa.md",
        "---\nprometeu: 1\ntipo: documento\nid: doc-aaaaaaaa\ntitulo: Tudo\n"
        'autores: ["Maria Souza"]\n---\n'
        "# Tudo\n\n"
        "Veja o art. 7º da Lei 13.709/2018 ^p-0001\n\n"
        "O REsp 1.234.567/SP firmou tese e o STF decidiu. ^p-0002\n\n"
        "## Referências\n\n"
        "DINIZ, Maria Helena. **Direito Civil**. São Paulo: Saraiva, 2020. "
        "ISBN 978-85-472-0123-4. ^p-0003\n",
    )
    antes = set(_fotografia(vault))

    resultado = indexar_vault(vault)

    assert _codigos(resultado) == []
    pastas = {
        "norma": "normas",
        "julgado": "julgados",
        "orgao": "orgaos",
        "obra": "obras",
        "pessoa": "pessoas",
    }
    entidades = _sql(
        vault,
        "SELECT id, tipo FROM nos WHERE arquivo_id IS NULL AND tipo IN "
        "('norma','julgado','orgao','obra','pessoa') ORDER BY id",
    )
    assert {tipo for _, tipo in entidades} == set(pastas)  # os 5 tipos aparecem
    for id_entidade, tipo in entidades:
        nota = vault / "prometeu" / pastas[tipo] / (id_entidade.split("-", 1)[1] + ".md")
        assert nota.is_file(), id_entidade
        assert f"\nid: {id_entidade}\n" in nota.read_text(encoding="utf-8")
    novos = set(_fotografia(vault)) - antes
    assert novos == {f"prometeu/{pastas[t]}/{i.split('-', 1)[1]}.md" for i, t in entidades}


# --- índice == vault logo depois da passada (a nota gerada é saída; só a seção do usuário) ---


def test_nota_gerada_entra_no_indice_na_mesma_passada_como_entidade(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", CITA)

    primeira = indexar_vault(vault)

    assert (primeira.novos, primeira.alterados, primeira.removidos) == (1, 0, 0)  # só o documento
    linhas = _sql(vault, "SELECT caminho, sha256, origem FROM arquivos ORDER BY caminho")
    import hashlib

    for caminho, sha256, _ in linhas:
        assert sha256 == hashlib.sha256((vault / caminho).read_bytes()).hexdigest(), caminho
    assert {c: o for c, _, o in linhas if c.startswith("prometeu/normas/")} == {
        NORMA: "entidade",
        PAI: "entidade",
    }
    # nenhuma ocorrência saiu das notas de entidade: o "Citado em" não é lido (sem laço)
    gerado = _sql(
        vault,
        "SELECT COUNT(*) FROM arestas r JOIN arquivos a ON a.id = r.arquivo_id "
        "WHERE a.origem = 'entidade' AND r.tipo NOT IN ('contem')",
    )
    assert gerado == [(0,)]


def test_segunda_passada_nao_escreve_nada_nem_muda_o_indice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prometeu.graph.indexer import indexar_vault
    from prometeu.graph.store import IndiceEscrita

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", CITA, "O REsp 1.234.567/SP firmou tese.")
    _doc(vault, "doc-bbbbbbbb", CITA)
    indexar_vault(vault)
    fotografia = _fotografia(vault)
    dump = dump_canonico(vault / DB)
    geracao = _sql(vault, "SELECT valor FROM meta WHERE chave = 'geracao'")

    escritas: list[int] = []
    original = IndiceEscrita.transacao

    def espiao(self: IndiceEscrita) -> Any:
        escritas.append(1)
        return original(self)

    trocas: list[object] = []
    monkeypatch.setattr(IndiceEscrita, "transacao", espiao)
    monkeypatch.setattr(os, "replace", lambda *a, **k: trocas.append(a))
    monkeypatch.setattr(os, "link", lambda *a, **k: trocas.append(a))
    segunda = indexar_vault(vault)
    terceira = indexar_vault(vault)

    assert list(segunda) == [] and list(terceira) == []
    assert escritas == [] and trocas == []
    assert _fotografia(vault) == fotografia  # nem bytes nem mtime de nota alguma
    assert dump_canonico(vault / DB) == dump
    assert _sql(vault, "SELECT valor FROM meta WHERE chave = 'geracao'") == geracao
    assert (segunda.novos, segunda.alterados, segunda.removidos) == (0, 0, 0)
    notas = sum(1 for caminho in fotografia if caminho.endswith(".md"))
    assert notas > 2 and segunda.inalterados == notas  # documentos e notas de entidade


def test_regenerar_a_nota_atualiza_o_indice_e_a_proxima_passada_nao_muda_nada(
    tmp_path: Path,
) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", CITA)
    indexar_vault(vault)
    _doc(vault, "doc-bbbbbbbb", CITA)  # a nota existente precisa ser regenerada

    alterada = indexar_vault(vault)

    assert "doc-bbbbbbbb" in _ler(vault, NORMA)
    assert (alterada.novos, alterada.alterados) == (1, 0)
    dump = dump_canonico(vault / DB)
    fotografia = _fotografia(vault)
    seguinte = indexar_vault(vault)
    assert list(seguinte) == [] and dump_canonico(vault / DB) == dump
    assert _fotografia(vault) == fotografia


def test_citacao_na_secao_do_usuario_de_uma_entidade_converge_sem_laco(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", CITA)
    indexar_vault(vault)
    # o usuário cita a norma-mãe na própria seção "Notas" da nota do art. 7º
    (vault / NORMA).write_bytes(
        (vault / NORMA).read_bytes() + b"\nTrata da Lei 13.709/2018, em geral.\n"
    )

    indexar_vault(vault)

    pai = _ler(vault, PAI)
    assert any("(b-" in item and "lei-13709-2018-art-7" in item for item in _itens(pai))
    fotografia, dump = _fotografia(vault), dump_canonico(vault / DB)
    seguinte = indexar_vault(vault)
    assert list(seguinte) == []
    assert _fotografia(vault) == fotografia and dump_canonico(vault / DB) == dump


def test_copia_da_nota_de_entidade_avisa_id_duplicado_e_o_original_continua_o_dono(
    tmp_path: Path,
) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", CITA)
    indexar_vault(vault)
    original = (vault / NORMA).read_bytes()
    copia = vault / "prometeu" / "normas" / "copia-do-usuario.md"
    copia.write_bytes(original)

    resultado = indexar_vault(vault)

    duplicados = [a for a in resultado if a.code == "INDEX_ID_DUPLICATE"]
    assert len(duplicados) == 1 and "copia-do-usuario.md" in duplicados[0].message
    assert (vault / NORMA).read_bytes() == original  # a nota do caminho do id segue intacta
    assert copia.read_bytes() == original  # a cópia é do usuário: nunca reescrita
    assert _sql(vault, "SELECT COUNT(*) FROM nos WHERE id = 'norma-lei-13709-2018-art-7'") == [(1,)]
    assert _sql(  # o id perdido fica na âncora do diagnóstico
        vault,
        "SELECT d.ancora FROM diagnosticos d JOIN arquivos a ON a.id = d.arquivo_id "
        "WHERE d.codigo = 'INDEX_ID_DUPLICATE' AND a.caminho = ?",
        "prometeu/normas/copia-do-usuario.md",
    ) == [("norma-lei-13709-2018-art-7",)]
    assert list(indexar_vault(vault)) == []  # a passada seguinte não repete o aviso


def test_nota_do_usuario_no_nome_da_entidade_nunca_e_sobrescrita(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _nota(vault, NORMA, "# Minha nota sobre o art. 7º\n\nTexto meu.\n")
    _doc(vault, "doc-aaaaaaaa", CITA)

    resultado = indexar_vault(vault)

    assert (vault / NORMA).read_bytes() == "# Minha nota sobre o art. 7º\n\nTexto meu.\n".encode()
    avisos = [a for a in resultado if a.code == "INDEX_ENTITY_NOTE_EDITED"]
    assert len(avisos) == 1 and NORMA in avisos[0].message
    assert verify_generated_hash(_ler(vault, PAI))  # as outras entidades saem normalmente


# --- a seção do usuário é do usuário ----------


def test_edicao_na_secao_do_usuario_sobrevive_a_regeneracao_e_nao_avisa(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    _doc(vault, "doc-aaaaaaaa", CITA)
    indexar_vault(vault)
    texto = _ler(vault, NORMA).replace("## Notas\n", "## Notas\n\nMinha anotação.\n")
    (vault / NORMA).write_bytes(texto.encode("utf-8"))
    _doc(vault, "doc-bbbbbbbb", CITA)

    resultado = indexar_vault(vault)

    novo = _ler(vault, NORMA)
    assert list(resultado) == []
    assert "doc-bbbbbbbb" in novo and novo.endswith("## Notas\n\nMinha anotação.\n")
    assert verify_generated_hash(novo) and novo.count(SENTINEL) == 1
    # a anotação do usuário é indexada (P3), na mesma passada
    textos = _sql(
        vault,
        "SELECT n.titulo FROM nos n JOIN arquivos a ON a.id = n.arquivo_id "
        "WHERE a.caminho = ? AND n.tipo = 'trecho'",
        NORMA,
    )
    assert ("Minha anotação.",) in textos


# --- órfã (P8) ----------


def test_orfa_nunca_e_apagada_regenera_vazia_e_avisa_uma_vez(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    doc = _doc(vault, "doc-aaaaaaaa", CITA)
    indexar_vault(vault)
    texto = _ler(vault, NORMA).replace("## Notas\n", "## Notas\n\nMeu texto.\n")
    (vault / NORMA).write_bytes(texto.encode("utf-8"))
    indexar_vault(vault)
    doc.unlink()

    resultado = indexar_vault(vault)

    for relativo in (NORMA, PAI):  # as duas entidades ficaram sem citação
        nota = _ler(vault, relativo)
        assert "doc-aaaaaaaa" not in nota and "Nenhuma citação no momento." in nota
        assert verify_generated_hash(nota)
    assert _ler(vault, NORMA).endswith("## Notas\n\nMeu texto.\n")  # a seção do usuário fica
    orfas = [a for a in resultado if a.code == "INDEX_ENTITY_ORPHAN"]
    assert len(orfas) == 1 and orfas[0].count == 2  # um aviso por passada, com a contagem
    assert NORMA in orfas[0].message and PAI in orfas[0].message
    assert _sql(vault, "SELECT COUNT(*) FROM nos WHERE arquivo_id IS NULL") == [(0,)]
    # a passada seguinte não avisa de novo nem escreve
    fotografia = _fotografia(vault)
    assert list(indexar_vault(vault)) == []
    assert _fotografia(vault) == fotografia


def test_entidade_volta_a_ser_citada_e_a_nota_volta_a_listar(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    doc = _doc(vault, "doc-aaaaaaaa", CITA)
    indexar_vault(vault)
    doc.unlink()
    indexar_vault(vault)

    _doc(vault, "doc-cccccccc", CITA)
    resultado = indexar_vault(vault)

    assert "INDEX_ENTITY_ORPHAN" not in _codigos(resultado)
    assert [_alias(i) for i in _itens(_ler(vault, NORMA))] == ["doc-cccccccc ^p-0001"]


# --- segurança: onde escreve, o que escreve ----------


def test_pasta_de_entidade_que_e_link_simbolico_nao_recebe_nota(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    fora = tmp_path / "fora"
    fora.mkdir()
    (vault / "prometeu" / "normas").rmdir()
    try:
        os.symlink(fora, vault / "prometeu" / "normas", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("sem privilégio para criar link simbólico")
    _doc(vault, "doc-aaaaaaaa", CITA)

    resultado = indexar_vault(vault)

    assert list(fora.iterdir()) == []  # nada escapou da pasta do vault
    assert "INDEX_NOTE_SKIPPED" in _codigos(resultado)
    assert "INDEX_ENTITY_NOTE_EDITED" not in _codigos(resultado)


# --- T17: logs e avisos sem texto de documento ----------


def test_logs_e_avisos_sem_texto_de_documento(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault(tmp_path)
    doc_a = _doc(vault, "doc-aaaaaaaa", f"{CITA} {CANARIO}.", titulo=f'"Título {CANARIO}"')
    avisos = list(indexar_vault(vault))  # cria as notas
    (vault / NORMA).write_bytes(
        _ler(vault, NORMA).replace("## Citado em", "## Citado em (meu)").encode("utf-8")
    )
    doc_b = _doc(vault, "doc-bbbbbbbb", f"{CITA} {CANARIO}.")
    with caplog.at_level(logging.DEBUG, logger="prometeu"):
        avisos += list(indexar_vault(vault))  # nota editada
        doc_a.unlink()
        doc_b.unlink()
        avisos += list(indexar_vault(vault))  # entidades órfãs

    assert {"INDEX_ENTITY_NOTE_EDITED", "INDEX_ENTITY_ORPHAN"} <= {a.code for a in avisos}
    texto = "\n".join(f"{a.code} {a.message}" for a in avisos) + caplog.text
    assert CANARIO.lower() not in texto.lower()
    for nota in (vault / "prometeu" / "normas").glob("*.md"):
        assert CANARIO.lower() not in nota.read_text(encoding="utf-8").lower()
    linhas = _sql(vault, "SELECT codigo, ancora, contagem FROM diagnosticos")
    assert all(CANARIO.lower() not in str(linha).lower() for linha in linhas)
