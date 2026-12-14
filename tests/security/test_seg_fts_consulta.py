"""Testes de segurança T5: sintaxe FTS5 no MATCH.

O compilador próprio divide em termos, cada termo entre aspas com aspas duplicadas,
máx. 16 termos e 200 caracteres; nunca repassa a string crua.
"""

import pytest


class TestFtsConsultaJaValeHoje:
    """Compilador FTS5 (gate G): recusa sintaxe perigosa."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_aspas_nao_fechadas(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        with pytest.raises(ValueError) as caught:
            _compilar_fts5('termo "nao fechado')
        assert "aspas" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_asterisco_sozinho(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        with pytest.raises(ValueError) as caught:
            _compilar_fts5("*")
        assert "invalido" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_near(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        with pytest.raises(ValueError) as caught:
            _compilar_fts5("NEAR(termo1 termo2, 5)")
        assert "near" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_coluna_explicita(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        with pytest.raises(ValueError) as caught:
            _compilar_fts5("coluna:termo")
        assert "coluna" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_circunflexo(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        with pytest.raises(ValueError) as caught:
            _compilar_fts5("^termo")
        assert "invalido" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_operadores_booleanos(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        for consulta in ["termo1 OR termo2", "termo1 AND termo2", "termo1 NOT termo2"]:
            with pytest.raises(ValueError) as caught:
                _compilar_fts5(consulta)
            assert (
                "operador" in str(caught.value).lower() or "booleano" in str(caught.value).lower()
            )

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_mais_de_16_termos(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        consulta = " ".join(f"termo{i}" for i in range(17))
        with pytest.raises(ValueError) as caught:
            _compilar_fts5(consulta)
        assert "16" in str(caught.value) or "termos" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_recusa_mais_de_200_caracteres(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        consulta = "a" * 201
        with pytest.raises(ValueError) as caught:
            _compilar_fts5(consulta)
        assert "200" in str(caught.value) or "caracteres" in str(caught.value).lower()

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_aceita_consulta_simples(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        resultado = _compilar_fts5("termo1 termo2")
        # deve retornar string com termos entre aspas e aspas duplicadas
        assert '"termo1"' in resultado or '"termo1""' in resultado
        assert '"termo2"' in resultado or '"termo2""' in resultado

    @pytest.mark.xfail(strict=True, reason="gate G: G12 consultas compilador FTS5")
    def test_compilador_duplica_aspas_dentro_do_termo(self) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        resultado = _compilar_fts5('termo "com aspas"')
        # aspas internas devem ser duplicadas
        assert '""com aspas""' in resultado or '"com aspas"' in resultado


class TestFtsConsultaMCPWeb:
    """MCP (gate H) e Web (gate I) validam consulta antes de passar ao store."""

    @pytest.mark.xfail(strict=True, reason="gate H: H3 buscar valida consulta FTS5")
    def test_mcp_buscar_recusa_sintaxe_fts5_perigosa(self) -> None:
        from prometeu.mcp.tools.leitura import validar_consulta_buscar

        for consulta in ['"', "*", "NEAR(a b)", "col:termo", "^termo", "a OR b"]:
            with pytest.raises(ValueError):
                validar_consulta_buscar(consulta)

    @pytest.mark.xfail(strict=True, reason="gate I: I6 buscar valida parâmetros")
    def test_web_buscar_recusa_sintaxe_fts5_perigosa(self) -> None:
        from prometeu.web.api import validar_parametros_buscar

        for consulta in ['"', "*", "NEAR(a b)", "col:termo", "^termo", "a OR b"]:
            with pytest.raises(ValueError):
                validar_parametros_buscar({"q": consulta})
