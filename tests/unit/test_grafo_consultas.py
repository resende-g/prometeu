"""Consultas do grafo (G12) sobre índices pequenos e exatos montados em ``Semente``.

Cada teste constrói só o grafo de que precisa e confere números exatos: ordem, distância,
peso, Jaccard, paginação por chave, tetos e códigos de erro. A integração com o indexador de
verdade está em ``tests/integration/test_grafo_consultas_integracao.py``.
"""

import hashlib
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from tests.support.grafo_semente import Semente

from prometeu.document.contracts import GraphIndexError, InputError
from prometeu.graph import consultas as modulo
from prometeu.graph.consultas import (
    ConsultasSQLite,
    FiltroGrafo,
    _compilar_fts5,
    intensidade,
)
from prometeu.graph.modelo import TipoAresta, TipoNo

D1, D2, D3, D4 = (f"doc-0000000{i}" for i in range(1, 5))


def _semente(tmp_path: Path) -> Semente:
    return Semente(tmp_path / "indice.sqlite")


def _consultas(semente: Semente, **opcoes: Any) -> ConsultasSQLite:
    semente.fechar()
    return ConsultasSQLite(semente.db, **opcoes)


def _codigo(chamada: Any, classe: type[Exception] = InputError) -> str:
    with pytest.raises(classe) as caught:
        chamada()
    return str(caught.value.code)  # type: ignore[attr-defined]


# --- índice ausente, antigo, adulterado ----------------------------------------------------------


class TestAberturaDoIndice:
    def test_arquivo_ausente_e_vazio_sao_INDEX_MISSING_sem_criar_nada(self, tmp_path: Path) -> None:
        ausente = tmp_path / "ausente.sqlite"
        vazio = tmp_path / "vazio.sqlite"
        vazio.write_bytes(b"")

        for db in (ausente, vazio):
            with pytest.raises(GraphIndexError) as caught:
                ConsultasSQLite(db)
            assert caught.value.code == "INDEX_MISSING"
            assert caught.value.exit_code == 8
        assert not ausente.exists()
        assert vazio.read_bytes() == b""

    def test_esquema_de_versao_futura_com_outras_tabelas_e_INDEX_OUTDATED(
        self, tmp_path: Path
    ) -> None:
        db = tmp_path / "futuro.sqlite"
        conexao = sqlite3.connect(db)
        conexao.executescript("CREATE TABLE coisa_nova (x INT); PRAGMA user_version = 2;")
        conexao.close()

        with pytest.raises(GraphIndexError) as caught:
            ConsultasSQLite(db)

        assert caught.value.code == "INDEX_OUTDATED"
        assert caught.value.exit_code == 8

    def test_arquivo_que_nao_e_sqlite_e_gatilho_hostil_sao_INDEX_CORRUPT(
        self, tmp_path: Path
    ) -> None:
        lixo = tmp_path / "lixo.sqlite"
        lixo.write_bytes(b"isto nao e um banco" * 200)
        hostil = tmp_path / "hostil.sqlite"
        semente = Semente(hostil)
        semente.conexao.execute(
            "CREATE TRIGGER t AFTER INSERT ON nos BEGIN SELECT raise(ABORT, 'x'); END"
        )
        semente.fechar()
        antes = hashlib.sha256(hostil.read_bytes()).hexdigest()

        for db in (lixo, hostil):
            with pytest.raises(GraphIndexError) as caught:
                ConsultasSQLite(db)
            assert caught.value.code == "INDEX_CORRUPT"
        assert hashlib.sha256(hostil.read_bytes()).hexdigest() == antes

    @pytest.mark.parametrize("prazo", [0, -1, float("nan"), float("inf"), True])
    def test_prazo_invalido_e_recusado(self, tmp_path: Path, prazo: Any) -> None:
        semente = _semente(tmp_path)
        semente.fechar()
        with pytest.raises(ValueError, match="prazo"):
            ConsultasSQLite(semente.db, prazo_s=prazo)

    @pytest.mark.skipif(
        sys.platform == "win32", reason="no Windows um leitor aberto impede a troca (INDEX_LOCKED)"
    )
    def test_indice_trocado_por_reconstrucao_e_reaberto_na_proxima_consulta(
        self, tmp_path: Path
    ) -> None:
        semente = _semente(tmp_path)
        semente.no(D1, "documento", "Antigo")
        consultas = _consultas(semente)
        assert consultas.estatisticas().nos_por_tipo == {"documento": 1}

        novo = Semente(tmp_path / "novo.sqlite")
        novo.no(D1, "documento", "Novo A")
        novo.no(D2, "documento", "Novo B")
        novo.fechar()
        for sufixo in ("-wal", "-shm"):  # como o indexador: os do antigo não valem para o novo
            Path(f"{semente.db}{sufixo}").unlink(missing_ok=True)
        (tmp_path / "novo.sqlite").replace(semente.db)

        assert consultas.estatisticas().nos_por_tipo == {"documento": 2}
        consultas.fechar()


# --- validação (QUERY_INVALID / QUERY_NOT_FOUND) -------------------------------------------------


class TestValidacao:
    @pytest.mark.parametrize(
        "id_",
        [
            "",
            "DOC-00000001",
            "doc_00000001",
            "doc 00000001",
            "doc-1;",
            "doc-1'",
            "doc-1#",
            "#s-0001",
            "-doc",
            "doc--1",
            "doc-1\n",
            "doc-ção",
            "x" * 600,
            "doc-1#a#b",
            5,
            None,
        ],
    )
    def test_id_malformado_e_QUERY_INVALID_em_todas_as_consultas(
        self, tmp_path: Path, id_: Any
    ) -> None:
        consultas = _consultas(_semente(tmp_path))

        for chamada in (
            lambda: consultas.ler_nota(id_),
            lambda: consultas.vizinhanca(id_),
            lambda: consultas.caminho(id_, D1),
            lambda: consultas.caminho(D1, id_),
            lambda: consultas.relacionados(id_),
        ):
            assert _codigo(chamada) == "QUERY_INVALID"

    def test_id_bem_formado_sem_no_e_QUERY_NOT_FOUND_com_exit_2(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        consultas = _consultas(semente)

        for chamada in (
            lambda: consultas.ler_nota(D2),
            lambda: consultas.vizinhanca(D2),
            lambda: consultas.caminho(D1, D2),
            lambda: consultas.caminho(D2, D1),
            lambda: consultas.relacionados(D2),
        ):
            with pytest.raises(InputError) as caught:
                chamada()
            assert caught.value.code == "QUERY_NOT_FOUND"
            assert caught.value.exit_code == 2

    @pytest.mark.parametrize("limite", [0, -1, True, False, "10", 1.5, None])
    def test_limite_fora_do_esquema_e_QUERY_INVALID(self, tmp_path: Path, limite: Any) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        consultas = _consultas(semente)

        for chamada in (
            lambda: consultas.buscar("doc", limite=limite),
            lambda: consultas.vizinhanca(D1, limite=limite),
            lambda: consultas.listar_entidades(TipoNo.NORMA, limite=limite),
            lambda: consultas.listar_tags(limite=limite),
            lambda: consultas.relacionados(D1, limite=limite),
        ):
            assert _codigo(chamada) == "QUERY_INVALID"

    @pytest.mark.parametrize("saltos", [0, -1, 4, True, "1", 1.0])
    def test_saltos_da_vizinhanca_fora_de_1_a_3_e_QUERY_INVALID(
        self, tmp_path: Path, saltos: Any
    ) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        consultas = _consultas(semente)

        assert _codigo(lambda: consultas.vizinhanca(D1, saltos=saltos)) == "QUERY_INVALID"
        assert _codigo(lambda: consultas.subgrafo(FiltroGrafo(foco=D1, saltos=saltos))) == (
            "QUERY_INVALID"
        )

    @pytest.mark.parametrize("saltos", [0, 7, True, "4"])
    def test_saltos_do_caminho_fora_de_1_a_6_e_QUERY_INVALID(
        self, tmp_path: Path, saltos: Any
    ) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        semente.no(D2)
        consultas = _consultas(semente)

        assert _codigo(lambda: consultas.caminho(D1, D2, saltos_max=saltos)) == "QUERY_INVALID"

    def test_tipos_fora_da_ontologia_sao_QUERY_INVALID(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        consultas = _consultas(semente)

        assert _codigo(lambda: consultas.buscar("doc", tipos=frozenset({"coisa"}))) == (
            "QUERY_INVALID"
        )  # type: ignore[arg-type]
        assert _codigo(lambda: consultas.vizinhanca(D1, tipos_aresta=frozenset({"x"}))) == (  # type: ignore[arg-type]
            "QUERY_INVALID"
        )

    def test_listar_entidades_so_aceita_tipos_de_entidade_e_ordem_conhecida(
        self, tmp_path: Path
    ) -> None:
        consultas = _consultas(_semente(tmp_path))

        for tipo in (TipoNo.DOCUMENTO, TipoNo.SECAO, TipoNo.TRECHO, TipoNo.TAG, "x", None):
            assert _codigo(lambda tipo=tipo: consultas.listar_entidades(tipo)) == (  # type: ignore[arg-type]
                "QUERY_INVALID"
            )
        assert _codigo(lambda: consultas.listar_entidades(TipoNo.NORMA, ordem="relevancia")) == (
            "QUERY_INVALID"
        )
        assert _codigo(lambda: consultas.listar_entidades(TipoNo.NORMA, prefixo="x" * 201)) == (
            "QUERY_INVALID"
        )
        assert _codigo(lambda: consultas.listar_entidades(TipoNo.NORMA, prefixo="a\x00b")) == (
            "QUERY_INVALID"
        )

    def test_tag_do_filtro_invalida_e_QUERY_INVALID(self, tmp_path: Path) -> None:
        consultas = _consultas(_semente(tmp_path))

        assert _codigo(lambda: consultas.buscar("doc", tag="")) == "QUERY_INVALID"
        assert _codigo(lambda: consultas.buscar("doc", tag="x" * 301)) == "QUERY_INVALID"
        assert _codigo(lambda: consultas.buscar("doc", tag="a\x00b")) == "QUERY_INVALID"

    def test_compilador_fts_cita_cada_termo(self) -> None:
        assert _compilar_fts5("lei  13.709/2018") == '"lei" "13.709/2018"'
        assert _compilar_fts5('NEAR("a" b)') == '"NEAR(""a""" "b)"'
        assert _compilar_fts5("lei compl*", prefixo=True) == '"lei" "compl*"*'
        with pytest.raises(InputError) as caught:
            _compilar_fts5(5)  # type: ignore[arg-type]
        assert caught.value.code == "QUERY_INVALID"


# --- intensidade (P1) ----------------------------------------------------------------------------


class TestIntensidade:
    @pytest.mark.parametrize(
        ("ocorrencias", "esperado"),
        [(1, 0.166), (2, 0.263), (3, 0.332), (7, 0.498), (8, 0.526), (63, 0.996), (64, 1.0)],
    )
    def test_formula_log2_com_teto_64_e_3_casas(self, ocorrencias: int, esperado: float) -> None:
        assert intensidade(ocorrencias) == esperado

    def test_acima_do_teto_continua_em_1_e_nunca_passa_disso(self) -> None:
        assert intensidade(65) == 1.0
        assert intensidade(10_000_000) == 1.0

    def test_e_monotona(self) -> None:
        valores = [intensidade(n) for n in range(1, 200)]
        assert valores == sorted(valores)

    @pytest.mark.parametrize("invalido", [0, -1, True, 1.5])
    def test_ocorrencias_invalidas_sao_recusadas(self, invalido: Any) -> None:
        with pytest.raises(ValueError, match="ocorr"):
            intensidade(invalido)


# --- buscar --------------------------------------------------------------------------------------


def _sementes_de_busca(tmp_path: Path, n: int = 12) -> ConsultasSQLite:
    semente = _semente(tmp_path)
    for i in range(1, n + 1):
        semente.no(f"doc-{i:08x}", "documento", f"alfa {i:02d}", arquivo=f"notas/{i}.md")
    return _consultas(semente)


class TestBuscar:
    def test_ordena_por_bm25_e_desempata_por_id(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1, "trecho", "longo", texto="alfa " + "x " * 60, arquivo="n.md")
        semente.no(D2, "trecho", "curto", texto="alfa", arquivo="n.md")
        semente.no(D3, "trecho", "curto", texto="alfa", arquivo="n.md")
        consultas = _consultas(semente)

        itens = consultas.buscar("alfa").itens

        assert [i.id for i in itens] == [D2, D3, D1]  # D2 e D3 empatam: vence o menor id
        assert all(i.pontuacao > 0 for i in itens)
        assert [i.pontuacao for i in itens] == sorted((i.pontuacao for i in itens), reverse=True)

    def test_paginacao_por_chave_percorre_tudo_sem_repetir_nem_perder(self, tmp_path: Path) -> None:
        consultas = _sementes_de_busca(tmp_path, 12)
        todos = [i.id for i in consultas.buscar("alfa", limite=50).itens]
        assert len(todos) == 12

        vistos: list[str] = []
        cursor = None
        paginas = 0
        while True:
            pagina = consultas.buscar("alfa", limite=5, cursor=cursor)
            vistos += [i.id for i in pagina.itens]
            paginas += 1
            assert pagina.limite_aplicado == 5
            cursor = pagina.proxima_pagina
            if cursor is None:
                break

        assert paginas == 3
        assert vistos == todos

    def test_ultima_pagina_exata_nao_gera_cursor_vazio(self, tmp_path: Path) -> None:
        consultas = _sementes_de_busca(tmp_path, 10)

        pagina = consultas.buscar("alfa", limite=10)

        assert len(pagina.itens) == 10
        assert pagina.proxima_pagina is None

    def test_limite_acima_do_teto_e_reduzido_a_50(self, tmp_path: Path) -> None:
        consultas = _sementes_de_busca(tmp_path, 60)

        pagina = consultas.buscar("alfa", limite=500)

        assert (pagina.limite_aplicado, len(pagina.itens)) == (50, 50)
        assert pagina.proxima_pagina is not None

    def test_cursor_e_preso_a_consulta_aos_filtros_e_a_geracao(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        for i in range(1, 8):
            semente.no(f"doc-{i:08x}", "documento", f"alfa {i}")
        consultas = ConsultasSQLite(semente.db)
        cursor = consultas.buscar("alfa", limite=3).proxima_pagina
        assert cursor is not None

        for chamada in (
            lambda: consultas.buscar("beta", limite=3, cursor=cursor),
            lambda: consultas.buscar("alfa", tipos=frozenset({TipoNo.TRECHO}), cursor=cursor),
            lambda: consultas.buscar("alfa", tag="x", cursor=cursor),
            lambda: consultas.buscar("alfa", cursor="!!!"),
            lambda: consultas.buscar("alfa", cursor=""),
        ):
            assert _codigo(chamada) == "QUERY_CURSOR_INVALID"
        assert len(consultas.buscar("alfa", limite=50, cursor=cursor).itens) == 4  # outro limite

        semente.avancar_geracao()
        assert _codigo(lambda: consultas.buscar("alfa", cursor=cursor)) == "QUERY_CURSOR_STALE"

    def test_filtra_por_tipo_e_por_tag(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1, "documento", "alfa um", arquivo="a.md")
        semente.no(f"{D1}#^p-0001", "trecho", "alfa trecho", texto="alfa trecho", arquivo="a.md")
        semente.no(D2, "documento", "alfa dois", arquivo="b.md")
        semente.no("norma-lei-1-2000", "norma", "alfa norma")
        semente.no("tag-x", "tag", "x")
        semente.sinapse(D1, "tag-x", "marcado_com")
        consultas = _consultas(semente)

        def ids(**filtros: Any) -> list[str]:
            return sorted(i.id for i in consultas.buscar("alfa", limite=50, **filtros).itens)

        assert ids() == sorted([D1, f"{D1}#^p-0001", D2, "norma-lei-1-2000"])
        assert ids(tipos=frozenset({TipoNo.TRECHO})) == [f"{D1}#^p-0001"]
        assert ids(tipos=frozenset({TipoNo.NORMA, TipoNo.DOCUMENTO})) == sorted(
            [D1, D2, "norma-lei-1-2000"]
        )
        assert ids(tag="x") == sorted([D1, f"{D1}#^p-0001"])  # o trecho herda a tag do documento
        assert ids(tag="x", tipos=frozenset({TipoNo.DOCUMENTO})) == [D1]
        assert ids(tag="inexistente") == []

    def test_campos_do_resultado(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(
            f"{D1}#^p-0003",
            "trecho",
            "Primeira linha",
            texto="Primeira linha com alfa no meio do texto",
            arquivo="prometeu/documentos/a.md",
            ancora="p-0003",
        )
        semente.no("norma-lei-1-2000", "norma", "Lei alfa 1/2000")
        consultas = _consultas(semente)

        por_id = {i.id: i for i in consultas.buscar("alfa").itens}  # a ordem é do BM25: outro teste
        assert set(por_id) == {f"{D1}#^p-0003", "norma-lei-1-2000"}
        trecho, norma = por_id[f"{D1}#^p-0003"], por_id["norma-lei-1-2000"]

        assert (trecho.id, trecho.tipo, trecho.titulo) == (
            f"{D1}#^p-0003",
            TipoNo.TRECHO,
            "Primeira linha",
        )
        assert (trecho.nota, trecho.ancora) == ("prometeu/documentos/a.md", "p-0003")
        assert "alfa" in trecho.trecho
        assert (norma.id, norma.tipo, norma.nota, norma.ancora) == (
            "norma-lei-1-2000",
            TipoNo.NORMA,
            None,
            None,
        )

    def test_snippet_e_titulo_saem_limpos_e_no_teto(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        sujo = "alfa\x00 com\u200b controle\x07 e\nquebra\t" + "palavra " * 80
        semente.no(D1, "trecho", "tit\u202eulo\x00 sujo\n", texto=sujo, arquivo="a.md")
        consultas = _consultas(semente)

        item = consultas.buscar("alfa").itens[0]

        for texto in (item.trecho, item.titulo):
            assert not any(ord(c) < 32 or c in "\u200b\u202e\x7f" for c in texto), repr(texto)
        assert len(item.trecho) <= 200
        assert item.titulo == "titulo sujo"

    def test_aspas_e_operadores_do_fts_sao_texto_e_nao_quebram(self, tmp_path: Path) -> None:
        consultas = _sementes_de_busca(tmp_path, 3)

        for entrada in ('"', 'alfa"', "*", "-", "(", "NEAR(", "alfa OR", "a:b", "^", '""'):
            assert isinstance(consultas.buscar(entrada).itens, tuple)

    def test_consulta_invalida_e_QUERY_INVALID_sem_ecoar_o_texto(self, tmp_path: Path) -> None:
        consultas = _sementes_de_busca(tmp_path, 3)

        for consulta in ("", "   ", "x" * 201, " ".join(["t"] * 17)):
            with pytest.raises(InputError) as caught:
                consultas.buscar(consulta)
            assert caught.value.code == "QUERY_INVALID"


# --- ler_nota ------------------------------------------------------------------------------------


def _documento_com_trechos(tmp_path: Path, textos: list[str]) -> ConsultasSQLite:
    semente = _semente(tmp_path)
    semente.no(D1, "documento", "Documento de teste", arquivo="prometeu/documentos/d1.md")
    for i, texto in enumerate(textos, start=1):
        semente.no(
            f"{D1}#^p-{i:04d}",
            "trecho",
            f"trecho {i}",
            texto=texto,
            arquivo="prometeu/documentos/d1.md",
            ancora=f"p-{i:04d}",
            atributos='{"bloco":"paragrafo","linha":3}',
        )
    semente.no("tag-b", "tag", "b")
    semente.no("tag-a", "tag", "a")
    semente.sinapse(D1, "tag-b", "marcado_com")
    semente.sinapse(D1, "tag-a", "marcado_com")
    return _consultas(semente)


class TestLerNota:
    def test_documento_curto_junta_os_trechos_na_ordem_do_texto(self, tmp_path: Path) -> None:
        consultas = _documento_com_trechos(tmp_path, ["primeiro", "segundo", "terceiro"])

        nota = consultas.ler_nota(D1)

        assert nota.id == D1
        assert nota.tipo is TipoNo.DOCUMENTO
        assert nota.titulo == "Documento de teste"
        assert nota.caminho == "prometeu/documentos/d1.md"
        assert nota.tags == ("a", "b")
        assert nota.texto == "primeiro\n\nsegundo\n\nterceiro"
        assert nota.proxima_pagina is None

    def test_documento_longo_pagina_em_4000_caracteres_e_reconstitui_o_texto(
        self, tmp_path: Path
    ) -> None:
        textos = ["a" * 1500, "b" * 1500, "c" * 1500]
        consultas = _documento_com_trechos(tmp_path, textos)

        primeira = consultas.ler_nota(D1)
        assert len(primeira.texto) == 4000
        assert primeira.proxima_pagina is not None
        segunda = consultas.ler_nota(D1, cursor=primeira.proxima_pagina)

        assert segunda.proxima_pagina is None
        assert primeira.texto + segunda.texto == "\n\n".join(textos)

    def test_um_unico_trecho_gigante_pagina_por_deslocamento(self, tmp_path: Path) -> None:
        texto = "".join(chr(97 + i % 26) for i in range(8000))
        consultas = _documento_com_trechos(tmp_path, [texto])

        paginas: list[str] = []
        cursor = None
        while True:
            pagina = consultas.ler_nota(D1, cursor=cursor)
            paginas.append(pagina.texto)
            cursor = pagina.proxima_pagina
            if cursor is None:
                break

        assert [len(p) for p in paginas] == [4000, 4000]
        assert "".join(paginas) == texto

    def test_fim_exato_da_pagina_nao_gera_pagina_vazia(self, tmp_path: Path) -> None:
        consultas = _documento_com_trechos(tmp_path, ["x" * 4000])

        nota = consultas.ler_nota(D1)

        assert len(nota.texto) == 4000
        assert nota.proxima_pagina is None

    def test_trecho_devolve_o_proprio_texto_e_as_tags_do_documento(self, tmp_path: Path) -> None:
        consultas = _documento_com_trechos(tmp_path, ["um", "dois"])

        nota = consultas.ler_nota(f"{D1}#^p-0002")

        assert (nota.texto, nota.tipo, nota.tags) == ("dois", TipoNo.TRECHO, ("a", "b"))
        assert nota.atributos == {"bloco": "paragrafo", "linha": 3}

    def test_entidade_nao_tem_texto_mas_tem_titulo(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no("norma-lei-1-2000", "norma", "Lei 1/2000", atributos='{"ano":2000,"x":[1]}')
        consultas = _consultas(semente)

        nota = consultas.ler_nota("norma-lei-1-2000")

        assert (nota.texto, nota.caminho, nota.tags, nota.proxima_pagina) == ("", None, (), None)
        assert nota.atributos == {"ano": 2000}  # só str, int e lista de str entram

    def test_texto_sai_sem_caracteres_de_controle_mas_com_quebras(self, tmp_path: Path) -> None:
        consultas = _documento_com_trechos(tmp_path, ["a\x00b\u200bc\rd\ne\tf\x1b[31m"])

        assert consultas.ler_nota(D1).texto == "abcd\ne\tf[31m"

    def test_cursor_preso_ao_id_e_a_geracao(self, tmp_path: Path) -> None:
        textos = ["a" * 3000, "b" * 3000]
        consultas = _documento_com_trechos(tmp_path, textos)
        cursor = consultas.ler_nota(D1).proxima_pagina
        assert cursor is not None

        assert _codigo(lambda: consultas.ler_nota(f"{D1}#^p-0001", cursor=cursor)) == (
            "QUERY_CURSOR_INVALID"
        )
        assert _codigo(lambda: consultas.ler_nota(D1, cursor="x")) == "QUERY_CURSOR_INVALID"

    @pytest.mark.parametrize("chave", ["", "1", "1:", ":1", "a:b", "-1:0", "1:-1", "1:2:3"])
    def test_chave_de_cursor_malformada_para_leitura_e_invalida(
        self, tmp_path: Path, chave: str
    ) -> None:
        from prometeu.graph.cursor import codificar_cursor, hash_consulta

        consultas = _documento_com_trechos(tmp_path, ["a" * 3000, "b" * 3000])
        cursor = codificar_cursor(
            consulta_sha256=hash_consulta("ler_nota", id=D1), geracao=0, chave=chave
        )

        assert _codigo(lambda: consultas.ler_nota(D1, cursor=cursor)) == "QUERY_CURSOR_INVALID"


# --- vizinhança ----------------------------------------------------------------------------------


def _grafo_de_vizinhanca(tmp_path: Path, **opcoes: Any) -> ConsultasSQLite:
    """D1 no centro: D1→D2 (linka), D3→D1 (linka), D2→norma (cita ×3), D4→norma, D4→tag."""
    semente = _semente(tmp_path)
    for id_no in (D1, D2, D3, D4):
        semente.no(id_no, "documento", f"Doc {id_no[-1]}", arquivo=f"{id_no}.md")
    semente.no(f"{D1}#s-0001", "secao", "Seção", arquivo=f"{D1}.md", ancora="s-0001")
    semente.no(f"{D1}#^p-0001", "trecho", "Trecho", arquivo=f"{D1}.md", ancora="p-0001")
    semente.no("norma-lei-1-2000", "norma", "Lei 1/2000")
    semente.no("tag-x", "tag", "x")
    semente.ligar(D1, D2, "linka")
    semente.ligar(D3, D1, "linka")
    semente.ligar(D2, "norma-lei-1-2000", "cita", ocorrencias=3)
    semente.ligar(D4, "norma-lei-1-2000", "cita")
    semente.ligar(D4, "tag-x", "marcado_com")
    semente.aresta(D1, f"{D1}#s-0001", "contem", f"{D1}.md", f"{D1}#^p-0001", regra="estrutura")
    semente.aresta(
        f"{D1}#s-0001", f"{D1}#^p-0001", "contem", f"{D1}.md", f"{D1}#^p-0001", regra="estrutura"
    )
    return _consultas(semente, **opcoes)


class TestVizinhanca:
    def test_um_salto_traz_sinapses_nos_dois_sentidos_e_a_estrutura(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        resultado = consultas.vizinhanca(D1, saltos=1)

        assert resultado.centro == D1
        assert [(n.id, n.distancia) for n in resultado.nos] == [
            (D1, 0),
            (f"{D1}#s-0001", 1),
            (D2, 1),
            (D3, 1),
        ]
        assert [(a.origem, a.destino, a.tipo.value, a.ocorrencias) for a in resultado.arestas] == [
            (D1, f"{D1}#s-0001", "contem", 1),
            (D1, D2, "linka", 1),
            (D3, D1, "linka", 1),
        ]
        assert resultado.truncado is False
        assert resultado.proxima_pagina is None
        assert resultado.visitados == 4
        assert resultado.geracao == 0

    def test_tres_saltos_e_distancias_exatas(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        resultado = consultas.vizinhanca(D1, saltos=3, limite=100)

        assert [(n.id, n.distancia) for n in resultado.nos] == [
            (D1, 0),
            (f"{D1}#s-0001", 1),
            (D2, 1),
            (D3, 1),
            (f"{D1}#^p-0001", 2),
            ("norma-lei-1-2000", 2),
            (D4, 3),
        ]  # "tag-x" está a 4 saltos
        assert resultado.truncado is False

    def test_dois_saltos_nao_chegam_a_distancia_3(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        ids = [n.id for n in consultas.vizinhanca(D1, saltos=2).nos]

        assert D4 not in ids and "norma-lei-1-2000" in ids

    def test_tipos_de_aresta_limitam_a_travessia(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        so_cita = consultas.vizinhanca(D1, saltos=3, tipos_aresta=frozenset({TipoAresta.CITA}))
        so_contem = consultas.vizinhanca(D1, saltos=3, tipos_aresta=frozenset({TipoAresta.CONTEM}))
        linka_e_cita = consultas.vizinhanca(
            D1, saltos=3, tipos_aresta=frozenset({TipoAresta.LINKA, TipoAresta.CITA})
        )

        assert [n.id for n in so_cita.nos] == [D1]  # D1 não tem `cita` própria
        assert [n.id for n in so_contem.nos] == [D1, f"{D1}#s-0001", f"{D1}#^p-0001"]
        assert {n.id for n in linka_e_cita.nos} == {D1, D2, D3, "norma-lei-1-2000", D4}

    def test_aresta_tem_peso_e_intensidade(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        resultado = consultas.vizinhanca(D2, saltos=1, tipos_aresta=frozenset({TipoAresta.CITA}))

        (aresta,) = resultado.arestas
        assert (aresta.origem, aresta.destino, aresta.tipo) == (
            D2,
            "norma-lei-1-2000",
            TipoAresta.CITA,
        )
        assert (aresta.ocorrencias, aresta.intensidade) == (3, 0.332)

    def test_nos_trazem_grau_e_peso_das_sinapses(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        nos = {n.id: n for n in consultas.vizinhanca(D1, saltos=2).nos}

        assert (nos[D2].grau, nos[D2].peso) == (2, 4)  # linka(1) + cita(3)
        assert (nos[D1].grau, nos[D1].peso) == (2, 2)
        assert (nos[f"{D1}#s-0001"].grau, nos[f"{D1}#s-0001"].peso) == (0, 0)  # só estrutura

    def test_pagina_por_chave_e_as_arestas_se_completam_entre_as_paginas(
        self, tmp_path: Path
    ) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)
        completo = consultas.vizinhanca(D1, saltos=3, limite=100)

        nos: list[str] = []
        arestas: list[tuple[str, str, str]] = []
        cursor = None
        while True:
            pagina = consultas.vizinhanca(D1, saltos=3, limite=2, cursor=cursor)
            assert len(pagina.nos) <= 2
            assert pagina.limite_aplicado == 2
            nos += [n.id for n in pagina.nos]
            arestas += [(a.origem, a.destino, a.tipo.value) for a in pagina.arestas]
            cursor = pagina.proxima_pagina
            assert pagina.truncado == (cursor is not None)
            if cursor is None:
                break

        assert nos == [n.id for n in completo.nos]
        assert sorted(arestas) == sorted(
            (a.origem, a.destino, a.tipo.value) for a in completo.arestas
        )
        assert len(arestas) == len(set(arestas))  # cada aresta sai numa só página

    def test_limite_corta_e_marca_truncado(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        resultado = consultas.vizinhanca(D1, saltos=3, limite=3)

        assert [n.id for n in resultado.nos] == [D1, f"{D1}#s-0001", D2]
        assert resultado.truncado is True
        assert resultado.proxima_pagina is not None

    def test_limite_acima_de_100_e_reduzido(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        assert consultas.vizinhanca(D1, limite=1000).limite_aplicado == 100

    def test_cursor_e_preso_ao_centro_aos_saltos_e_aos_tipos(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)
        cursor = consultas.vizinhanca(D1, saltos=3, limite=2).proxima_pagina
        assert cursor is not None

        for chamada in (
            lambda: consultas.vizinhanca(D2, saltos=3, limite=2, cursor=cursor),
            lambda: consultas.vizinhanca(D1, saltos=2, limite=2, cursor=cursor),
            lambda: consultas.vizinhanca(
                D1, saltos=3, limite=2, tipos_aresta=frozenset({TipoAresta.LINKA}), cursor=cursor
            ),
            lambda: consultas.vizinhanca(D1, saltos=3, cursor="abc"),
        ):
            assert _codigo(chamada) == "QUERY_CURSOR_INVALID"

    def test_teto_de_nos_visitados_corta_de_forma_deterministica(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(modulo, "TETO_BFS_NOS", 3)
        consultas = _grafo_de_vizinhanca(tmp_path)

        um = consultas.vizinhanca(D1, saltos=3, limite=100)
        dois = consultas.vizinhanca(D1, saltos=3, limite=100)

        assert um == dois
        assert um.visitados == 3
        assert [n.id for n in um.nos] == [D1, f"{D1}#s-0001", D2]  # os menores ids do nível 1
        assert um.truncado is True
        assert um.proxima_pagina is None  # tudo o que foi visitado cabe numa página

    def test_no_isolado_devolve_so_ele_mesmo(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        consultas = _consultas(semente)

        resultado = consultas.vizinhanca(D1, saltos=3)

        assert [n.id for n in resultado.nos] == [D1]
        assert resultado.arestas == ()
        assert resultado.truncado is False


# --- caminho -------------------------------------------------------------------------------------


class TestCaminho:
    def test_menor_caminho_nao_dirigido_com_evidencia_de_cada_passo(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        for i in (D1, D2, D3):
            semente.no(i)
        semente.sinapse(D1, D2, "linka", 2)
        semente.aresta(D1, D2, "linka", "notas/b.md", f"{D1}#^p-0002", 4, 9, "links", 3)
        semente.aresta(D1, D2, "linka", "notas/a.md", f"{D1}#^p-0001", 1, 5, "links", 2)
        semente.sinapse(D3, D2, "cita", 1)
        semente.aresta(D3, D2, "cita", "notas/c.md", f"{D3}#^p-0007", 0, 3, "normas", 1)
        consultas = _consultas(semente)

        caminho = consultas.caminho(D1, D3)

        assert caminho is not None
        assert (caminho.origem, caminho.destino) == (D1, D3)
        primeiro, segundo = caminho.passos
        assert (primeiro.origem, primeiro.destino, primeiro.tipo) == (D1, D2, TipoAresta.LINKA)
        assert primeiro.invertido is False
        # a evidência escolhida é a primeira por (nota, trecho, início, fim, regra)
        assert primeiro.evidencia is not None
        assert (
            primeiro.evidencia.nota,
            primeiro.evidencia.ancora,
            primeiro.evidencia.inicio,
            primeiro.evidencia.fim,
            primeiro.evidencia.regra,
            primeiro.evidencia.regra_versao,
        ) == ("notas/a.md", "p-0001", 1, 5, "links", 2)
        # D3 → D2 está guardada ao contrário do sentido do caminho (D2 → D3)
        assert (segundo.origem, segundo.destino, segundo.tipo) == (D3, D2, TipoAresta.CITA)
        assert segundo.invertido is True
        assert segundo.evidencia is not None
        assert segundo.evidencia.nota == "notas/c.md"

    def test_desempate_entre_caminhos_minimos_e_lexicografico_nos_ids(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        origem, destino = "doc-00000001", "doc-00000009"
        meios = ["doc-00000004", "doc-00000003", "doc-00000005"]
        for no in (origem, destino, *meios):
            semente.no(no)
        for meio in meios:
            semente.ligar(origem, meio)
            semente.ligar(meio, destino)
        consultas = _consultas(semente)

        caminho = consultas.caminho(origem, destino)

        assert caminho is not None
        assert [p.destino for p in caminho.passos] == ["doc-00000003", destino]

    def test_caminho_longo_so_com_o_prefixo_lexicografico_possivel(self, tmp_path: Path) -> None:
        """Dois caminhos de 4 passos; o desempate vale em qualquer posição, não só no meio."""
        semente = _semente(tmp_path)
        ids = {k: f"doc-{n:08x}" for n, k in enumerate("OABCDEFGT", start=1)}
        for no in ids.values():
            semente.no(no)
        for a, b in ("OB", "BD", "DF", "FT", "OA", "AC", "CE", "ET", "AD", "CF"):
            semente.ligar(ids[a], ids[b])
        consultas = _consultas(semente)

        caminho = consultas.caminho(ids["O"], ids["T"], saltos_max=6)

        assert caminho is not None
        # caminhos mínimos (4 passos): O-B-D-F-T, O-A-C-E-T, O-A-C-F-T, O-A-D-F-T
        letras = {valor: letra for letra, valor in ids.items()}
        sequencia = [caminho.origem] + [
            p.origem if p.invertido else p.destino for p in caminho.passos
        ]
        assert "".join(letras[s] for s in sequencia) == "OACET"  # < OACFT < OADFT < OBDFT

    def test_mesma_origem_e_destino_e_caminho_de_zero_passos(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        consultas = _consultas(semente)

        caminho = consultas.caminho(D1, D1)

        assert caminho is not None and caminho.passos == ()

    def test_sem_ligacao_ou_alem_dos_saltos_devolve_None(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        cadeia = [f"doc-{i:08x}" for i in range(1, 9)]
        for no in cadeia:
            semente.no(no)
        for a, b in zip(cadeia, cadeia[1:], strict=False):
            semente.ligar(a, b)
        semente.no("doc-000000ff")
        consultas = _consultas(semente)

        assert consultas.caminho(cadeia[0], "doc-000000ff") is None
        assert consultas.caminho(cadeia[0], cadeia[-1], saltos_max=6) is None  # 7 passos
        assert consultas.caminho(cadeia[0], cadeia[-1]) is None  # padrão: 4 saltos
        alcancado = consultas.caminho(cadeia[0], cadeia[6], saltos_max=6)
        assert alcancado is not None and len(alcancado.passos) == 6

    def test_estrutura_contem_nao_serve_de_ponte(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        semente.no(D2)
        semente.no(f"{D1}#s-0001", "secao", arquivo="a.md")
        semente.aresta(D1, f"{D1}#s-0001", "contem", "a.md", f"{D1}#^p-0001")
        semente.aresta(D2, f"{D1}#s-0001", "contem", "a.md", f"{D1}#^p-0001")
        consultas = _consultas(semente)

        assert consultas.caminho(D1, D2) is None

    def test_teto_de_nos_visitados_encerra_a_busca(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(modulo, "TETO_BFS_NOS", 6)
        semente = _semente(tmp_path)
        origem, destino = "doc-00000001", "doc-000000ff"
        semente.no(origem)
        semente.no(destino)
        # origem tem 10 vizinhos e só o décimo liga ao destino: o teto corta antes
        for i in range(2, 12):
            semente.no(f"doc-{i:08x}")
            semente.ligar(origem, f"doc-{i:08x}")
        semente.ligar("doc-0000000b", destino)
        consultas = _consultas(semente)

        assert consultas.caminho(origem, destino, saltos_max=6) is None
        monkeypatch.setattr(modulo, "TETO_BFS_NOS", 50)
        achado = consultas.caminho(origem, destino, saltos_max=6)
        assert achado is not None and len(achado.passos) == 2

    def test_visitados_fica_dentro_do_teto(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        semente.no(D2)
        semente.ligar(D1, D2)
        consultas = _consultas(semente)

        caminho = consultas.caminho(D1, D2)

        assert caminho is not None and 2 <= caminho.visitados <= 50_000

    def test_varios_tipos_na_mesma_ligacao_escolhem_o_menor_tipo(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        semente.no(D2)
        semente.ligar(D1, D2, "menciona")
        semente.ligar(D2, D1, "linka")
        consultas = _consultas(semente)

        caminho = consultas.caminho(D1, D2)

        assert caminho is not None
        assert [p.tipo for p in caminho.passos] == [TipoAresta.LINKA]
        assert caminho.passos[0].invertido is True


# --- relacionados --------------------------------------------------------------------------------


def _grafo_de_relacionados(tmp_path: Path, **opcoes: Any) -> ConsultasSQLite:
    """E(D1)={lgpd, privacidade, art7}, E(D2)={lgpd, art7, art6}, E(D3)={privacidade, art6}."""
    semente = _semente(tmp_path)
    for no in (D1, D2, D3, D4):
        semente.no(no)
    for tag in ("lgpd", "privacidade"):
        semente.no(f"tag-{tag}", "tag", tag)
    semente.no("norma-art-7", "norma")
    semente.no("norma-art-6", "norma")
    semente.no("url-aaaaaaaaaaaaaaaa", "url")
    for doc, entidades in {
        D1: ["tag-lgpd", "tag-privacidade", "norma-art-7"],
        D2: ["tag-lgpd", "norma-art-7", "norma-art-6"],
        D3: ["tag-privacidade", "norma-art-6"],
    }.items():
        for entidade in entidades:
            semente.sinapse(doc, entidade, "marcado_com" if entidade.startswith("tag") else "cita")
    semente.sinapse(D1, "url-aaaaaaaaaaaaaaaa", "menciona")  # URL não é entidade de comparação
    semente.sinapse(D1, D4, "linka")  # nem documento ligado por link
    return _consultas(semente, **opcoes)


class TestRelacionados:
    def test_jaccard_com_4_casas_ordenado_por_valor_e_desempatado_por_id(
        self, tmp_path: Path
    ) -> None:
        consultas = _grafo_de_relacionados(tmp_path)

        d1 = consultas.relacionados(D1)

        assert [(r.id, r.jaccard, r.compartilhadas) for r in d1] == [
            (D2, 0.5, 2),  # {lgpd, art7} / 4
            (D3, 0.25, 1),  # {privacidade} / 4
        ]
        d3 = consultas.relacionados(D3)
        assert [(r.id, r.jaccard) for r in d3] == [(D1, 0.25), (D2, 0.25)]  # empate: id
        assert all(isinstance(r.titulo, str) for r in d3)

    def test_arredonda_para_4_casas(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        for no in (D1, D2):
            semente.no(no)
        for i in range(1, 8):
            semente.no(f"norma-{i}", "norma")
        for i in range(1, 4):  # D1: 1..3 ; D2: 3..7  → inter 1, união 7 → 0.142857…
            semente.sinapse(D1, f"norma-{i}", "cita")
        for i in range(3, 8):
            semente.sinapse(D2, f"norma-{i}", "cita")
        consultas = _consultas(semente)

        (relacionado,) = consultas.relacionados(D1)

        assert relacionado.jaccard == 0.1429

    def test_pessoa_autora_conta_como_entidade_do_documento(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1)
        semente.no(D2)
        semente.no("pessoa-ana-12345678", "pessoa")
        semente.sinapse("pessoa-ana-12345678", D1, "autor_de")
        semente.sinapse("pessoa-ana-12345678", D2, "autor_de")
        consultas = _consultas(semente)

        assert [(r.id, r.jaccard) for r in consultas.relacionados(D1)] == [(D2, 1.0)]

    def test_limite_corta_depois_de_ordenar(self, tmp_path: Path) -> None:
        consultas = _grafo_de_relacionados(tmp_path)

        assert [r.id for r in consultas.relacionados(D1, limite=1)] == [D2]

    def test_documento_sem_entidades_nao_tem_relacionados(self, tmp_path: Path) -> None:
        consultas = _grafo_de_relacionados(tmp_path)

        assert consultas.relacionados(D4) == ()

    def test_so_documentos_tem_relacionados(self, tmp_path: Path) -> None:
        consultas = _grafo_de_relacionados(tmp_path)

        assert _codigo(lambda: consultas.relacionados("norma-art-7")) == "QUERY_INVALID"
        assert _codigo(lambda: consultas.relacionados(f"{D1}#s-0001")) == "QUERY_INVALID"

    def test_candidatos_limitados_em_ordem_de_id_e_avisados_como_truncado(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(modulo, "MAX_CANDIDATOS_RELACIONADOS", 2)
        semente = _semente(tmp_path)
        semente.no("norma-1", "norma")
        for i in range(1, 6):
            semente.no(f"doc-{i:08x}")
            semente.sinapse(f"doc-{i:08x}", "norma-1", "cita")
        consultas = _consultas(semente)

        resultado = consultas.relacionados("doc-00000003")

        assert [r.id for r in resultado] == ["doc-00000001", "doc-00000002"]  # os 2 menores ids
        assert resultado.truncado is True  # type: ignore[attr-defined]
        assert consultas.relacionados("doc-00000001").truncado is True  # type: ignore[attr-defined]

    def test_sem_corte_o_aviso_truncado_e_falso(self, tmp_path: Path) -> None:
        consultas = _grafo_de_relacionados(tmp_path)

        assert consultas.relacionados(D1).truncado is False  # type: ignore[attr-defined]


# --- listar_entidades, listar_tags, estatisticas -----------------------------------------------


def _grafo_de_entidades(tmp_path: Path) -> ConsultasSQLite:
    semente = _semente(tmp_path)
    for doc in (D1, D2):
        semente.no(doc)
    semente.no("norma-a", "norma", "Lei A")
    semente.no("norma-b", "norma", "Lei B")
    semente.no("norma-c", "norma", "Lei C")
    semente.no("norma-d", "norma", "Outra")
    semente.no("julgado-x", "julgado", "STF X")
    semente.ligar(D1, "norma-a", "cita", 3)
    semente.ligar(D2, "norma-a", "cita", 1)
    semente.ligar(D1, "norma-b", "cita", 5)
    semente.ligar(D1, "julgado-x", "cita", 1)
    semente.no("tag-uno", "tag", "uno")
    semente.no("tag-dos", "tag", "dos")
    semente.no("tag-tres", "tag", "tres")
    for doc, tag in ((D1, "uno"), (D2, "uno"), (D1, "dos"), (D2, "tres")):
        semente.sinapse(doc, f"tag-{tag}", "marcado_com")
    return _consultas(semente)


class TestListas:
    def test_entidades_por_peso_com_documentos_e_ocorrencias(self, tmp_path: Path) -> None:
        consultas = _grafo_de_entidades(tmp_path)

        itens = consultas.listar_entidades(TipoNo.NORMA).itens

        assert [(i.id, i.titulo, i.documentos, i.ocorrencias) for i in itens] == [
            ("norma-b", "Lei B", 1, 5),
            ("norma-a", "Lei A", 2, 4),
            ("norma-c", "Lei C", 0, 0),
            ("norma-d", "Outra", 0, 0),
        ]
        assert consultas.listar_entidades(TipoNo.JULGADO).itens[0].id == "julgado-x"
        assert consultas.listar_entidades(TipoNo.PESSOA).itens == ()

    def test_entidades_por_nome_e_prefixo(self, tmp_path: Path) -> None:
        consultas = _grafo_de_entidades(tmp_path)

        por_nome = consultas.listar_entidades(TipoNo.NORMA, ordem="nome").itens
        com_prefixo = consultas.listar_entidades(TipoNo.NORMA, prefixo="Lei ", ordem="nome").itens

        assert [i.titulo for i in por_nome] == ["Lei A", "Lei B", "Lei C", "Outra"]
        assert [i.titulo for i in com_prefixo] == ["Lei A", "Lei B", "Lei C"]
        assert consultas.listar_entidades(TipoNo.NORMA, prefixo="Lei B").itens[0].id == "norma-b"
        assert consultas.listar_entidades(TipoNo.NORMA, prefixo="lei").itens == ()  # com caixa

    @pytest.mark.parametrize("ordem", ["peso", "nome"])
    def test_paginacao_por_chave_das_entidades(self, tmp_path: Path, ordem: str) -> None:
        consultas = _grafo_de_entidades(tmp_path)
        todos = [i.id for i in consultas.listar_entidades(TipoNo.NORMA, ordem=ordem).itens]

        vistos: list[str] = []
        cursor = None
        while True:
            pagina = consultas.listar_entidades(TipoNo.NORMA, ordem=ordem, limite=1, cursor=cursor)
            vistos += [i.id for i in pagina.itens]
            cursor = pagina.proxima_pagina
            if cursor is None:
                break

        assert vistos == todos and len(todos) == 4

    def test_cursor_de_entidades_e_preso_ao_tipo_ordem_e_prefixo(self, tmp_path: Path) -> None:
        consultas = _grafo_de_entidades(tmp_path)
        cursor = consultas.listar_entidades(TipoNo.NORMA, limite=1).proxima_pagina
        assert cursor is not None

        for chamada in (
            lambda: consultas.listar_entidades(TipoNo.JULGADO, limite=1, cursor=cursor),
            lambda: consultas.listar_entidades(TipoNo.NORMA, ordem="nome", limite=1, cursor=cursor),
            lambda: consultas.listar_entidades(TipoNo.NORMA, prefixo="L", limite=1, cursor=cursor),
        ):
            assert _codigo(chamada) == "QUERY_CURSOR_INVALID"

    def test_tags_por_documentos_e_paginacao(self, tmp_path: Path) -> None:
        consultas = _grafo_de_entidades(tmp_path)

        itens = consultas.listar_tags().itens

        assert [(i.tag, i.documentos) for i in itens] == [("uno", 2), ("dos", 1), ("tres", 1)]
        vistos: list[str] = []
        cursor = None
        while True:
            pagina = consultas.listar_tags(limite=2, cursor=cursor)
            vistos += [i.tag for i in pagina.itens]
            cursor = pagina.proxima_pagina
            if cursor is None:
                break
        assert vistos == ["uno", "dos", "tres"]

    def test_listas_vazias_nao_geram_cursor(self, tmp_path: Path) -> None:
        consultas = _consultas(_semente(tmp_path))

        for pagina in (
            consultas.listar_tags(),
            consultas.listar_entidades(TipoNo.URL),
            consultas.buscar("alfa"),
        ):
            assert (pagina.itens, pagina.proxima_pagina) == ((), None)

    def test_estatisticas(self, tmp_path: Path) -> None:
        semente = _semente(tmp_path)
        semente.no(D1, arquivo="a.md")
        semente.no(D2, arquivo="b.md")
        semente.no("norma-a", "norma")
        semente.ligar(D1, "norma-a", "cita", 2)
        semente.aresta(D1, f"{D1}#s-0001", "contem", "a.md", f"{D1}#^p-0001")
        semente.diagnostico("a.md", "LINK_TARGET_MISSING", 3)
        semente.diagnostico("b.md", "LINK_TARGET_MISSING", 2)
        semente.diagnostico("b.md", "INDEX_LIMIT", 1)
        semente.avancar_geracao()
        consultas = _consultas(semente)

        estatisticas = consultas.estatisticas()

        assert estatisticas.nos_por_tipo == {"documento": 2, "norma": 1}
        assert estatisticas.arestas_por_tipo == {"cita": 2, "contem": 1}
        assert estatisticas.arquivos == 3  # a.md, b.md e o arquivo das ocorrências de `ligar`
        assert estatisticas.avisos_por_codigo == {"INDEX_LIMIT": 1, "LINK_TARGET_MISSING": 5}
        assert (estatisticas.indice.esquema, estatisticas.indice.geracao) == (1, 1)
        assert estatisticas.indice.prometeu  # versão gravada no meta

    def test_estatisticas_de_indice_vazio(self, tmp_path: Path) -> None:
        estatisticas = _consultas(_semente(tmp_path)).estatisticas()

        assert estatisticas.nos_por_tipo == {}
        assert estatisticas.arestas_por_tipo == {}
        assert (estatisticas.arquivos, estatisticas.avisos_por_codigo) == (0, {})


# --- subgrafo (web) ------------------------------------------------------------------------------


def _grafo_global(tmp_path: Path) -> ConsultasSQLite:
    """Pesos: D1=6 (5 cita + 1 linka), N1=6, D2=3, T1=2, D3=1, D4=0."""
    semente = _semente(tmp_path)
    for doc in (D1, D2, D3, D4):
        semente.no(doc, "documento", f"Doc {doc[-1]}", arquivo=f"{doc}.md")
    semente.no(f"{D1}#s-0001", "secao", "Seção", arquivo=f"{D1}.md")
    semente.no(f"{D1}#^p-0001", "trecho", "Trecho", arquivo=f"{D1}.md")
    semente.no("norma-n1", "norma", "Lei N1")
    semente.no("tag-t1", "tag", "x")
    semente.ligar(D1, "norma-n1", "cita", 5)
    semente.ligar(D2, "norma-n1", "cita", 1)
    semente.ligar(D2, "tag-t1", "marcado_com", 2)
    semente.ligar(D3, D1, "linka", 1)
    semente.aresta(D1, f"{D1}#s-0001", "contem", f"{D1}.md", f"{D1}#^p-0001")
    return _consultas(semente)


class TestSubgrafoGlobal:
    def test_sem_filtros_traz_documentos_e_entidades_sem_estrutura(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        grafo = consultas.subgrafo(FiltroGrafo(), limite_nos=100)

        assert [n.id for n in grafo.nos] == [D1, "norma-n1", D2, "tag-t1", D3, D4]
        assert [(n.id, n.peso, n.grau) for n in grafo.nos][:3] == [
            (D1, 6, 2),
            ("norma-n1", 6, 2),
            (D2, 3, 2),
        ]
        assert [(a.origem, a.destino, a.tipo.value, a.ocorrencias) for a in grafo.arestas] == [
            (D1, "norma-n1", "cita", 5),
            (D2, "norma-n1", "cita", 1),
            (D2, "tag-t1", "marcado_com", 2),
            (D3, D1, "linka", 1),
        ]
        assert [a.intensidade for a in grafo.arestas] == [0.429, 0.166, 0.263, 0.166]
        assert (grafo.parcial, grafo.truncado) == (False, False)
        assert (grafo.total_nos, grafo.total_arestas, grafo.geracao) == (6, 4, 0)
        assert grafo.centro is None and grafo.proxima_pagina is None

    def test_limite_de_nos_fica_com_os_de_maior_peso_e_declara_parcial(
        self, tmp_path: Path
    ) -> None:
        consultas = _grafo_global(tmp_path)

        grafo = consultas.subgrafo(FiltroGrafo(), limite_nos=3)

        assert [n.id for n in grafo.nos] == [D1, "norma-n1", D2]  # peso 6, 6 (id), 3
        assert grafo.parcial is True
        assert grafo.total_nos == 6 and grafo.total_arestas == 4  # o universo, não o recorte
        assert [(a.origem, a.destino) for a in grafo.arestas] == [
            (D1, "norma-n1"),
            (D2, "norma-n1"),
        ]  # só arestas entre os nós mantidos

    @pytest.mark.parametrize("limite", [0, -1, 10_001, True, "5", None])
    def test_limite_de_nos_fora_de_1_a_10000_e_QUERY_INVALID(
        self, tmp_path: Path, limite: Any
    ) -> None:
        consultas = _grafo_global(tmp_path)

        assert _codigo(lambda: consultas.subgrafo(FiltroGrafo(), limite_nos=limite)) == (
            "QUERY_INVALID"
        )
        assert consultas.subgrafo(FiltroGrafo(), limite_nos=10_000).parcial is False

    def test_limite_padrao_e_2000(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        assert consultas.subgrafo(FiltroGrafo()).limite_aplicado == 2000

    def test_filtro_por_tipo_de_no(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        so_docs = consultas.subgrafo(FiltroGrafo(tipos=frozenset({TipoNo.DOCUMENTO})))
        estrutura = consultas.subgrafo(FiltroGrafo(tipos=frozenset({TipoNo.TRECHO, TipoNo.SECAO})))

        assert [n.id for n in so_docs.nos] == [D1, D3, D2, D4]  # D1 e D3 têm o linka (peso 1)
        assert [(a.origem, a.destino) for a in so_docs.arestas] == [(D3, D1)]
        assert estrutura.nos == () and estrutura.arestas == ()  # trecho e seção nunca no global

    def test_filtro_por_tipo_de_aresta(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        grafo = consultas.subgrafo(FiltroGrafo(tipos_aresta=frozenset({TipoAresta.CITA})))

        assert [(a.origem, a.destino) for a in grafo.arestas] == [
            (D1, "norma-n1"),
            (D2, "norma-n1"),
        ]
        pesos = {n.id: n.peso for n in grafo.nos}
        assert pesos[D2] == 1 and pesos[D3] == 0  # o peso conta só as arestas que passaram

    def test_intensidade_minima_corta_pelo_peso_equivalente(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        grafo = consultas.subgrafo(FiltroGrafo(intensidade_min=0.4))  # exige >= 5 ocorrências
        zero = consultas.subgrafo(FiltroGrafo(intensidade_min=0.0))
        um = consultas.subgrafo(FiltroGrafo(intensidade_min=1.0))

        assert [(a.origem, a.destino) for a in grafo.arestas] == [(D1, "norma-n1")]
        assert len(zero.arestas) == 4 and um.arestas == ()

    @pytest.mark.parametrize("valor", [-0.1, 1.01, float("nan"), float("inf"), True, "0.5"])
    def test_intensidade_minima_fora_de_0_a_1_e_QUERY_INVALID(
        self, tmp_path: Path, valor: Any
    ) -> None:
        consultas = _grafo_global(tmp_path)

        assert _codigo(lambda: consultas.subgrafo(FiltroGrafo(intensidade_min=valor))) == (
            "QUERY_INVALID"
        )

    def test_filtro_por_tag_fica_com_documentos_marcados_e_seus_vizinhos(
        self, tmp_path: Path
    ) -> None:
        consultas = _grafo_global(tmp_path)

        grafo = consultas.subgrafo(FiltroGrafo(tag="x"))

        assert {n.id for n in grafo.nos} == {D2, "norma-n1", "tag-t1"}
        assert [(a.origem, a.destino) for a in grafo.arestas] == [
            (D2, "norma-n1"),
            (D2, "tag-t1"),
        ]
        assert consultas.subgrafo(FiltroGrafo(tag="nada")).nos == ()

    def test_grafo_vazio(self, tmp_path: Path) -> None:
        grafo = _consultas(_semente(tmp_path)).subgrafo(FiltroGrafo())

        assert (grafo.nos, grafo.arestas, grafo.parcial, grafo.total_nos) == ((), (), False, 0)


class TestSubgrafoComFoco:
    def test_foco_usa_a_vizinhanca_e_inclui_estrutura_do_documento(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        grafo = consultas.subgrafo(FiltroGrafo(foco=D1, saltos=1), limite_nos=100)

        assert grafo.centro == D1
        assert [(n.id, n.distancia) for n in grafo.nos] == [
            (D1, 0),
            (f"{D1}#s-0001", 1),
            (D3, 1),
            ("norma-n1", 1),
        ]
        assert {(a.origem, a.destino) for a in grafo.arestas} == {
            (D1, f"{D1}#s-0001"),
            (D3, D1),
            (D1, "norma-n1"),
        }
        assert grafo.parcial is False

    def test_foco_respeita_limite_de_nos_filtros_e_saltos(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        pequeno = consultas.subgrafo(FiltroGrafo(foco=D1, saltos=3), limite_nos=2)
        so_entidades = consultas.subgrafo(
            FiltroGrafo(foco=D1, saltos=3, tipos=frozenset({TipoNo.NORMA}))
        )
        so_cita = consultas.subgrafo(
            FiltroGrafo(foco=D1, saltos=3, tipos_aresta=frozenset({TipoAresta.CITA}))
        )

        assert [n.id for n in pequeno.nos] == [D1, f"{D1}#s-0001"]
        assert pequeno.parcial is True and pequeno.total_nos > 2
        assert [n.id for n in so_entidades.nos] == [D1, "norma-n1"]  # o foco nunca é filtrado
        assert {n.id for n in so_cita.nos} == {D1, "norma-n1", D2}
        assert _codigo(lambda: consultas.subgrafo(FiltroGrafo(foco="doc-ffffffff"))) == (
            "QUERY_NOT_FOUND"
        )
        assert _codigo(lambda: consultas.subgrafo(FiltroGrafo(foco="X;"))) == "QUERY_INVALID"

    def test_foco_com_intensidade_minima_nao_atravessa_arestas_fracas(self, tmp_path: Path) -> None:
        consultas = _grafo_global(tmp_path)

        grafo = consultas.subgrafo(FiltroGrafo(foco=D1, saltos=3, intensidade_min=0.4))

        assert {n.id for n in grafo.nos} == {D1, "norma-n1"}  # só D1→N1 (5) passa; contem pesa 1


# --- prazo, leitura somente, threads, logs ------------------------------------------------------


class TestPrazoEIsolamento:
    def _grande(self, tmp_path: Path, **opcoes: Any) -> ConsultasSQLite:
        semente = _semente(tmp_path)
        semente.conexao.execute("BEGIN")
        semente.conexao.executemany(
            "INSERT INTO nos (id, tipo, titulo, atributos) VALUES (?, 'documento', ?, '{}')",
            [(f"doc-{i:08x}", f"Documento {i}") for i in range(20_000)],
        )
        semente.conexao.executemany(
            "INSERT INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, inicio, fim, "
            "regra, regra_versao, prometeu_versao) "
            "VALUES (?, ?, 'linka', ?, 'x', 0, 1, 'r', 1, 'v')",
            [
                (f"doc-{i:08x}", f"doc-{(i + 1) % 20_000:08x}", semente.arquivo("a.md"))
                for i in range(20_000)
            ],
        )
        semente.conexao.execute("COMMIT")
        return _consultas(semente, **opcoes)

    def test_prazo_estourado_dentro_do_sqlite_e_QUERY_TIMEOUT(self, tmp_path: Path) -> None:
        consultas = self._grande(tmp_path, prazo_s=1e-9)

        with pytest.raises(GraphIndexError) as caught:
            consultas.estatisticas()

        assert caught.value.code == "QUERY_TIMEOUT"
        assert caught.value.exit_code == 8

    def test_consulta_seguinte_funciona_depois_de_um_timeout(self, tmp_path: Path) -> None:
        consultas = self._grande(tmp_path, prazo_s=1e-9)
        with pytest.raises(GraphIndexError):
            consultas.estatisticas()

        consultas._prazo_s = 30.0  # type: ignore[attr-defined]
        assert consultas.estatisticas().nos_por_tipo == {"documento": 20_000}

    def test_o_arquivo_do_indice_nao_muda_com_nenhuma_consulta(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)
        db = tmp_path / "indice.sqlite"
        antes = hashlib.sha256(db.read_bytes()).hexdigest()

        consultas.buscar("doc")
        consultas.ler_nota(D1)
        consultas.vizinhanca(D1, saltos=3)
        consultas.caminho(D1, D4, saltos_max=6)
        consultas.relacionados(D1)
        consultas.listar_entidades(TipoNo.NORMA)
        consultas.listar_tags()
        consultas.estatisticas()
        consultas.subgrafo(FiltroGrafo())

        assert hashlib.sha256(db.read_bytes()).hexdigest() == antes

    def test_a_conexao_e_somente_leitura(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)

        conexao = consultas._conexao_da_thread()  # type: ignore[attr-defined]

        assert conexao.execute("PRAGMA query_only").fetchone()[0] == 1
        assert conexao.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        with pytest.raises(sqlite3.DatabaseError):
            conexao.execute("DELETE FROM nos")

    def test_consultas_de_outra_thread_usam_conexao_propria(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)
        resultados: list[Any] = []

        def trabalhar() -> None:
            try:
                resultados.append(consultas.vizinhanca(D1, saltos=1).visitados)
            except BaseException as erro:  # noqa: BLE001 - o teste precisa ver qualquer falha
                resultados.append(erro)

        threads = [threading.Thread(target=trabalhar) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert resultados == [4, 4, 4]

    def test_apos_fechar_a_proxima_consulta_reabre(self, tmp_path: Path) -> None:
        consultas = _grafo_de_vizinhanca(tmp_path)
        consultas.fechar()

        assert consultas.estatisticas().arquivos > 0

    def test_nenhuma_consulta_usa_offset(self) -> None:
        fonte = Path(modulo.__file__).read_text(encoding="utf-8")

        assert "OFFSET" not in fonte.upper()
