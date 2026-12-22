"""Consultas do grafo (G12) contra índices feitos pelo indexador de verdade.

Os vaults são sintéticos e vivem em ``tmp_path``: notas de documento com frontmatter válido,
notas do usuário ligadas por wikilinks e o gerador de vault grande de ``tests/support``. Os
números esperados saem da estrutura do vault (que normas e tags cada nota tem), não de uma
cópia do código de consulta.
"""

import dataclasses
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from tests.support.vault import VaultConfig, gerar_vault_sintetico

from prometeu.document.contracts import GraphIndexError, InputError
from prometeu.graph.consultas import ConsultasSQLite, FiltroGrafo
from prometeu.graph.indexer import indexar_vault
from prometeu.graph.modelo import TipoAresta, TipoNo
from prometeu.markdown.frontmatter import render as render_frontmatter
from prometeu.vault.layout import VaultLayout

D1, D2, D3, D4 = (f"doc-0000000{i}" for i in range(1, 5))
ART7 = "norma-lei-13709-2018-art-7"
ART6 = "norma-lei-8078-1990-art-6"
PALAVRA_SO_NO_CORPO = "zebraunica"


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    VaultLayout(vault).ensure()
    return vault


def _documento(
    vault: Path, doc_id: str, titulo: str, paragrafos: list[str], tags: list[str] | None = None
) -> None:
    dados: dict[str, Any] = {"prometeu": 1, "tipo": "documento", "id": doc_id, "titulo": titulo}
    if tags:
        dados["tags"] = tags
    corpo = "\n\n".join(f"{texto} ^p-{i:04d}" for i, texto in enumerate(paragrafos, start=1))
    destino = vault / "prometeu" / "documentos" / f"{doc_id}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        f"{render_frontmatter(dados)}# {titulo}\n\n{corpo}\n", encoding="utf-8", newline="\n"
    )


def _nota(vault: Path, nome: str, texto: str) -> None:
    (vault / nome).write_text(texto, encoding="utf-8", newline="\n")


def _vault_de_documentos(tmp_path: Path) -> Path:
    vault = _vault(tmp_path)
    _documento(
        vault,
        D1,
        "Proteção de dados",
        [
            "O tratamento de dados pessoais segue o art. 7º da Lei 13.709/2018.",
            f"Veja também [[{D2}]] sobre o consumidor.",
        ],
        ["lgpd", "privacidade"],
    )
    _documento(
        vault,
        D2,
        "Consumidor",
        ["Conforme o art. 6º do CDC e o art. 7º da Lei 13.709/2018."],
        ["lgpd"],
    )
    _documento(
        vault,
        D3,
        "Privacidade e consumo",
        ["O art. 6º do CDC protege o consumidor."],
        ["privacidade"],
    )
    _documento(
        vault, D4, "Sem entidades", [f"Texto sem citações, só a palavra {PALAVRA_SO_NO_CORPO}."]
    )
    return vault


def _indice(vault: Path) -> Path:
    indexar_vault(vault)
    return vault / ".prometeu" / "indice.sqlite"


def _consultas(vault: Path, **opcoes: Any) -> ConsultasSQLite:
    return ConsultasSQLite(_indice(vault), **opcoes)


def _sql(db: Path, sql: str, *params: object) -> list[tuple[Any, ...]]:
    conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return conexao.execute(sql, params).fetchall()
    finally:
        conexao.close()


def _json(objeto: object) -> str:
    return json.dumps(dataclasses.asdict(objeto), ensure_ascii=False)  # type: ignore[call-overload]


# --- buscar --------------------------------------------------------------------------------------


def test_buscar_bm25_snippet(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    pagina = consultas.buscar("tratamento dados")

    (achado,) = pagina.itens  # só o trecho p-0001 do D1 tem as duas palavras
    assert achado.id == f"{D1}#^p-0001"
    assert achado.tipo is TipoNo.TRECHO
    assert achado.nota == f"prometeu/documentos/{D1}.md"
    assert achado.ancora == "p-0001"
    assert "tratamento" in achado.trecho.lower()
    assert achado.pontuacao > 0
    assert pagina.proxima_pagina is None and pagina.limite_aplicado == 20


def test_buscar_ordena_por_relevancia_e_ignora_acento_e_caixa(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    itens = consultas.buscar("PROTECAO", limite=50).itens

    assert itens, "o título 'Proteção' deve casar sem acento e sem caixa"
    assert {i.id for i in itens} >= {D1}
    pontuacoes = [i.pontuacao for i in itens]
    assert pontuacoes == sorted(pontuacoes, reverse=True)
    para_desempate = [(-i.pontuacao, i.id) for i in itens]
    assert para_desempate == sorted(para_desempate)  # ordem total: pontuação e depois id


def test_buscar_com_filtros_de_tipo_e_de_tag(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    docs = consultas.buscar("consumidor", tipos=frozenset({TipoNo.DOCUMENTO}), limite=50).itens
    com_tag = consultas.buscar("consumidor", tag="privacidade", limite=50).itens
    sem_tag = consultas.buscar("consumidor", tag="nao-existe", limite=50).itens

    assert [d.id for d in docs] == [D2]
    assert {i.id.split("#")[0] for i in com_tag} == {D1, D3}  # D2 não tem a tag privacidade
    assert sem_tag == ()


def test_busca_acha_entidades_pelo_titulo(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    itens = consultas.buscar("13.709/2018", tipos=frozenset({TipoNo.NORMA}), limite=50).itens

    assert ART7 in {i.id for i in itens}
    assert all(i.nota is None for i in itens)  # entidade compartilhada: sem nota


def test_paginacao_da_busca_na_vault_inteira_nao_repete_nem_perde(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))
    todos = [i.id for i in consultas.buscar("dados consumidor art", limite=50).itens]
    tudo = [i.id for i in consultas.buscar("art", limite=50).itens]

    vistos: list[str] = []
    cursor = None
    while True:
        pagina = consultas.buscar("art", limite=2, cursor=cursor)
        vistos += [i.id for i in pagina.itens]
        cursor = pagina.proxima_pagina
        if cursor is None:
            break

    assert vistos == tudo and len(tudo) >= 4
    assert len(todos) >= 0  # a consulta composta também roda


def test_cursor_de_busca_fica_obsoleto_quando_o_indexador_muda_o_indice(tmp_path: Path) -> None:
    vault = _vault_de_documentos(tmp_path)
    consultas = _consultas(vault)
    cursor = consultas.buscar("art", limite=1).proxima_pagina
    assert cursor is not None
    assert len(consultas.buscar("art", limite=1, cursor=cursor).itens) == 1

    _documento(vault, "doc-00000005", "Novo", ["Outro art. 5º da CF/88."])
    indexar_vault(vault)

    with pytest.raises(InputError) as caught:
        consultas.buscar("art", limite=1, cursor=cursor)
    assert caught.value.code == "QUERY_CURSOR_STALE"
    assert consultas.buscar("art", limite=1).itens  # sem cursor, a consulta segue e vê o novo
    assert any(i.id.startswith("doc-00000005") for i in consultas.buscar("Novo", limite=5).itens)


# --- ler_nota ------------------------------------------------------------------------------------


def test_ler_nota_do_documento_traz_texto_tags_e_caminho(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    nota = consultas.ler_nota(D1)

    assert (nota.id, nota.tipo, nota.titulo) == (D1, TipoNo.DOCUMENTO, "Proteção de dados")
    assert nota.caminho == f"prometeu/documentos/{D1}.md"
    assert nota.tags == ("lgpd", "privacidade")
    assert "O tratamento de dados pessoais" in nota.texto
    assert "sobre o consumidor" in nota.texto
    assert nota.proxima_pagina is None
    trecho = consultas.ler_nota(f"{D1}#^p-0002")
    assert trecho.texto.startswith("Veja também") and trecho.tags == ("lgpd", "privacidade")


def test_ler_nota_de_documento_grande_pagina_e_reconstitui(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    paragrafos = [f"Parágrafo {i:03d} " + "palavra " * 60 for i in range(40)]  # ~19 mil caracteres
    _documento(vault, D1, "Longo", paragrafos)
    consultas = _consultas(vault)

    paginas: list[str] = []
    cursor = None
    while True:
        pagina = consultas.ler_nota(D1, cursor=cursor)
        assert len(pagina.texto) <= 4000
        paginas.append(pagina.texto)
        cursor = pagina.proxima_pagina
        if cursor is None:
            break

    assert len(paginas) >= 5
    texto = "".join(paginas)
    posicoes = [texto.index(f"Parágrafo {i:03d}") for i in range(40)]
    assert posicoes == sorted(posicoes)
    assert texto.count("Parágrafo") == 40


# --- vizinhança ----------------------------------------------------------------------------------


def test_vizinhanca_cte_3_saltos(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    um = {n.id: n.distancia for n in consultas.vizinhanca(D1, saltos=1, limite=100).nos}
    dois = {n.id: n.distancia for n in consultas.vizinhanca(D1, saltos=2, limite=100).nos}
    tres = {n.id: n.distancia for n in consultas.vizinhanca(D1, saltos=3, limite=100).nos}

    assert um[D1] == 0
    assert {um[i] for i in (D2, ART7, "tag-lgpd", "tag-privacidade", f"{D1}#s-0001")} == {1}
    assert D3 not in um and ART6 not in um
    assert dois[D3] == 2 and dois[ART6] == 2 and dois[f"{D1}#^p-0001"] == 2
    assert f"{D3}#s-0001" not in dois
    assert tres[f"{D3}#s-0001"] == 3  # a estrutura do D3 está a três saltos do D1
    assert max(tres.values()) == 3
    assert set(um) <= set(dois) <= set(tres)
    assert D4 not in tres  # sem entidades nem links: fora da vizinhança


def test_vizinhanca_arestas_com_peso_e_intensidade_reais(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    _documento(
        vault,
        D1,
        "Repetida",
        [
            "Art. 7º da Lei 13.709/2018.",
            "De novo o art. 7º da Lei 13.709/2018.",
            "E outra vez, art. 7º da Lei 13.709/2018.",
        ],
    )
    consultas = _consultas(vault)

    resultado = consultas.vizinhanca(D1, saltos=1, tipos_aresta=frozenset({TipoAresta.CITA}))

    (aresta,) = resultado.arestas
    assert (aresta.origem, aresta.destino, aresta.tipo) == (D1, ART7, TipoAresta.CITA)
    assert aresta.ocorrencias == 3  # uma por parágrafo: o peso é o número de ocorrências
    assert aresta.intensidade == 0.332


def test_vizinhanca_pagina_sem_perder_nos_nem_arestas(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))
    completo = consultas.vizinhanca(D1, saltos=3, limite=100)

    nos: list[str] = []
    arestas: list[tuple[str, str, str]] = []
    cursor = None
    while True:
        pagina = consultas.vizinhanca(D1, saltos=3, limite=4, cursor=cursor)
        nos += [n.id for n in pagina.nos]
        arestas += [(a.origem, a.destino, a.tipo.value) for a in pagina.arestas]
        cursor = pagina.proxima_pagina
        if cursor is None:
            break

    assert nos == [n.id for n in completo.nos]
    assert sorted(arestas) == sorted((a.origem, a.destino, a.tipo.value) for a in completo.arestas)


# --- caminho -------------------------------------------------------------------------------------


def _vault_com_cadeia(tmp_path: Path, tamanho: int = 7) -> tuple[Path, list[str]]:
    vault = _vault(tmp_path)
    letras = "ABCDEFGHIJ"[:tamanho]
    for i, letra in enumerate(letras):
        proxima = f" Segue em [[Nota {letras[i + 1]}]]." if i + 1 < tamanho else ""
        _nota(vault, f"Nota {letra}.md", f"# Nota {letra}\n\nTexto da nota {letra}.{proxima}\n")
    return vault, [f"Nota {letra}" for letra in letras]


def _id_da_nota(db: Path, titulo: str) -> str:
    (linha,) = _sql(db, "SELECT id FROM nos WHERE tipo = 'documento' AND titulo = ?", titulo)
    return str(linha[0])


def test_caminho_bfs_bidirecional_6(tmp_path: Path) -> None:
    vault, titulos = _vault_com_cadeia(tmp_path)
    db = _indice(vault)
    ids = [_id_da_nota(db, t) for t in titulos]
    consultas = ConsultasSQLite(db)

    caminho = consultas.caminho(ids[0], ids[6], saltos_max=6)
    volta = consultas.caminho(ids[6], ids[0], saltos_max=6)

    assert caminho is not None and volta is not None
    assert len(caminho.passos) == 6 and len(volta.passos) == 6
    for i, passo in enumerate(caminho.passos):
        assert (passo.origem, passo.destino, passo.tipo) == (ids[i], ids[i + 1], TipoAresta.LINKA)
        assert passo.invertido is False
        assert passo.evidencia is not None
        assert passo.evidencia.nota == f"{titulos[i]}.md"  # a nota onde o link está escrito
        assert passo.evidencia.regra == "links" and passo.evidencia.regra_versao >= 1
        assert 0 <= passo.evidencia.inicio < passo.evidencia.fim
    assert all(p.invertido for p in volta.passos)  # os links apontam no outro sentido
    assert consultas.caminho(ids[0], ids[6], saltos_max=5) is None
    assert consultas.caminho(ids[0], ids[6]) is None  # padrão: 4 saltos
    meio = consultas.caminho(ids[0], ids[3])
    assert meio is not None and len(meio.passos) == 3


def test_caminho_entre_documentos_passa_pela_entidade_compartilhada(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    caminho = consultas.caminho(D3, D1)

    assert caminho is not None
    assert len(caminho.passos) == 2  # D3 –tag privacidade– D1, ou D3 –art. 6º– D2 –link– D1 (3)
    assert [p.tipo for p in caminho.passos] == [TipoAresta.MARCADO_COM, TipoAresta.MARCADO_COM]
    assert consultas.caminho(D4, D1) is None


# --- relacionados --------------------------------------------------------------------------------


def test_relacionados_jaccard(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    relacionados = consultas.relacionados(D1)

    # E(D1) = {lgpd, privacidade, art. 7º}; E(D2) = {lgpd, art. 6º, art. 7º};
    # E(D3) = {privacidade, art. 6º}
    assert [(r.id, r.titulo, r.jaccard, r.compartilhadas) for r in relacionados] == [
        (D2, "Consumidor", 0.5, 2),
        (D3, "Privacidade e consumo", 0.25, 1),
    ]
    assert consultas.relacionados(D4) == ()
    assert [r.id for r in consultas.relacionados(D3)] == [D1, D2]  # empate em 0,25: menor id


# --- listas, estatísticas, subgrafo ---------------------------------------------------------------


def test_listar_entidades_e_tags_no_indice_real(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    normas = consultas.listar_entidades(TipoNo.NORMA).itens
    tags = consultas.listar_tags().itens

    por_id = {n.id: n for n in normas}
    assert (por_id[ART7].documentos, por_id[ART7].ocorrencias) == (2, 2)  # D1 e D2, 1 vez cada
    assert (por_id[ART6].documentos, por_id[ART6].ocorrencias) == (2, 2)
    assert por_id[ART7].titulo == "Lei 13.709/2018, art. 7º"
    assert [(t.tag, t.documentos) for t in tags] == [("lgpd", 2), ("privacidade", 2)]
    assert [
        n.id for n in consultas.listar_entidades(TipoNo.NORMA, prefixo="Lei 13", ordem="nome").itens
    ] == [
        "norma-lei-13709-2018",
        ART7,
    ]


def test_estatisticas_batem_com_o_banco(tmp_path: Path) -> None:
    vault = _vault_de_documentos(tmp_path)
    _nota(vault, "Quebrada.md", "# Quebrada\n\nLink para [[Nota que nao existe]].\n")
    db = _indice(vault)
    consultas = ConsultasSQLite(db)

    estatisticas = consultas.estatisticas()

    assert estatisticas.nos_por_tipo == dict(_sql(db, "SELECT tipo, COUNT(*) FROM nos GROUP BY 1"))
    assert estatisticas.arestas_por_tipo == dict(
        _sql(db, "SELECT tipo, COUNT(*) FROM arestas GROUP BY 1")
    )
    assert estatisticas.arquivos == 9  # 5 notas + as 4 notas de entidade geradas (G11)
    assert estatisticas.avisos_por_codigo.get("LINK_TARGET_MISSING") == 1
    geracao = int(_sql(db, "SELECT valor FROM meta WHERE chave = 'geracao'")[0][0])
    assert estatisticas.indice.geracao == geracao
    assert estatisticas.indice.esquema == 1


def test_subgrafo_global_e_com_foco_no_indice_real(tmp_path: Path) -> None:
    db = _indice(_vault_de_documentos(tmp_path))
    consultas = ConsultasSQLite(db)

    global_ = consultas.subgrafo(FiltroGrafo(), limite_nos=100)
    parcial = consultas.subgrafo(FiltroGrafo(), limite_nos=3)
    foco = consultas.subgrafo(FiltroGrafo(foco=D1, saltos=1), limite_nos=100)

    # a nota gerada de uma entidade não é um nó à parte: a estrela é a da entidade
    esperados = _sql(
        db,
        "SELECT COUNT(*) FROM nos AS n LEFT JOIN arquivos AS a ON a.id = n.arquivo_id "
        "WHERE n.tipo NOT IN ('secao', 'trecho') AND COALESCE(a.origem, '') <> 'entidade'",
    )[0][0]
    assert len(global_.nos) == global_.total_nos == esperados and not global_.parcial
    assert not any(n.tipo in (TipoNo.SECAO, TipoNo.TRECHO) for n in global_.nos)
    assert (
        len(global_.arestas)
        == global_.total_arestas
        == _sql(db, "SELECT COUNT(*) FROM sinapses")[0][0]
    )
    assert len(parcial.nos) == 3 and parcial.parcial and parcial.total_nos == esperados
    assert {n.id for n in parcial.nos} <= {n.id for n in global_.nos}
    assert foco.centro == D1 and {n.id for n in foco.nos} >= {D1, D2, ART7, f"{D1}#s-0001"}
    assert all(a.origem in {n.id for n in foco.nos} for a in foco.arestas)


# --- índice ausente, antigo, prazo, tetos, sem texto ----------------------------------------------


def test_indice_ausente_e_INDEX_MISSING_e_antigo_e_INDEX_OUTDATED(tmp_path: Path) -> None:
    vault = _vault_de_documentos(tmp_path)
    db = vault / ".prometeu" / "indice.sqlite"

    with pytest.raises(GraphIndexError) as ausente:
        ConsultasSQLite(db)
    assert ausente.value.code == "INDEX_MISSING"
    assert not db.exists()

    _indice(vault)
    conexao = sqlite3.connect(db)
    conexao.execute("PRAGMA user_version = 7")
    conexao.close()
    with pytest.raises(GraphIndexError) as antigo:
        ConsultasSQLite(db)
    assert antigo.value.code == "INDEX_OUTDATED"
    assert antigo.value.exit_code == 8


def test_prazo_ao_consultar_o_indice_real(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path), prazo_s=1e-9)

    for chamada in (
        lambda: consultas.estatisticas(),
        lambda: consultas.vizinhanca(D1, saltos=3),
        lambda: consultas.buscar("dados"),
    ):
        with pytest.raises(GraphIndexError) as caught:
            chamada()
        assert caught.value.code == "QUERY_TIMEOUT"


def test_todo_id_do_indice_real_passa_na_validacao(tmp_path: Path) -> None:
    destino = tmp_path / "grande"
    gerar_vault_sintetico(destino, VaultConfig(n_documentos=12, n_notas_usuario=6))
    db = _indice(destino)
    consultas = ConsultasSQLite(db)
    ids = [linha[0] for linha in _sql(db, "SELECT id FROM nos ORDER BY id")]

    assert len(ids) > 100
    for id_no in ids:
        assert consultas.ler_nota(id_no).id == id_no  # nenhum id real é recusado como malformado


def test_tetos_de_pagina_no_indice_real(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))

    assert consultas.buscar("art", limite=5000).limite_aplicado == 50
    assert consultas.vizinhanca(D1, limite=5000).limite_aplicado == 100
    assert consultas.listar_tags(limite=5000).limite_aplicado == 100
    assert consultas.listar_entidades(TipoNo.NORMA, limite=5000).limite_aplicado == 100


def test_resultados_so_trazem_texto_nos_campos_previstos(tmp_path: Path) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))
    sem_corpo = (
        consultas.estatisticas(),
        consultas.listar_tags(),
        consultas.listar_entidades(TipoNo.NORMA),
        consultas.caminho(D3, D1),
        consultas.subgrafo(FiltroGrafo(tipos=frozenset({TipoNo.NORMA, TipoNo.TAG}))),
    )

    for resultado in sem_corpo:
        assert PALAVRA_SO_NO_CORPO not in _json(resultado)
    assert [i.id for i in consultas.relacionados(D4)] == []
    achado = consultas.buscar(PALAVRA_SO_NO_CORPO).itens[0]
    assert PALAVRA_SO_NO_CORPO in achado.trecho and len(achado.trecho) <= 200


def test_consultas_nao_registram_texto_de_documento_em_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    consultas = _consultas(_vault_de_documentos(tmp_path))
    caplog.set_level(logging.DEBUG)

    consultas.buscar(PALAVRA_SO_NO_CORPO)
    consultas.ler_nota(D4)
    consultas.vizinhanca(D1, saltos=3)
    consultas.caminho(D3, D1)
    consultas.relacionados(D1)
    consultas.subgrafo(FiltroGrafo(foco=D4, saltos=3))

    assert PALAVRA_SO_NO_CORPO not in caplog.text
    assert "Proteção" not in caplog.text
