"""Testes de segurança T13: DoS por grafo grande, consulta cara.

Tetos da seção 10 do design, ``limite_nos``, prazo por ``progress_handler``, teto de bytes da
resposta, BFS com no máx. 50.000 nós visitados.

Os grafos são semeados com ``seg_apoio.semear_grafo`` (semente fixa) pelas colunas da seção 4.4
da arquitetura. Códigos: ``QUERY_TIMEOUT`` é ``GraphIndexError`` (exit 8, HTTP 504);
``QUERY_INVALID`` é ``InputError`` (exit 2, HTTP 400).

Nomes a confirmar na G12 (``graph/limites.py`` e ``ConsultasSQLite``): as constantes
``PRAZO_CONSULTA_MCP_S``, ``PRAZO_CONSULTA_WEB_S``, ``TETO_BFS_NOS``, ``TETO_RESPOSTA_MCP_BYTES``,
``TETO_RESPOSTA_WEB_BYTES``; o argumento ``prazo_s`` do construtor; o campo ``visitados`` de
``Subgrafo``. Na I5/I6: ``ServidorWeb(prazo_consulta_s=...)``.
"""

import time
from pathlib import Path

import pytest
from seg_apoio import chamar_ferramenta, requisitar, semear_grafo, servidor_web

from prometeu.document.contracts import GraphIndexError, InputError

_KIB = 1024
_MIB = 1024 * 1024


def _id(i: int) -> str:
    return f"doc-{i:08x}"


class TestConstantesDeLimite:
    @pytest.mark.xfail(strict=True, reason="gate G: G12 tetos em graph/limites.py")
    def test_tetos_e_prazos_do_design(self) -> None:
        from prometeu.graph import limites

        assert limites.PRAZO_CONSULTA_MCP_S == 2.0
        assert limites.PRAZO_CONSULTA_WEB_S == 5.0
        assert limites.TETO_BFS_NOS == 50_000
        assert limites.TETO_RESPOSTA_MCP_BYTES == 32 * _KIB
        assert limites.TETO_RESPOSTA_WEB_BYTES == 8 * _MIB


class TestLimitesConsultaGrafo:
    """Grafo (gate G): tetos de consulta."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 vizinhança respeita limite de nós")
    def test_vizinhanca_respeita_limite_nos_100(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        centro = semear_grafo(db, nos=1000, arestas_por_no=5)

        resultado = ConsultasSQLite(db).vizinhanca(centro, saltos=3, limite=100)

        assert len(resultado.nos) == 100
        assert resultado.truncado is True  # 3 saltos alcançam bem mais de 100 nós

    @pytest.mark.xfail(strict=True, reason="gate G: G12 caminho respeita saltos_max")
    def test_caminho_respeita_saltos_max_6(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_grafo(db, nos=100, arestas_por_no=1)  # só o anel: distância = diferença de índice
        consultas = ConsultasSQLite(db)

        a_seis = consultas.caminho(_id(0), _id(6), saltos_max=6)
        a_oito = consultas.caminho(_id(0), _id(8), saltos_max=6)

        assert a_seis is not None
        assert len(a_seis.passos) == 6
        assert a_oito is None  # existe, mas passa de 6 saltos: não é devolvido

    @pytest.mark.xfail(strict=True, reason="gate G: G12 buscar limite 50 por página")
    def test_buscar_reduz_limite_ao_teto_de_50_e_pagina(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_grafo(db, nos=200, titulo_extra="termo")

        resultado = ConsultasSQLite(db).buscar("termo", limite=500)

        assert resultado.limite_aplicado == 50
        assert len(resultado.itens) == 50
        assert resultado.proxima_pagina is not None  # os outros 150 vêm por cursor

    @pytest.mark.xfail(strict=True, reason="gate G: G12 limite fora do esquema é QUERY_INVALID")
    @pytest.mark.parametrize("limite", [0, -1, "10"])
    def test_buscar_recusa_limite_fora_do_esquema(self, tmp_path: Path, limite: object) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        semear_grafo(db, nos=5)

        with pytest.raises(InputError) as caught:
            ConsultasSQLite(db).buscar("Documento", limite=limite)  # type: ignore[arg-type]
        assert caught.value.code == "QUERY_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate G: G12 BFS máx 50.000 nós visitados")
    def test_bfs_vizinhanca_nao_visita_mais_de_50000_nos(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        centro = semear_grafo(db, nos=60_000, arestas_por_no=2, concentrador=True)

        resultado = ConsultasSQLite(db).vizinhanca(centro, saltos=3, limite=100)

        assert resultado.visitados <= 50_000
        assert resultado.truncado is True
        assert len(resultado.nos) <= 100


class TestPrazoDaConsulta:
    """Prazo por ``set_progress_handler``: ``QUERY_TIMEOUT`` exato, nunca consulta sem prazo."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 progress_handler QUERY_TIMEOUT")
    def test_consulta_estourando_o_prazo_levanta_QUERY_TIMEOUT_no_tempo(
        self, tmp_path: Path
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        centro = semear_grafo(db, nos=20_000, arestas_por_no=5)
        consultas = ConsultasSQLite(db, prazo_s=0.001)  # prazo ínfimo: estoura sempre

        inicio = time.monotonic()
        with pytest.raises(GraphIndexError) as caught:
            consultas.vizinhanca(centro, saltos=3, limite=100)
        duracao = time.monotonic() - inicio

        assert caught.value.code == "QUERY_TIMEOUT"
        assert caught.value.exit_code == 8
        assert duracao < 2.0  # interrompida pelo prazo, não ao fim da consulta

    @pytest.mark.xfail(strict=True, reason="gate G: G12 QUERY_TIMEOUT vira isError no MCP")
    def test_mcp_devolve_isError_com_codigo_QUERY_TIMEOUT(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        centro = semear_grafo(db, nos=20_000, arestas_por_no=5)

        erro, corpo = chamar_ferramenta(
            ConsultasSQLite(db, prazo_s=0.001), "vizinhanca", {"id": centro, "saltos": 3}
        )

        assert erro is True
        assert corpo["codigo"] == "QUERY_TIMEOUT"
        assert corpo["mensagem"]


class TestTetoDeRespostaMCP:
    @pytest.mark.xfail(strict=True, reason="gate H: H6 teto de resposta MCP 32 KiB")
    def test_resposta_mcp_limitada_a_32_kib_e_aponta_o_resto(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        centro = semear_grafo(db, nos=1000, arestas_por_no=5, titulo_extra="x" * 300)

        erro, corpo = chamar_ferramenta(
            ConsultasSQLite(db), "vizinhanca", {"id": centro, "saltos": 3, "limite": 100}
        )

        assert erro is False
        assert len(_compacto(corpo)) <= 32 * _KIB
        assert corpo["proxima_pagina"] is not None  # cortado, e o resto é alcançável


def _compacto(corpo: object) -> bytes:
    import json

    return json.dumps(corpo, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class TestLimitesConsultaWeb:
    """Web (gate I): limite_nos, prazo e teto de bytes no /api/grafo."""

    @pytest.mark.xfail(strict=True, reason="gate I: I6 /api/grafo limite_nos padrão 2000")
    def test_api_grafo_respeita_limite_nos_padrao_2000(self, tmp_path: Path) -> None:
        def semear(vault: Path) -> None:
            semear_grafo(vault / ".prometeu" / "indice.sqlite", nos=5000, arestas_por_no=2)

        with servidor_web(tmp_path, preparar=semear) as servidor:
            resposta = requisitar(servidor, "GET", "/api/grafo")

        corpo = resposta.json()
        assert resposta.status == 200
        assert len(corpo["nos"]) <= 2000
        assert corpo["parcial"] is True
        assert corpo["total_nos"] == 5000

    @pytest.mark.xfail(strict=True, reason="gate I: I6 /api/grafo limite_nos máx 10000")
    def test_api_grafo_recusa_limite_nos_acima_de_10000_com_400(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path, indexar=True) as servidor:
            resposta = requisitar(servidor, "GET", "/api/grafo?limite_nos=15000")

        assert resposta.status == 400
        assert resposta.json()["codigo"] == "QUERY_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I6 teto resposta web 8 MiB")
    def test_resposta_web_com_10000_nos_cabe_em_8_mib(self, tmp_path: Path) -> None:
        def semear(vault: Path) -> None:
            semear_grafo(
                vault / ".prometeu" / "indice.sqlite",
                nos=10_000,
                arestas_por_no=2,
                titulo_extra="x" * 200,
            )

        with servidor_web(tmp_path, preparar=semear) as servidor:
            resposta = requisitar(servidor, "GET", "/api/grafo?limite_nos=10000", prazo_s=15)

        assert resposta.status == 200
        assert len(resposta.corpo) <= 8 * _MIB
        assert resposta.json()["total_nos"] == 10_000

    @pytest.mark.xfail(strict=True, reason="gate I: I6 QUERY_TIMEOUT vira 504")
    def test_consulta_estourando_o_prazo_vira_504_QUERY_TIMEOUT(self, tmp_path: Path) -> None:
        def semear(vault: Path) -> None:
            semear_grafo(vault / ".prometeu" / "indice.sqlite", nos=20_000, arestas_por_no=5)

        with servidor_web(tmp_path, preparar=semear, prazo_consulta_s=0.001) as servidor:
            resposta = requisitar(servidor, "GET", f"/api/grafo?foco={_id(0)}&saltos=3")

        assert resposta.status == 504
        assert resposta.json()["codigo"] == "QUERY_TIMEOUT"
