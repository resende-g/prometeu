"""Assuntos (gate J, J6): classificação determinística, regras do usuário, publicação na
subpasta do assunto e ``prometeu organizar``."""

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.support.semantic import rich_document

from prometeu.application.assuntos import (
    ASSUNTOS_EMBUTIDOS,
    LIMIAR,
    Area,
    RegrasInvalidas,
    carregar_areas,
    classificar,
    ler_regras,
)
from prometeu.application.organizar import EstadoMovimento, organizar
from prometeu.cli import main
from prometeu.document.codes import NEW_WARNING_CODES
from prometeu.document.ingest import DocumentFormat, MarkdownOptions, SourceFile
from prometeu.graph.regras.normas import normas_citadas
from prometeu.markdown.exporter import MarkdownNoteExporter
from prometeu.vault.layout import VaultLayout
from prometeu.vault.publish import PublishStatus, publish_document

T0 = datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC)

CONSUMIDOR = (
    "O fornecedor responde pelo vício do produto, nos termos do art. 18 do CDC. "
    "A relação de consumo está provada; o consumidor tem direito, conforme a Lei 8.078/1990."
)
LOCACAO = "Ação de despejo por falta de pagamento do aluguel, art. 9º da Lei 8.245/1991."
NEUTRO = "Ata da reunião de condomínio sobre a pintura da fachada e o horário da piscina."


# --- classificação -----------------------------------------------------------------------------


def test_normas_citadas_usa_o_mesmo_id_para_sigla_e_lei() -> None:
    assert normas_citadas(CONSUMIDOR)["lei-8078-1990"] == 2
    assert normas_citadas("O CC define a posse.") == {}  # sigla sozinha não cita


def test_classifica_pelas_normas_e_pelas_palavras() -> None:
    assert classificar(CONSUMIDOR).assunto == "Direito do consumidor"
    assert classificar(LOCACAO).assunto == "Locação"
    neutro = classificar(NEUTRO)
    assert neutro.assunto is None
    assert neutro.pontos < LIMIAR


def test_ignora_acento_e_caixa_e_exige_palavra_inteira() -> None:
    assert classificar("LOCACAO, LOCADOR, LOCATARIO e o ALUGUEL").assunto == "Locação"
    assert classificar("alugueleiro alugueleiro alugueleiro alugueleiro").assunto is None


def test_empate_fica_com_a_area_que_vem_antes() -> None:
    areas = (Area("B", ("gato",)), Area("A", ("cachorro",)))
    texto = "gato gato cachorro cachorro gato cachorro gato cachorro"
    assert classificar(texto, areas).assunto == "B"


def test_cada_palavra_conta_no_maximo_cinco_vezes() -> None:
    resultado = classificar("aluguel " * 50, ASSUNTOS_EMBUTIDOS)
    assert resultado.pontuacao["Locação"] == 5


# --- regras do usuário -------------------------------------------------------------------------


def test_regras_do_usuario_estendem_e_criam_areas(tmp_path: Path) -> None:
    (tmp_path / "assuntos.toml").write_text(
        """
[[assunto]]
nome = "Condomínio"
palavras = ["condomínio", "síndico", "fachada", "piscina"]

[[assunto]]
nome = "Locação"
normas = ["CDC"]
""",
        "utf-8",
    )
    areas, aviso = carregar_areas(tmp_path)
    assert aviso is None
    assert areas[0].nome == "Condomínio"
    locacao = next(a for a in areas if a.nome == "Locação")
    assert "lei-8078-1990" in locacao.normas and "lei-8245-1991" in locacao.normas
    assert classificar(NEUTRO + " O síndico convocou.", areas).assunto == "Condomínio"


def test_substituir_usa_so_as_areas_do_usuario() -> None:
    substituir, areas = ler_regras(
        b'substituir = true\n[[assunto]]\nnome = "Pesquisa"\npalavras = ["tese"]\n'
    )
    assert substituir is True
    assert [a.nome for a in areas] == ["Pesquisa"]


@pytest.mark.parametrize(
    "conteudo",
    [
        b"isto nao e toml = =",
        b"outra = 1\n",
        b'[[assunto]]\npalavras = ["x"]\n',
        b'[[assunto]]\nnome = "../fora"\n',
        b'[[assunto]]\nnome = "X"\nnormas = ["Lei qualquer"]\n',
        b'[[assunto]]\nnome = "X"\nextra = 1\n',
        b"\xff\xfe",
    ],
)
def test_regras_invalidas_sao_recusadas(conteudo: bytes) -> None:
    with pytest.raises(RegrasInvalidas):
        ler_regras(conteudo)


def test_arquivo_invalido_vira_aviso_e_valem_as_embutidas(tmp_path: Path) -> None:
    (tmp_path / "assuntos.toml").write_bytes(b"[[assunto]\n")
    areas, aviso = carregar_areas(tmp_path)
    assert areas == ASSUNTOS_EMBUTIDOS
    assert aviso is not None and aviso.code == "SUBJECT_RULES_INVALID"
    assert "SUBJECT_RULES_INVALID" in NEW_WARNING_CODES


def test_arquivo_grande_demais_e_recusado(tmp_path: Path) -> None:
    (tmp_path / "assuntos.toml").write_bytes(b"#" * (64 * 1024 + 1))
    assert carregar_areas(tmp_path)[1] is not None


@pytest.mark.skipif(sys.platform == "win32", reason="link simbólico exige privilégio no Windows")
def test_link_simbolico_nao_e_seguido(tmp_path: Path) -> None:
    alvo = tmp_path / "fora.toml"
    alvo.write_text('[[assunto]]\nnome = "Fora"\npalavras = ["x"]\n', "utf-8")
    pasta = tmp_path / "indice"
    pasta.mkdir()
    os.symlink(alvo, pasta / "assuntos.toml")
    areas, aviso = carregar_areas(pasta)
    assert areas == ASSUNTOS_EMBUTIDOS
    assert aviso is not None


# --- publicação --------------------------------------------------------------------------------


def _nota(nome: str = "livro.pdf", sha: str = "a"):  # type: ignore[no-untyped-def]
    source = SourceFile(nome, DocumentFormat.PDF, sha * 64, 10)
    return MarkdownNoteExporter().export(rich_document(), source, MarkdownOptions(T0, "0.3.0"))


@pytest.fixture
def layout(tmp_path: Path) -> VaultLayout:
    valor = VaultLayout(tmp_path)
    valor.ensure()
    return valor


def test_nota_nova_vai_para_a_subpasta_do_assunto(layout: VaultLayout) -> None:
    nota = _nota()
    saida = publish_document(layout, nota, None, subject="Locação")
    assert saida.status is PublishStatus.CREATED
    assert saida.relative_path.as_posix() == f"prometeu/documentos/Locação/{nota.filename}"
    assert layout.find_document(nota.filename) == "Locação"
    again = publish_document(layout, nota, None, subject="Locação")
    assert again.status is PublishStatus.UNCHANGED


def test_nota_existente_fica_onde_esta(layout: VaultLayout) -> None:
    nota = _nota()
    publish_document(layout, nota, None)  # solta em documentos/
    saida = publish_document(layout, nota, None, subject="Locação")
    assert saida.status is PublishStatus.UNCHANGED
    assert saida.relative_path.as_posix() == f"prometeu/documentos/{nota.filename}"
    assert not (layout.root / "prometeu" / "documentos" / "Locação").exists()


def test_nota_que_o_usuario_moveu_de_assunto_nao_volta(layout: VaultLayout) -> None:
    nota = _nota()
    publish_document(layout, nota, None, subject="Locação")
    base = layout.root / "prometeu" / "documentos"
    (base / "Outro").mkdir()
    os.replace(base / "Locação" / nota.filename, base / "Outro" / nota.filename)
    saida = publish_document(layout, nota, None, subject="Locação")
    assert saida.relative_path.as_posix() == f"prometeu/documentos/Outro/{nota.filename}"
    assert not (base / "Locação" / nota.filename).exists()


def test_assunto_que_nao_serve_de_pasta_e_recusado(layout: VaultLayout) -> None:
    from prometeu.document.contracts import InputError

    with pytest.raises(InputError):
        publish_document(layout, _nota(), None, subject="..")


@pytest.mark.skipif(sys.platform == "win32", reason="link simbólico exige privilégio no Windows")
def test_subpasta_link_e_ignorada_e_recusada(layout: VaultLayout, tmp_path: Path) -> None:
    fora = tmp_path.parent / f"{tmp_path.name}-fora"
    fora.mkdir()
    nota = _nota()
    (fora / nota.filename).write_text("x", "utf-8")
    os.symlink(fora, layout.root / "prometeu" / "documentos" / "Locação")
    assert layout.find_document(nota.filename) is None
    from prometeu.document.contracts import InputError

    with pytest.raises(InputError):
        publish_document(layout, nota, None, subject="Locação")
    assert (fora / nota.filename).read_text("utf-8") == "x"


# --- organizar ---------------------------------------------------------------------------------


def _solta(layout: VaultLayout, nome: str, corpo: str) -> Path:
    nota = _nota(nome, sha=format(sum(map(ord, nome)) % 16, "x"))
    publish_document(layout, nota, None)
    caminho = layout.root / "prometeu" / "documentos" / nota.filename
    caminho.write_text(caminho.read_text("utf-8") + "\n" + corpo + "\n", "utf-8")
    return caminho


def test_organizar_planeja_e_so_move_com_aplicar(layout: VaultLayout) -> None:
    consumidor = _solta(layout, "consumo.pdf", CONSUMIDOR)
    neutra = _solta(layout, "ata.pdf", NEUTRO)
    usuario = layout.root / "prometeu" / "documentos" / "minha.md"
    usuario.write_text(CONSUMIDOR, "utf-8")  # sem frontmatter do Prometeu: não é tocada

    plano, aviso = organizar(layout.root)
    assert aviso is None
    assert [(m.nota, m.assunto, m.estado) for m in plano] == [
        (consumidor.name, "Direito do consumidor", EstadoMovimento.PLANEJADO)
    ]
    assert consumidor.exists()

    feito, _ = organizar(layout.root, aplicar=True)
    assert [m.estado for m in feito] == [EstadoMovimento.MOVIDO]
    destino = layout.root / "prometeu" / "documentos" / "Direito do consumidor" / consumidor.name
    assert destino.is_file() and not consumidor.exists()
    assert neutra.exists() and usuario.exists()
    assert organizar(layout.root, aplicar=True)[0] == ()


def test_organizar_nunca_sobrescreve(layout: VaultLayout) -> None:
    solta = _solta(layout, "consumo.pdf", CONSUMIDOR)
    pasta = layout.root / "prometeu" / "documentos" / "Direito do consumidor"
    pasta.mkdir()
    (pasta / solta.name).write_text("já existe", "utf-8")
    feito, _ = organizar(layout.root, aplicar=True)
    assert [m.estado for m in feito] == [EstadoMovimento.MANTIDO]
    assert (pasta / solta.name).read_text("utf-8") == "já existe"
    assert solta.exists()


def test_cli_organizar(layout: VaultLayout, capsys: pytest.CaptureFixture[str]) -> None:
    _solta(layout, "aluguel.pdf", LOCACAO + " O locatário e o locador.")
    assert main(["organizar", "--vault", str(layout.root)]) == 0
    assert "PLANEJADO" in capsys.readouterr().out
    assert main(["organizar", "--vault", str(layout.root), "--aplicar"]) == 0
    saida = capsys.readouterr().out
    assert "MOVIDO" in saida and "1 movida(s)" in saida
    assert main(["organizar", "--vault", str(layout.root / "nao-existe")]) == 2


def test_organizar_aceita_nota_em_crlf_e_com_bom(layout: VaultLayout) -> None:
    # Nota salva no Windows (CRLF) ou com BOM continua sendo do Prometeu.
    solta = _solta(layout, "consumo.pdf", CONSUMIDOR)
    lf = solta.read_bytes().replace(b"\r\n", b"\n")  # no Windows ``_solta`` já grava CRLF
    solta.write_bytes(b"\xef\xbb\xbf" + lf.replace(b"\n", b"\r\n"))
    feito, _ = organizar(layout.root, aplicar=True)
    assert [(m.assunto, m.estado) for m in feito] == [
        ("Direito do consumidor", EstadoMovimento.MOVIDO)
    ]
