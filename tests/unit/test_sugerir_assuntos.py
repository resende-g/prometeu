"""Sugestão de assuntos a partir do vault (gate J, J7)."""

from pathlib import Path

import pytest
from tests.support.grafo_semente import Semente

from prometeu.application.assuntos import ler_regras
from prometeu.application.sugerir_assuntos import renderizar, sugerir
from prometeu.cli import main
from prometeu.graph.consultas import ConsultasSQLite, PerfilVault


def _perfil(**campos: object) -> PerfilVault:
    base: dict[str, object] = {
        "caminhos": {},
        "citacoes": {},
        "tags": {},
        "normas": {},
        "truncado": False,
    }
    base.update(campos)
    return PerfilVault(**base)  # type: ignore[arg-type]


def _vault_exemplo() -> PerfilVault:
    return _perfil(
        caminhos={
            "d1": "Condominio/assembleia.md",
            "d2": "Condominio/sindico.md",
            "d3": "Condominio/multa.md",
            "d4": "solta.md",
            "d5": "prometeu/documentos/Locação/x.md",
            "d6": ".oculta/y.md",
            "d7": ".oculta/z.md",
        },
        citacoes={
            "d1": frozenset({"norma-lei-4591-1964", "norma-lei-8078-1990"}),
            "d2": frozenset({"norma-lei-4591-1964"}),
            "d3": frozenset({"norma-lei-4591-1964"}),
            "d4": frozenset({"norma-lei-4591-1964"}),
        },
        tags={
            "d1": frozenset({"direito/imobiliario"}),
            "d4": frozenset({"direito/imobiliario"}),
            "d2": frozenset({"rascunho"}),  # só uma nota: não vira área
        },
        normas={"norma-lei-4591-1964": "Lei 4.591/1964", "norma-lei-8078-1990": "Lei 8.078/1990"},
    )


def test_tags_e_pastas_do_usuario_viram_areas_com_as_normas_em_comum() -> None:
    r = sugerir(_vault_exemplo())
    por_nome = {a.nome: a for a in r.areas}
    assert list(por_nome) == ["Condominio", "Direito imobiliario"]
    assert por_nome["Condominio"].palavras == ["Condominio"]
    assert por_nome["Condominio"].normas == ["lei-4591-1964"]  # a do CDC só aparece em uma
    assert por_nome["Direito imobiliario"].origem == "tag"
    assert por_nome["Direito imobiliario"].palavras == ["direito imobiliario"]


def test_aponta_embutidas_presentes_e_normas_sem_area() -> None:
    r = sugerir(_vault_exemplo())
    assert ("Direito do consumidor", 1) in r.embutidas_presentes
    assert "Direito penal" in r.embutidas_ausentes
    # a Lei 4.591/1964 já entrou numa área sugerida: não sobra como "sem área"
    assert r.normas_sem_area == ()
    sem_pastas = sugerir(
        _perfil(citacoes=_vault_exemplo().citacoes, normas=_vault_exemplo().normas)
    )
    assert sem_pastas.normas_sem_area == (("lei-4591-1964", "Lei 4.591/1964", 4),)


def test_rascunho_e_aceito_pelo_leitor_de_regras_e_e_deterministico() -> None:
    texto = renderizar(sugerir(_vault_exemplo()))
    assert texto == renderizar(sugerir(_vault_exemplo()))
    substituir, areas = ler_regras(texto.encode("utf-8"))
    assert substituir is False
    assert [a.nome for a in areas] == ["Condominio", "Direito imobiliario"]
    assert "Lei 4.591/1964" in texto


def test_nome_que_nao_serve_de_pasta_fica_de_fora() -> None:
    r = sugerir(
        _perfil(
            caminhos={"a": "x.md", "b": "y.md"},
            tags={"a": frozenset({"CON"}), "b": frozenset({"CON"})},  # nome reservado do Windows
        )
    )
    assert r.areas == ()
    assert "não há área para sugerir" in renderizar(r)


def test_perfil_le_o_indice(tmp_path: Path) -> None:
    s = Semente(tmp_path / "indice.sqlite")
    s.no("doc-00000001", "documento", "A", arquivo="Condominio/a.md")
    s.no("norma-lei-4591-1964", "norma", "Lei 4.591/1964")
    s.no("norma-lei-4591-1964-art-12", "norma", "art. 12 da Lei 4.591/1964")
    s.no("tag-condominio", "tag", "condominio")
    s.ligar("doc-00000001#^p-0001", "norma-lei-4591-1964-art-12", "cita")
    s.ligar("doc-00000001", "tag-condominio", "marcado_com")
    s.fechar()
    with ConsultasSQLite(s.db) as c:
        p = c.perfil()
    assert p.caminhos == {"doc-00000001": "Condominio/a.md"}
    assert p.citacoes == {"doc-00000001": frozenset({"norma-lei-4591-1964"})}
    assert p.tags == {"doc-00000001": frozenset({"condominio"})}
    assert p.normas == {"norma-lei-4591-1964": "Lei 4.591/1964"}


def test_cli_sugerir_le_o_vault_e_so_grava_o_rascunho(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = tmp_path / "vault"
    pasta = vault / "Condominio"
    pasta.mkdir(parents=True)
    for i in range(3):
        (pasta / f"nota{i}.md").write_text(
            f"# Nota {i}\n\nA assembleia seguiu o art. 12 da Lei 4.591/1964.\n", "utf-8"
        )
    assert main(["index", "--vault", str(vault)]) == 0
    capsys.readouterr()

    assert main(["assuntos", "sugerir", "--vault", str(vault)]) == 0
    saida = capsys.readouterr().out
    assert 'nome = "Condominio"' in saida and '"lei-4591-1964"' in saida
    assert not (vault / ".prometeu" / "assuntos.sugeridos.toml").exists()

    assert main(["assuntos", "sugerir", "--vault", str(vault), "--escrever"]) == 0
    gravado = (vault / ".prometeu" / "assuntos.sugeridos.toml").read_text("utf-8")
    assert gravado.splitlines() == capsys.readouterr().out.splitlines()
    assert not (vault / ".prometeu" / "assuntos.toml").exists()


def test_cli_sem_indice_explica_o_que_fazer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".prometeu").mkdir()
    assert main(["assuntos", "sugerir", "--vault", str(tmp_path)]) == 8
    assert "prometeu index" in capsys.readouterr().err
