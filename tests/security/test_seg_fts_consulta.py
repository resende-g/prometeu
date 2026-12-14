(
    """Testes de segurança T5: sintaxe FTS5 no MATCH.

A consulta do usuário é **dado**, nunca sintaxe de consulta. O compilador próprio (arquitetura
T5): divide a consulta em termos (separados por espaço em branco), cita **cada** termo entre
aspas duplas dobrando as aspas internas e junta com espaço; não rejeita operadores — ``OR``,
``NOT``, ``NEAR(``, ``*``, ``^``, ``:`` e ``-`` viram texto literal. Só rejeita (``InputError``
com ``QUERY_INVALID``) a consulta vazia, com mais de 16 termos ou com mais de 200 caracteres.

Nomes a confirmar na G12: ``prometeu.graph.consultas._compilar_fts5(consulta) -> str`` (a
string exata do ``MATCH``). Atenção: ``a" OR "b`` vira ``"a"""
    "OR"
    """b"`` (três termos
citados); só uma consulta de **um** termo como ``a"b`` vira ``"a""b"``.
"""
)

from pathlib import Path
from typing import Any

import pytest
from seg_apoio import chamar_ferramenta, requisitar, semear_documentos, servidor_web

from prometeu.document.contracts import InputError

_COMPILACOES = [
    ("termo1 termo2", '"termo1" "termo2"'),
    ('a"b', '"a""b"'),
    ('termo "com aspas"', '"termo" """com" "aspas"""'),
    ('a" OR "b', '"a""" "OR" """b"'),
    ("termo1 OR termo2", '"termo1" "OR" "termo2"'),
    ("termo1 AND termo2", '"termo1" "AND" "termo2"'),
    ("termo1 NOT termo2", '"termo1" "NOT" "termo2"'),
    ("NEAR(termo1 termo2, 5)", '"NEAR(termo1" "termo2," "5)"'),
    ("*", '"*"'),
    ("termo*", '"termo*"'),
    ("^termo", '"^termo"'),
    ("coluna:termo", '"coluna:termo"'),
    ("{titulo texto}:termo", '"{titulo" "texto}:termo"'),
    ("-termo", '"-termo"'),
    ('"', '""""'),
    ("  espaços \t e\nquebras  ", '"espaços" "e" "quebras"'),
    ("ação", '"ação"'),
    ("a" * 200, '"' + "a" * 200 + '"'),  # exatamente no teto de caracteres
    (" ".join(f"t{i}" for i in range(16)), " ".join(f'"t{i}"' for i in range(16))),
    ('"' * 200, '"' + '""' * 200 + '"'),  # 200 aspas: um termo, todas dobradas
]
_IDS_COMPILACOES = [c[0][:20].replace("\n", "\\n").replace("\t", "\\t") for c in _COMPILACOES]


class TestCompiladorFts:
    """Compilador FTS5 (gate G): a string do MATCH é exata e só tem termos citados."""

    @pytest.mark.xfail(strict=True, reason="gate G: G12 compilador FTS5 cita cada termo")
    @pytest.mark.parametrize(("consulta", "esperado"), _COMPILACOES, ids=_IDS_COMPILACOES)
    def test_match_gerado_e_exato(self, consulta: str, esperado: str) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        assert _compilar_fts5(consulta) == esperado

    @pytest.mark.xfail(strict=True, reason="gate G: G12 compilador FTS5 recusa só vazio e teto")
    @pytest.mark.parametrize(
        "consulta",
        ["", "   ", "\t\n", " ".join(f"t{i}" for i in range(17)), "a" * 201, "a " * 101],
        ids=["vazia", "espacos", "tab_e_quebra", "17_termos", "201_caracteres", "202_caracteres"],
    )
    def test_recusa_consulta_vazia_ou_acima_do_teto_com_QUERY_INVALID(self, consulta: str) -> None:
        from prometeu.graph.consultas import _compilar_fts5

        with pytest.raises(InputError) as caught:
            _compilar_fts5(consulta)
        assert caught.value.code == "QUERY_INVALID"
        if consulta.strip():
            assert consulta.strip() not in str(caught.value)  # a mensagem não ecoa a consulta


class TestFtsNoIndice:
    """Contra um índice real: operadores não operam (gate G, G12)."""

    _TITULOS = ["alfa beta", "alfa", "beta", "alfa or beta", "beta alfa", "titulo alfa"]

    def _consultas(self, tmp_path: Path) -> tuple[Any, list[str]]:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        ids = semear_documentos(db, self._TITULOS)
        return ConsultasSQLite(db), ids

    @pytest.mark.xfail(strict=True, reason="gate G: G12 operadores FTS5 são literais no índice")
    def test_or_not_near_e_prefixo_nao_viram_operadores(self, tmp_path: Path) -> None:
        consultas, ids = self._consultas(tmp_path)

        def achados(consulta: str) -> list[str]:
            return sorted(i.id for i in consultas.buscar(consulta, limite=50).itens)

        assert achados("alfa OR beta") == [ids[3]]  # só quem tem o *texto* "or": AND literal
        assert achados("alfa NOT beta") == []  # ninguém tem o texto "not"
        assert achados("NEAR(alfa beta, 5)") == []  # "near" e "5" não existem nos textos
        assert achados("alf*") == []  # "*" não é prefixo: "alf" não é palavra de nenhum texto
        assert achados("titulo:beta") == []  # "titulo:" não filtra coluna
        assert achados("titulo:alfa") == [ids[5]]  # texto literal "titulo alfa"

    @pytest.mark.xfail(strict=True, reason="gate G: G12 circunflexo e aspas são literais")
    def test_circunflexo_nao_ancora_e_aspas_nao_quebram_a_consulta(self, tmp_path: Path) -> None:
        consultas, ids = self._consultas(tmp_path)

        com_circunflexo = sorted(i.id for i in consultas.buscar("^alfa", limite=50).itens)
        sem_circunflexo = sorted(i.id for i in consultas.buscar("alfa", limite=50).itens)

        assert com_circunflexo == sem_circunflexo  # "^" não limita ao início da coluna
        assert ids[4] in com_circunflexo  # "beta alfa" não começa com "alfa" e continua achado
        for sintaxe in ('"', 'alfa"', '"alfa', '""', "*", "-", "(", ")", "alfa)"):
            resultado = consultas.buscar(sintaxe, limite=50)
            assert isinstance(resultado.itens, tuple)  # nenhum erro de sintaxe FTS5 vaza


class TestFtsConsultaMCPWeb:
    """MCP (gate H) e Web (gate I) repassam a consulta como dado e validam só o formato."""

    @pytest.mark.xfail(strict=True, reason="gate H: H3 buscar trata operadores como texto")
    def test_mcp_buscar_aceita_operadores_como_texto_e_recusa_vazio_e_teto(
        self, tmp_path: Path
    ) -> None:
        from prometeu.graph.consultas import ConsultasSQLite

        db = tmp_path / "indice.sqlite"
        ids = semear_documentos(db, ["alfa beta", "alfa or beta"])
        consultas = ConsultasSQLite(db)

        erro, corpo = chamar_ferramenta(consultas, "buscar", {"consulta": "alfa OR beta"})
        assert erro is False
        assert [i["id"] for i in corpo["itens"]] == [ids[1]]
        for invalida in ("", "a" * 201):
            erro, corpo = chamar_ferramenta(consultas, "buscar", {"consulta": invalida})
            assert erro is True
            assert corpo["codigo"] == "QUERY_INVALID"

    @pytest.mark.xfail(strict=True, reason="gate I: I6 /api/buscar trata operadores como texto")
    def test_web_buscar_aceita_operadores_como_texto_e_recusa_vazio_e_teto(
        self, tmp_path: Path
    ) -> None:
        def semear(vault: Path) -> None:
            semear_documentos(vault / ".prometeu" / "indice.sqlite", ["alfa beta", "alfa or beta"])

        with servidor_web(tmp_path, preparar=semear) as servidor:
            literal = requisitar(servidor, "GET", "/api/buscar?q=alfa%20OR%20beta")
            vazia = requisitar(servidor, "GET", "/api/buscar?q=")
            longa = requisitar(servidor, "GET", f"/api/buscar?q={'a' * 201}")

        assert literal.status == 200
        assert [i["id"] for i in literal.json()["itens"]] == ["doc-00000001"]
        for recusada in (vazia, longa):
            assert recusada.status == 400
            assert recusada.json()["codigo"] == "QUERY_INVALID"
