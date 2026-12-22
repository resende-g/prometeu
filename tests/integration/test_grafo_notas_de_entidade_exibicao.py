"""A nota gerada de uma entidade não é uma segunda estrela (nem um documento a mais).

O índice guarda o nó ``documento`` da nota de entidade (resolve wikilinks e a seção do usuário);
o que é exibido e contado (subgrafo, mapa e busca) junta essa nota ao nó da própria entidade.
"""

import json
import shutil
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))

from seg_apoio import requisitar, servidor_web  # noqa: E402

from prometeu.graph.consultas import ConsultasSQLite, FiltroGrafo, Subgrafo  # noqa: E402
from prometeu.graph.indexer import indexar_vault  # noqa: E402
from prometeu.graph.modelo import TipoNo  # noqa: E402

LEI = "norma-lei-8078-1990"
NOTA_DA_LEI = "prometeu/normas/lei-8078-1990.md"
N_NOTAS = 38
N_NORMAS = 40  # a lei, o art. 4 e uma lei própria de cada nota


def _escrever(vault: Path, nome: str, texto: str) -> None:
    (vault / nome).write_text(texto, encoding="utf-8", newline="\n")


def _anotar(vault: Path, caminho: str, texto: str) -> None:
    """Escreve na seção do usuário de uma nota gerada."""
    nota = vault / caminho
    nota.write_text(nota.read_text("utf-8") + f"\n{texto}\n", encoding="utf-8", newline="\n")


def _consultas(vault: Path) -> ConsultasSQLite:
    indexar_vault(vault)
    return ConsultasSQLite(vault / ".prometeu" / "indice.sqlite")


def _sql(vault: Path, sql: str) -> list[tuple[object, ...]]:
    conexao = sqlite3.connect(vault / ".prometeu" / "indice.sqlite")
    try:
        return conexao.execute(sql).fetchall()
    finally:
        conexao.close()


def _id_do_arquivo(vault: Path, caminho: str) -> str:
    achados = {
        str(c): str(i)
        for i, c in _sql(
            vault,
            "SELECT n.id, a.caminho FROM nos AS n JOIN arquivos AS a ON a.id = n.arquivo_id "
            "WHERE n.tipo = 'documento'",
        )
    }
    return achados[caminho]


def _tipos(sub: Subgrafo) -> Counter[str]:
    return Counter(n.tipo.value for n in sub.nos)


def _arestas(sub: Subgrafo) -> set[tuple[str, str, str]]:
    return {(a.origem, a.destino, a.tipo.value) for a in sub.arestas}


@pytest.fixture
def exemplo(tmp_path: Path) -> Path:
    """O vault do relato: 38 notas do usuário que citam leis."""
    vault = tmp_path / "vault"
    vault.mkdir()
    for i in range(N_NOTAS):
        _escrever(
            vault,
            f"Nota {i:02d}.md",
            f"# Nota {i:02d}\n\nVer a Lei 8.078/1990, art. 4, e a Lei {9000 + i}/1995.\n",
        )
    indexar_vault(vault)
    return vault


@pytest.fixture
def pequeno(tmp_path: Path) -> Path:
    """Duas notas que citam a lei, já com a nota da lei gerada."""
    vault = tmp_path / "vault"
    vault.mkdir()
    _escrever(vault, "A.md", "# A\n\nConforme a Lei 8.078/1990.\n")
    _escrever(vault, "B.md", "# B\n\nConforme a Lei 8.078/1990.\n")
    indexar_vault(vault)
    return vault


# --- o relato ---------------------------------------------------------------------------------


def test_universo_mostra_cada_lei_uma_vez_e_conta_so_os_documentos(exemplo: Path) -> None:
    consultas = _consultas(exemplo)

    sub = consultas.subgrafo(FiltroGrafo())

    assert _tipos(sub) == {"documento": N_NOTAS, "norma": N_NORMAS}
    assert sub.total_nos == len(sub.nos) == N_NOTAS + N_NORMAS and not sub.truncado
    assert [n.id for n in sub.nos if n.titulo == "Lei 8.078/1990"] == [LEI]
    assert len({n.titulo for n in sub.nos}) == len(sub.nos)
    so_documentos = consultas.subgrafo(FiltroGrafo(tipos=frozenset({TipoNo.DOCUMENTO})))
    assert so_documentos.total_nos == len(so_documentos.nos) == N_NOTAS


def test_o_indice_continua_com_o_no_da_nota_de_entidade(exemplo: Path) -> None:
    consultas = _consultas(exemplo)

    assert dict(_sql(exemplo, "SELECT origem, COUNT(*) FROM arquivos GROUP BY origem")) == {
        "entidade": N_NORMAS,
        "usuario": N_NOTAS,
    }
    # ``estatisticas`` descreve o índice, não o que é exibido
    assert consultas.estatisticas().nos_por_tipo["documento"] == N_NOTAS + N_NORMAS


def test_mapa_conta_e_lista_so_os_documentos(exemplo: Path) -> None:
    mapa = _consultas(exemplo).mapa(documentos=40)

    assert mapa.nos_por_tipo["documento"] == len(mapa.documentos) == N_NOTAS
    assert mapa.nos_por_tipo["norma"] == N_NORMAS
    assert not any((d.caminho or "").startswith("prometeu/normas/") for d in mapa.documentos)
    # as pastas são as do disco: o agente continua sabendo onde ficam as notas das normas
    assert {p.pasta: p.notas for p in mapa.pastas} == {"": N_NOTAS, "prometeu/normas": N_NORMAS}


def test_api_do_universo(exemplo: Path) -> None:
    def copiar(vault: Path) -> None:
        shutil.copytree(exemplo, vault, dirs_exist_ok=True)

    pasta = exemplo.parent / "web"
    pasta.mkdir()
    with servidor_web(pasta, preparar=copiar) as servidor:
        grafo = requisitar(servidor, "GET", "/api/grafo").json()
        mapa = requisitar(servidor, "GET", "/api/mapa").json()
        nota = requisitar(servidor, "GET", f"/api/no/{LEI}")

    assert Counter(n["tipo"] for n in grafo["nos"]) == {"documento": N_NOTAS, "norma": N_NORMAS}
    assert mapa["nos_por_tipo"]["documento"] == N_NOTAS
    assert nota.status == 200 and nota.json()["caminho"] == NOTA_DA_LEI


# --- busca ------------------------------------------------------------------------------------


def test_busca_traz_a_lei_uma_vez_mas_ainda_acha_as_anotacoes(pequeno: Path) -> None:
    _anotar(pequeno, NOTA_DA_LEI, "Minha observação sobre magnólia.")
    consultas = _consultas(pequeno)

    lei = consultas.buscar("8.078/1990").itens
    documentos = consultas.buscar("8.078/1990", tipos=frozenset({TipoNo.DOCUMENTO})).itens
    anotacao = consultas.buscar("magnólia").itens

    assert [i.id for i in lei if i.titulo == "Lei 8.078/1990" and i.ancora is None] == [LEI]
    assert documentos == ()
    assert [i.nota for i in anotacao] == [NOTA_DA_LEI]


def test_busca_com_filtro_de_tag_ainda_acha_a_lei_marcada(pequeno: Path) -> None:
    nota = pequeno / NOTA_DA_LEI
    nota.write_text(nota.read_text("utf-8").replace("tags: []", "tags: [consumo]"), "utf-8")

    achados = _consultas(pequeno).buscar("8.078/1990", tag="consumo").itens

    assert [i.nota for i in achados] == [NOTA_DA_LEI]


# --- abrir a nota pelo nó da entidade -----------------------------------------------------------


def test_abrir_a_lei_pela_entidade_le_a_nota_dela(pequeno: Path) -> None:
    _anotar(pequeno, NOTA_DA_LEI, "Minha observação sobre magnólia.")
    nota = pequeno / NOTA_DA_LEI
    nota.write_text(nota.read_text("utf-8").replace("tags: []", "tags: [consumo]"), "utf-8")
    consultas = _consultas(pequeno)

    lida = consultas.ler_nota(LEI)

    assert (lida.id, lida.tipo, lida.titulo) == (LEI, TipoNo.NORMA, "Lei 8.078/1990")
    assert lida.caminho == NOTA_DA_LEI
    assert "Minha observação sobre magnólia." in lida.texto
    assert lida.tags == ("consumo",)
    assert lida.atributos["numero"] == 8078


def test_leitor_abre_a_lei_pela_entidade_com_o_texto_e_as_tags(pequeno: Path) -> None:
    _anotar(pequeno, NOTA_DA_LEI, "Revisar o prazo.")
    nota = pequeno / NOTA_DA_LEI
    nota.write_text(nota.read_text("utf-8").replace("tags: []", "tags: [consumo]"), "utf-8")

    def preparar(vault: Path) -> None:
        shutil.copytree(pequeno, vault, dirs_exist_ok=True)

    raiz = pequeno.parent / "servidor"
    raiz.mkdir()
    with servidor_web(raiz, preparar=preparar, indexar=True) as servidor:
        lida = requisitar(servidor, "GET", f"/api/nota/{LEI}").json()

    assert "Revisar o prazo." in lida["texto"]
    assert lida["caminho"] == NOTA_DA_LEI
    assert lida["tags"] == ["consumo"]


def test_nota_longa_da_entidade_e_paginada(pequeno: Path) -> None:
    paragrafos = [f"Parágrafo {i:03d} " + "x" * 300 for i in range(30)]
    _anotar(pequeno, NOTA_DA_LEI, "\n\n".join(paragrafos))
    consultas = _consultas(pequeno)

    textos: list[str] = []
    cursor = None
    while True:
        pagina = consultas.ler_nota(LEI, cursor=cursor)
        textos.append(pagina.texto)
        cursor = pagina.proxima_pagina
        if cursor is None:
            break

    assert len(textos) > 1
    assert all(sum(t.count(f"Parágrafo {i:03d}") for t in textos) == 1 for i in range(30))


def test_entidade_sem_nota_abre_vazia(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    _escrever(vault, "A.md", "---\ntags: [consumo]\n---\n# A\n\nTexto.\n")

    lida = _consultas(vault).ler_nota("tag-consumo")

    assert (lida.caminho, lida.texto) == (None, "")


# --- ligações, pasta e casos de borda -----------------------------------------------------------


def test_ligacoes_da_nota_de_entidade_passam_para_a_entidade(pequeno: Path) -> None:
    _escrever(pequeno, "So link.md", "# So link\n\nVeja [[lei-8078-1990]].\n")
    _escrever(pequeno, "Alvo.md", "# Alvo\n\nTexto.\n")
    # a anotação liga a outra nota e cita a própria lei (que não vira laço na estrela dela)
    _anotar(pequeno, NOTA_DA_LEI, "Compare com [[Alvo]]. A Lei 8.078/1990 é o CDC.")
    consultas = _consultas(pequeno)
    a, b, so_link, alvo = (
        _id_do_arquivo(pequeno, c) for c in ("A.md", "B.md", "So link.md", "Alvo.md")
    )
    esperadas = {
        (a, LEI, "cita"),
        (b, LEI, "cita"),
        (so_link, LEI, "linka"),
        (LEI, alvo, "linka"),
    }

    for sub in (
        consultas.subgrafo(FiltroGrafo()),
        consultas.subgrafo(
            FiltroGrafo(foco=LEI, saltos=1, tipos=frozenset(TipoNo) - {TipoNo.SECAO})
        ),
    ):
        assert _arestas(sub) == esperadas
        assert sub.total_arestas == len(sub.arestas)
        (lei,) = [n for n in sub.nos if n.id == LEI]
        assert (lei.grau, lei.peso) == (4, 4)


def test_foco_atravessa_a_nota_de_entidade_sem_mostra_la(pequeno: Path) -> None:
    _escrever(pequeno, "So link.md", "# So link\n\nVeja [[lei-8078-1990]].\n")
    consultas = _consultas(pequeno)
    so_link = _id_do_arquivo(pequeno, "So link.md")
    nota_da_lei = _id_do_arquivo(pequeno, NOTA_DA_LEI)

    dois = consultas.subgrafo(FiltroGrafo(foco=so_link, saltos=2))
    pela_nota = consultas.subgrafo(FiltroGrafo(foco=nota_da_lei, saltos=1))
    pela_lei = consultas.subgrafo(FiltroGrafo(foco=LEI, saltos=1))

    distancias = {n.id: n.distancia for n in dois.nos}
    assert distancias[LEI] == 1
    assert distancias[_id_do_arquivo(pequeno, "A.md")] == 2
    assert not any(i.startswith(nota_da_lei) for i in distancias)
    assert pela_nota == pela_lei and pela_lei.centro == LEI


def test_entidade_com_nota_informa_a_pasta_da_nota(pequeno: Path) -> None:
    sub = _consultas(pequeno).subgrafo(FiltroGrafo())

    assert {n.id: n.pasta for n in sub.nos}[LEI] == "prometeu/normas"


def test_filtro_de_tag_da_nota_de_entidade_mostra_a_entidade(pequeno: Path) -> None:
    nota = pequeno / NOTA_DA_LEI
    nota.write_text(nota.read_text("utf-8").replace("tags: []", "tags: [consumo]"), "utf-8")

    sub = _consultas(pequeno).subgrafo(FiltroGrafo(tag="consumo"))

    assert {n.id for n in sub.nos} == {LEI, "tag-consumo"}
    assert _arestas(sub) == {(LEI, "tag-consumo", "marcado_com")}


def test_nota_de_entidade_orfa_nao_vira_documento(pequeno: Path) -> None:
    (pequeno / "A.md").unlink()
    _escrever(pequeno, "B.md", "# B\n\nJá não cita nada.\n")

    consultas = _consultas(pequeno)
    sub = consultas.subgrafo(FiltroGrafo())

    assert (pequeno / NOTA_DA_LEI).is_file()  # P8: a nota fica, o nó da entidade some
    assert [n.titulo for n in sub.nos] == ["B"]
    assert consultas.mapa().nos_por_tipo["documento"] == 1
    # pedida pelo id, ela ainda abre
    orfa = consultas.subgrafo(FiltroGrafo(foco=_id_do_arquivo(pequeno, NOTA_DA_LEI)))
    assert orfa.nos[0].titulo == "Lei 8.078/1990"


def test_copia_da_nota_de_entidade_e_nota_do_usuario(pequeno: Path) -> None:
    # arquitetura 4.2: fora do caminho do próprio id, é do usuário e continua aparecendo
    shutil.copyfile(pequeno / NOTA_DA_LEI, pequeno / "Copia da lei.md")

    consultas = _consultas(pequeno)
    sub = consultas.subgrafo(FiltroGrafo())

    assert _tipos(sub) == {"documento": 3, "norma": 1}
    assert _id_do_arquivo(pequeno, "Copia da lei.md") in {n.id for n in sub.nos}


def test_ferramentas_mcp_sem_repeticao(pequeno: Path) -> None:
    from prometeu.mcp.ferramentas import chamar_ferramenta

    consultas = _consultas(pequeno)

    mapa = json.loads(chamar_ferramenta(consultas, "mapa", {}).conteudo)
    nota = json.loads(chamar_ferramenta(consultas, "ler_nota", {"id": LEI}).conteudo)

    assert mapa["nos_por_tipo"]["documento"] == len(mapa["documentos_centrais"]) == 2
    assert nota["caminho"] == NOTA_DA_LEI
