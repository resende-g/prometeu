"""Testes de segurança T13: DoS por grafo grande, consulta cara.

Tetos da seção 10 do design, limite_nos, prazo por progress_handler,
teto de bytes da resposta, BFS com no máx. 50.000 nós visitados.
"""

from pathlib import Path

import pytest


class TestLimitesConsultaGrafo:
    """Grafo (gate G/H/I): tetos de consulta."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas tetos vizinhanca/caminho/buscar")
    def test_vizinhanca_respeita_limite_nos_100(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        from prometeu.graph.store import criar_esquema

        criar_esquema(db)
        consultas = ConsultasSQLite(db)
        # cria grafo grande sintético
        consultas.inserir_grafo_teste(nos=1000, arestas=5000)

        resultado = consultas.vizinhanca("no-central", saltos=3, limite=100)
        assert len(resultado.nos) <= 100
        assert resultado.truncado is True or len(resultado.nos) < 1000

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas tetos vizinhanca/caminho/buscar")
    def test_caminho_respeita_saltos_max_6(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        from prometeu.graph.store import criar_esquema

        criar_esquema(db)
        consultas = ConsultasSQLite(db)
        consultas.inserir_grafo_teste(nos=100, arestas=200)

        caminho = consultas.caminho("a", "b", saltos_max=6)
        if caminho:
            assert len(caminho.passos) <= 6

    @pytest.mark.xfail(strict=True, reason="gate G: G12 buscar limite 50 por página")
    def test_buscar_respeita_limite_50_por_pagina(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        from prometeu.graph.store import criar_esquema

        criar_esquema(db)
        consultas = ConsultasSQLite(db)
        consultas.inserir_grafo_teste(nos=200, arestas=500)

        resultado = consultas.buscar("termo", limite=50)
        assert len(resultado.itens) <= 50

    @pytest.mark.xfail(strict=True, reason="gate G: G9 progress_handler QUERY_TIMEOUT")
    def test_consulta_com_prazo_2s_mcp_5s_web(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        from prometeu.graph.store import criar_esquema

        criar_esquema(db)
        consultas = ConsultasSQLite(db)
        # consulta que demoraria mais que o prazo
        consultas.inserir_grafo_teste(nos=10000, arestas=50000)

        import time

        inicio = time.monotonic()
        try:
            consultas.vizinhanca("no-central", saltos=3, limite=100)
        except Exception as e:
            # deve lançar QUERY_TIMEOUT
            assert "timeout" in str(e).lower() or "QUERY_TIMEOUT" in str(e)
        duracao = time.monotonic() - inicio
        assert duracao < 3.0  # prazo de 2s + margem

    @pytest.mark.xfail(strict=True, reason="gate G: G12 teto resposta MCP 32 KiB")
    def test_resposta_mcp_limitada_32_kib(self, tmp_path: Path) -> None:
        from prometeu.mcp.tools.grafo import serializar_resposta_vizinhanca

        # cria resultado grande
        class FakeResultado:
            nos = [{"id": f"n{i}", "tipo": "documento", "titulo": "x" * 100} for i in range(1000)]
            arestas = []
            truncado = True
            proxima_pagina = "cursor-xyz"

        dados = serializar_resposta_vizinhanca(FakeResultado())
        import json

        tamanho = len(json.dumps(dados, separators=(",", ":"), ensure_ascii=False).encode())
        assert tamanho <= 32 * 1024  # 32 KiB

    @pytest.mark.xfail(strict=True, reason="gate I: I6 teto resposta web 8 MiB")
    def test_resposta_web_limitada_8_mib(self, tmp_path: Path) -> None:
        from prometeu.web.api import serializar_grafo_completo

        class FakeGrafo:
            nos = [
                {"id": f"n{i}", "tipo": "documento", "titulo": "x" * 200, "grau": 10}
                for i in range(10000)
            ]
            arestas = [
                {"origem": f"n{i}", "destino": f"n{i + 1}", "tipo": "linka", "ocorrencias": 1}
                for i in range(9999)
            ]
            total_nos = 10000
            total_arestas = 9999
            parcial = True
            geracao = 1

        dados = serializar_grafo_completo(FakeGrafo(), limite_nos=2000)
        import json

        tamanho = len(json.dumps(dados, separators=(",", ":"), ensure_ascii=False).encode())
        assert tamanho <= 8 * 1024 * 1024  # 8 MiB

    @pytest.mark.xfail(strict=True, reason="gate G: G12 BFS máx 50.000 nós visitados")
    def test_bfs_vizinhanca_nao_visita_mais_de_50000_nos(self, tmp_path: Path) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        from prometeu.graph.store import criar_esquema

        criar_esquema(db)
        consultas = ConsultasSQLite(db)
        # grafo denso que faria BFS explodir
        consultas.inserir_grafo_denso(nos=20000, arestas_por_no=100)

        # a consulta deve completar sem visitar mais de 50k nós
        consultas.vizinhanca("no-inicial", saltos=3, limite=100)
        assert consultas._nodos_visitados_ultima_consulta <= 50_000


class TestLimitesConsultaWeb:
    """Web (gate I): limite_nos no /api/grafo."""

    @pytest.mark.xfail(strict=True, reason="gate I: I6 /api/grafo limite_nos padrão 2000 máx 10000")
    def test_api_grafo_respeita_limite_nos_padrao_2000(self, tmp_path: Path) -> None:
        from prometeu.web.api import obter_grafo_completo

        db = tmp_path / "indice.sqlite"
        from prometeu.graph.store import criar_esquema

        criar_esquema(db)
        from prometeu.graph.consultas import ConsultasSQLite

        consultas = ConsultasSQLite(db)
        consultas.inserir_grafo_teste(nos=5000, arestas=10000)

        resultado = obter_grafo_completo(consultas, limite_nos=2000)
        assert len(resultado.nos) <= 2000
        assert resultado.parcial is True
        assert resultado.total_nos == 5000

    @pytest.mark.xfail(strict=True, reason="gate I: I6 /api/grafo limite_nos máx 10000")
    def test_api_grafo_recusa_limite_nos_acima_10000(self) -> None:
        from prometeu.graph.consultas import ConsultasSQLite
        from prometeu.web.api import obter_grafo_completo

        with pytest.raises(ValueError) as caught:
            obter_grafo_completo(ConsultasSQLite(Path("/tmp/x.sqlite")), limite_nos=15000)
        assert "10000" in str(caught.value) or "limite" in str(caught.value).lower()
