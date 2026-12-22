"""``prometeu/notas/``: criar, salvar e mover sem perder texto nem sair da pasta."""

import shutil
from pathlib import Path

import pytest

from prometeu.document.contracts import InputError, VaultConflictError
from prometeu.vault.escritas import NotasEscritas, nome_da_nota, partes_da_pasta


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    raiz = tmp_path / "vault"
    raiz.mkdir()
    return raiz


@pytest.fixture
def notas(vault: Path) -> NotasEscritas:
    return NotasEscritas(vault, max_bytes=1000)


@pytest.mark.parametrize(
    ("titulo", "nome"),
    [
        ("Ação civil pública", "Ação civil pública"),
        ("  Art. 7º / LGPD: dúvida? ", "Art. 7º LGPD dúvida"),
        ("a|b#c^d[e]", "a b c d e"),
        ("..\\..\\fora", "fora"),
        ("../../etc", "etc"),
        ("", "Sem título"),
        ("...", "Sem título"),
        ("CON", "Nota CON"),
        ("fim.", "fim"),
        ("x" * 400, "x" * 120),
        ("linha\nquebrada\x00", "linha quebrada"),
    ],
)
def test_titulo_vira_nome_seguro(titulo: str, nome: str) -> None:
    assert nome_da_nota(titulo) == nome


@pytest.mark.parametrize(
    "pasta", ["..", "a/..", "/a", "a//b", ".oculta", "a\\b", "C:", "a/b/c/d/e"]
)
def test_pasta_hostil_e_recusada(pasta: str) -> None:
    with pytest.raises(InputError):
        partes_da_pasta(pasta)


def test_criar_nunca_cai_em_cima_de_outra(vault: Path, notas: NotasEscritas) -> None:
    assert notas.criar("", "Ideia", b"um\n").caminho == "prometeu/notas/Ideia.md"
    assert notas.criar("", "Ideia", b"dois\n").caminho == "prometeu/notas/Ideia 2.md"
    assert (vault / "prometeu/notas/Ideia.md").read_bytes() == b"um\n"
    assert notas.criar("Direito/Civil", "Posse", b"x").caminho == (
        "prometeu/notas/Direito/Civil/Posse.md"
    )
    assert notas.pastas() == ["Direito", "Direito/Civil"]
    assert len(notas.caminhos()) == 3
    assert not list((vault / "prometeu").rglob("*.tmp"))


def test_salvar_exige_a_versao_aberta(vault: Path, notas: NotasEscritas) -> None:
    criada = notas.criar("", "A", b"um\n")
    arquivo = vault / criada.caminho
    arquivo.write_bytes(b"de outro programa\n")
    with pytest.raises(VaultConflictError) as erro:
        notas.salvar(criada.caminho, criada.versao, b"meu\n", pasta="", titulo="A")
    assert erro.value.code == "NOTE_CHANGED"
    assert arquivo.read_bytes() == b"de outro programa\n"
    salva = notas.salvar(criada.caminho, criada.versao, b"meu\n", pasta="", titulo="A", forcar=True)
    assert arquivo.read_bytes() == b"meu\n"
    assert salva.copia is not None  # o texto do outro programa foi guardado antes
    assert (vault / salva.copia).read_bytes() == b"de outro programa\n"
    seguinte = notas.salvar(criada.caminho, salva.versao, b"mais\n", pasta="", titulo="A")
    assert seguinte.copia is None  # a versão anterior já era desta sessão


def test_mudar_titulo_e_pasta_move_sem_sobrescrever(vault: Path, notas: NotasEscritas) -> None:
    a, _b = notas.criar("", "A", b"a"), notas.criar("Temas", "B", b"b")
    movida = notas.salvar(a.caminho, a.versao, b"a", pasta="Temas", titulo="B")
    assert movida.caminho == "prometeu/notas/Temas/B 2.md"
    assert (vault / "prometeu/notas/Temas/B.md").read_bytes() == b"b"
    assert not (vault / a.caminho).exists()
    caixa = notas.salvar(movida.caminho, movida.versao, b"a", pasta="Temas", titulo="b 2")
    assert caixa.caminho == "prometeu/notas/Temas/b 2.md"


@pytest.mark.parametrize(
    "caminho",
    [
        "Minha nota.md",
        "prometeu/documentos/x.md",
        "prometeu/notas/../documentos/x.md",
        "prometeu/notas/x.txt",
        "prometeu/notas//x.md",
        "/etc/passwd",
        "",
    ],
)
def test_so_le_dentro_de_prometeu_notas(caminho: str, vault: Path, notas: NotasEscritas) -> None:
    (vault / "Minha nota.md").write_text("x", "utf-8")
    notas.criar("", "x", b"x")  # "notas//x.md" não pode ser outro nome para esta
    with pytest.raises(InputError) as erro:
        notas.ler(caminho)
    assert erro.value.code == "VAULT_PATH_OUTSIDE"


def test_pasta_apagada_vale_como_nota_apagada(vault: Path, notas: NotasEscritas) -> None:
    salva = notas.criar("Temas", "A", b"a")
    shutil.rmtree(vault / "prometeu/notas/Temas")
    with pytest.raises(InputError) as erro:
        notas.ler(salva.caminho)
    assert erro.value.code == "NOTE_UNAVAILABLE"
    with pytest.raises(InputError) as erro:
        notas.salvar(salva.caminho, salva.versao, b"b", pasta="Temas", titulo="A")
    assert erro.value.code == "NOTE_UNAVAILABLE"
    assert not (vault / "prometeu/notas/Temas").exists()


def test_link_simbolico_e_recusado(tmp_path: Path, vault: Path, notas: NotasEscritas) -> None:
    fora = tmp_path / "fora"
    fora.mkdir()
    (fora / "x.md").write_text("segredo", "utf-8")
    notas.criar("", "A", b"a")
    pasta = vault / "prometeu" / "notas"
    try:
        (pasta / "saida").symlink_to(fora, target_is_directory=True)
        (pasta / "x.md").symlink_to(fora / "x.md")
    except OSError:
        pytest.skip("sem permissão para criar link simbólico")
    assert notas.pastas() == []
    for tentar in (
        lambda: notas.ler("prometeu/notas/x.md"),
        lambda: notas.ler("prometeu/notas/saida/x.md"),
        lambda: notas.criar("saida", "novo", b"n"),
    ):
        with pytest.raises(InputError):
            tentar()
    assert [p.name for p in fora.iterdir()] == ["x.md"]


def test_nota_grande_ou_apagada(vault: Path, notas: NotasEscritas) -> None:
    a = notas.criar("", "A", b"a")
    (vault / a.caminho).write_bytes(b"x" * 1001)
    with pytest.raises(InputError) as grande:
        notas.ler(a.caminho)
    assert grande.value.code == "INPUT_TOO_LARGE"
    (vault / a.caminho).unlink()
    with pytest.raises(InputError) as sumiu:
        notas.salvar(a.caminho, a.versao, b"b", pasta="", titulo="A")
    assert sumiu.value.code == "NOTE_UNAVAILABLE"
