"""CLI ``prometeu index`` (G13): ``--vault``, ``--watch``, ``--intervalo`` e ``--rebuild``.

Vaults sintéticos em ``tmp_path``; nada de texto real. O ``--watch`` nunca dorme de verdade:
os testes trocam ``prometeu.cli.index.observar`` por um invólucro que injeta ``dormir`` falso e
``max_passadas`` no laço real da G10 (``graph.watch.observar``). Todo subprocesso tem prazo.
"""

import os
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from prometeu.cli import main
from prometeu.document.contracts import Diagnostic, GraphIndexError
from prometeu.graph.indexer import ResultadoIndexacao, TravaIndice, indexar_vault
from prometeu.graph.watch import observar as observar_real
from prometeu.vault.layout import VaultLayout

DB = Path(".prometeu") / "indice.sqlite"
RAIZ = Path(__file__).resolve().parents[2]
SEGREDO = "SEGREDO-do-documento"


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    VaultLayout(vault).ensure()
    return vault


def _nota(vault: Path, nome: str, texto: str) -> Path:
    destino = vault / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8", newline="\n")
    return destino


def _vault_com_notas(tmp_path: Path) -> Path:
    vault = _vault(tmp_path)
    _nota(vault, "Primeira.md", "# Primeira\n\nTexto sintético.\n")
    _nota(vault, "Segunda.md", "# Segunda\n\nOutro texto sintético.\n")
    return vault


def _observar_limitado(
    monkeypatch: pytest.MonkeyPatch,
    *,
    max_passadas: int,
    entre_passadas: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Troca ``observar`` da CLI pelo laço real, com relógio falso e número fixo de passadas."""
    visto: dict[str, Any] = {"pausas": [], "chamadas": 0}

    def dormir(segundos: float) -> None:
        visto["pausas"].append(segundos)
        if entre_passadas is not None:
            entre_passadas(segundos)

    def invólucro(vault: Path, **opcoes: Any) -> int:
        visto["chamadas"] += 1
        visto["opcoes"] = dict(opcoes)
        return observar_real(vault, **{**opcoes, "dormir": dormir, "max_passadas": max_passadas})

    monkeypatch.setattr("prometeu.cli.index.observar", invólucro)
    return visto


# --- os dois testes que falham primeiro (tdd.md, G13) -------------------------------------------


@pytest.mark.parametrize(
    ("argumentos", "esperado"),
    [
        ([], 2.0),  # padrão: varredura de 2 s
        (["--intervalo", "5"], 5.0),
        (["--intervalo", "1"], 1.0),
        (["--intervalo=60"], 60.0),
        (["--intervalo", "1.5"], 1.5),
    ],
)
def test_index_watch_varredura_2s(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argumentos: list[str],
    esperado: float,
) -> None:
    vault = _vault_com_notas(tmp_path)
    visto = _observar_limitado(monkeypatch, max_passadas=3)

    codigo = main(["index", "--vault", str(vault), "--watch", *argumentos])

    assert codigo == 0
    assert visto["pausas"] == [esperado, esperado]  # 3 passadas, 2 pausas
    assert visto["opcoes"]["intervalo_s"] == esperado
    assert (vault / DB).is_file()
    saida = capsys.readouterr().out
    assert "2 novo(s)" in saida  # a primeira passada é uma indexação completa


def test_index_rebuild_forca(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    assert main(["index", "--vault", str(vault)]) == 0
    capsys.readouterr()
    assert main(["index", "--vault", str(vault)]) == 0  # sem --rebuild: nada é refeito
    sem_rebuild = capsys.readouterr().out
    assert "INDEX_SCHEMA_REBUILT" not in sem_rebuild
    assert "2 inalterado(s)" in sem_rebuild

    chamadas: list[bool] = []

    def espiao(vault_: Path, **opcoes: Any) -> ResultadoIndexacao:
        chamadas.append(bool(opcoes.get("reconstruir")))
        return indexar_vault(vault_, **opcoes)

    monkeypatch.setattr("prometeu.cli.index.indexar_vault", espiao)
    assert main(["index", "--vault", str(vault), "--rebuild"]) == 0

    assert chamadas == [True]
    saida = capsys.readouterr().out
    assert "aviso: INDEX_SCHEMA_REBUILT: Índice reconstruído do zero: reconstrução pedida." in saida
    assert "2 novo(s)" in saida  # refeito do zero: tudo é novo outra vez


def test_rebuild_repara_indice_adulterado(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    assert main(["index", "--vault", str(vault)]) == 0
    conexao = sqlite3.connect(vault / DB)
    conexao.execute("CREATE TRIGGER t AFTER INSERT ON meta BEGIN SELECT 1; END")
    conexao.commit()
    conexao.close()
    capsys.readouterr()

    assert main(["index", "--vault", str(vault), "--rebuild"]) == 0
    assert main(["index", "--vault", str(vault)]) == 0  # o índice novo está são


# --- saídas: 0 com avisos, 8 em falha do índice, 2 em vault inexistente -----------------------


def test_exit_0_com_avisos(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    vault = _vault_com_notas(tmp_path)
    (vault / "Ruim.md").write_bytes(b"\xff\xfe\x00 nao e UTF-8")

    codigo = main(["index", "--vault", str(vault)])

    saida = capsys.readouterr()
    assert codigo == 0
    linhas = [linha for linha in saida.out.splitlines() if linha.startswith("aviso: ")]
    assert len(linhas) == 1 and linhas[0].startswith("aviso: INDEX_NOTE_SKIPPED: ")
    assert "Ruim.md" in linhas[0]  # caminho relativo, não o absoluto
    assert str(tmp_path) not in saida.out + saida.err
    assert "3 novo(s)" in saida.out and "1 aviso(s)" in saida.out
    assert saida.err == ""


def test_exit_8_com_indice_corrompido_sem_rebuild(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    assert main(["index", "--vault", str(vault)]) == 0
    conexao = sqlite3.connect(vault / DB)
    conexao.execute("CREATE TRIGGER t AFTER INSERT ON meta BEGIN SELECT 1; END")
    conexao.commit()
    conexao.close()
    antes = (vault / DB).read_bytes()
    capsys.readouterr()

    codigo = main(["index", "--vault", str(vault)])

    saida = capsys.readouterr()
    assert codigo == 8
    assert saida.err.startswith("erro: INDEX_CORRUPT: ")
    assert saida.out == ""
    assert (vault / DB).read_bytes() == antes  # só o --rebuild mexe num índice ilegível


def test_exit_8_com_trava_ocupada(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    vault = _vault_com_notas(tmp_path)

    with TravaIndice(vault):
        codigo = main(["index", "--vault", str(vault)])

    assert codigo == 8
    assert capsys.readouterr().err.startswith("erro: INDEX_LOCKED: ")


def test_vault_inexistente_usa_o_mesmo_codigo_do_ingest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ausente = tmp_path / "nao-existe"

    codigo = main(["index", "--vault", str(ausente)])

    saida = capsys.readouterr()
    assert codigo == 2  # InputError, como o `ingest` com VAULT_NOT_FOUND
    assert saida.err.startswith("erro: VAULT_NOT_FOUND: A pasta do vault não existe.")
    assert not ausente.exists()  # o Prometeu nunca cria a raiz do vault
    assert str(tmp_path) not in saida.out + saida.err


def test_vault_e_obrigatorio(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as saida:
        main(["index"])
    assert saida.value.code == 2
    assert "--vault" in capsys.readouterr().err


# --- --intervalo: só 1 a 60 s, erro de argumento em português ---------------------------------


@pytest.mark.parametrize(
    "valor", ["0", "0.99", "61", "60.5", "-1", "abc", "", "nan", "inf", "-inf", "1e9"]
)
def test_intervalo_fora_de_1_a_60_e_recusado(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    valor: str,
) -> None:
    vault = _vault_com_notas(tmp_path)
    visto = _observar_limitado(monkeypatch, max_passadas=1)

    with pytest.raises(SystemExit) as saida:
        main(["index", "--vault", str(vault), "--watch", f"--intervalo={valor}"])

    assert saida.value.code == 2
    erro = capsys.readouterr().err
    assert "--intervalo" in erro and "entre 1 e 60 segundos" in erro
    assert visto["chamadas"] == 0
    assert not (vault / DB).exists()  # recusado antes de qualquer passada


def test_intervalo_sem_watch_e_recusado(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    vault = _vault_com_notas(tmp_path)

    with pytest.raises(SystemExit) as saida:
        main(["index", "--vault", str(vault), "--intervalo", "5"])

    assert saida.value.code == 2
    assert "--intervalo só vale com --watch" in capsys.readouterr().err
    assert not (vault / DB).exists()


# --- --watch: parada, trava por passada, Ctrl+C, INDEX_LOCKED ----------------------------------


def test_watch_para_por_max_passadas_e_solta_a_trava_entre_passadas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    livres: list[bool] = []

    def trava_livre_na_pausa(_segundos: float) -> None:
        try:
            with TravaIndice(vault):
                livres.append(True)
        except GraphIndexError:
            livres.append(False)

    visto = _observar_limitado(monkeypatch, max_passadas=3, entre_passadas=trava_livre_na_pausa)

    assert main(["index", "--vault", str(vault), "--watch"]) == 0

    assert visto["pausas"] == [2.0, 2.0]
    assert livres == [True, True]  # entre as passadas a trava está livre para outro processo
    saida = capsys.readouterr().out
    assert "Observando" in saida and "Ctrl+C" in saida
    assert "Passada 1" in saida


def test_watch_mostra_so_as_passadas_que_fizeram_algo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    _observar_limitado(monkeypatch, max_passadas=4)

    assert main(["index", "--vault", str(vault), "--watch"]) == 0

    saida = capsys.readouterr().out
    assert "Passada 1" in saida
    assert "Passada 2" not in saida and "Passada 4" not in saida  # vault parado: sem ruído


def test_watch_com_rebuild_reconstrui_so_na_primeira_passada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = _vault_com_notas(tmp_path)
    chamadas: list[bool] = []

    def espiao(vault_: Path, **opcoes: Any) -> ResultadoIndexacao:
        chamadas.append(bool(opcoes.get("reconstruir")))
        return indexar_vault(vault_, **opcoes)

    monkeypatch.setattr("prometeu.cli.index.indexar_vault", espiao)
    escritas: list[int] = []

    def mexe_no_vault(_segundos: float) -> None:
        if not escritas:
            escritas.append(1)
            _nota(vault, "Nova.md", "# Nova\n\nTexto.\n")

    _observar_limitado(monkeypatch, max_passadas=4, entre_passadas=mexe_no_vault)

    assert main(["index", "--vault", str(vault), "--watch", "--rebuild"]) == 0

    assert len(chamadas) >= 2 and chamadas[0] is True and not any(chamadas[1:])


def test_watch_ctrl_c_termina_limpo_com_exit_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)

    def interrompe(_vault: Path, **_opcoes: Any) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr("prometeu.cli.index.observar", interrompe)

    codigo = main(["index", "--vault", str(vault), "--watch"])

    saida = capsys.readouterr()
    assert codigo == 0
    assert "Interrompido" in saida.out
    assert "Traceback" not in saida.out + saida.err


def test_watch_ctrl_c_no_meio_da_passada_deixa_o_indice_utilizavel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = _vault_com_notas(tmp_path)
    assert main(["index", "--vault", str(vault)]) == 0
    _nota(vault, "Terceira.md", "# Terceira\n\nTexto.\n")

    def interrompe(_vault: Path, **_opcoes: Any) -> ResultadoIndexacao:
        raise KeyboardInterrupt

    monkeypatch.setattr("prometeu.cli.index.indexar_vault", interrompe)
    assert main(["index", "--vault", str(vault), "--watch"]) == 0
    monkeypatch.undo()

    assert main(["index", "--vault", str(vault)]) == 0  # a trava foi solta: o índice abre


def test_watch_index_locked_numa_passada_e_aviso_e_o_laco_segue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    tentativas: list[int] = []

    def ocupado_na_primeira(vault_: Path, **opcoes: Any) -> ResultadoIndexacao:
        tentativas.append(1)
        if len(tentativas) == 1:
            raise GraphIndexError("INDEX_LOCKED", "Outro processo está indexando este vault.")
        return indexar_vault(vault_, **opcoes)

    monkeypatch.setattr("prometeu.cli.index.indexar_vault", ocupado_na_primeira)
    _observar_limitado(monkeypatch, max_passadas=3)

    codigo = main(["index", "--vault", str(vault), "--watch"])

    saida = capsys.readouterr()
    assert codigo == 0
    assert "aviso: INDEX_LOCKED: " in saida.out
    assert len(tentativas) >= 2 and (vault / DB).is_file()  # a passada seguinte indexou
    assert "2 novo(s)" in saida.out


def test_watch_outro_erro_do_indice_para_com_exit_8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    assert main(["index", "--vault", str(vault)]) == 0
    conexao = sqlite3.connect(vault / DB)
    conexao.execute("CREATE TRIGGER t AFTER INSERT ON meta BEGIN SELECT 1; END")
    conexao.commit()
    conexao.close()
    capsys.readouterr()
    visto = _observar_limitado(monkeypatch, max_passadas=5)

    codigo = main(["index", "--vault", str(vault), "--watch"])

    saida = capsys.readouterr()
    assert codigo == 8
    assert saida.err.startswith("erro: INDEX_CORRUPT: ")
    assert visto["pausas"] == []  # parou na primeira passada, sem insistir


# --- saída: sem texto de documento, caracteres de controle escapados ---------------------------


def test_saida_nunca_traz_texto_de_documento(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    vault = _vault(tmp_path)
    _nota(vault, "Com segredo.md", f"# Título\n\n{SEGREDO} aparece no corpo.\n")
    (vault / "Ruim.md").write_bytes(f"{SEGREDO}".encode() + b"\xff\xfe\x00")
    _observar_limitado(monkeypatch, max_passadas=2)

    with caplog.at_level("DEBUG"):
        assert main(["index", "--vault", str(vault)]) == 0
        assert main(["index", "--vault", str(vault), "--rebuild"]) == 0
        assert main(["index", "--vault", str(vault), "--watch"]) == 0

    mostrado = capsys.readouterr()
    assert "aviso: INDEX_NOTE_SKIPPED" in mostrado.out  # havia o que vazar
    assert SEGREDO not in mostrado.out + mostrado.err
    assert SEGREDO not in caplog.text
    assert str(tmp_path) not in mostrado.out + mostrado.err


def test_caracteres_de_controle_no_nome_do_arquivo_sao_escapados(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)
    nome = "a\x1b[2Jb\u202ec\x07.md"  # ESC (limpa a tela), RLO (inverte o texto), BEL

    def com_aviso_hostil(_vault: Path, **_opcoes: Any) -> ResultadoIndexacao:
        return ResultadoIndexacao(
            novos=1,
            avisos=(Diagnostic("INDEX_NOTE_SKIPPED", f"Nota ignorada ({nome}): ilegível."),),
        )

    monkeypatch.setattr("prometeu.cli.index.indexar_vault", com_aviso_hostil)

    assert main(["index", "--vault", str(vault)]) == 0

    saida = capsys.readouterr().out
    assert "\x1b" not in saida and "\u202e" not in saida and "\x07" not in saida
    assert "a\\u001b[2Jb\\u202ec\\u0007.md" in saida


def test_erro_tambem_passa_pelo_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _vault_com_notas(tmp_path)

    def falha(_vault: Path, **_opcoes: Any) -> ResultadoIndexacao:
        raise GraphIndexError("INDEX_CORRUPT", "Índice ilegível: \x1b[31mx\u202e.")

    monkeypatch.setattr("prometeu.cli.index.indexar_vault", falha)

    assert main(["index", "--vault", str(vault)]) == 8

    erro = capsys.readouterr().err
    assert "\x1b" not in erro and "\u202e" not in erro
    assert "\\u001b[31mx\\u202e." in erro


# --- índice fora do vault visível, ajuda em português, importações ----------------------------


def test_indice_fica_em_prometeu_e_nada_mais_e_escrito_fora_do_layout(tmp_path: Path) -> None:
    vault = _vault_com_notas(tmp_path)
    antes = {p.name for p in vault.iterdir()}

    assert main(["index", "--vault", str(vault)]) == 0

    assert (vault / ".prometeu" / "indice.sqlite").is_file()
    assert {p.name for p in vault.iterdir()} == antes  # só dentro de .prometeu/ e prometeu/
    assert not any(p.suffix == ".sqlite" for p in vault.iterdir())


def test_ajuda_em_portugues(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as saida:
        main(["index", "--help"])

    assert saida.value.code == 0
    ajuda = capsys.readouterr().out
    for opcao in ("--vault", "--watch", "--intervalo", "--rebuild"):
        assert opcao in ajuda
    assert "show this help" not in ajuda and "options:" not in ajuda and "usage:" not in ajuda
    assert "uso: " in ajuda and "opções:" in ajuda
    assert "segundos" in ajuda and "Ctrl+C" in ajuda
    assert "mostra esta ajuda" in ajuda


def _subprocesso(codigo: str) -> subprocess.CompletedProcess[str]:
    ambiente = {**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": str(RAIZ / "src")}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", codigo],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        env=ambiente,
        cwd=RAIZ,
        check=False,
    )


def test_ajuda_pelo_modulo_em_subprocesso() -> None:
    resultado = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "prometeu", "index", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": str(RAIZ / "src")},
        cwd=RAIZ,
        check=False,
    )
    assert resultado.returncode == 0
    assert "--rebuild" in resultado.stdout and "segundos" in resultado.stdout


def test_importar_a_cli_nao_carrega_mcp_nem_web() -> None:
    resultado = _subprocesso(
        "import sys, prometeu.cli, prometeu.cli.index\n"
        "ruins = sorted(m for m in sys.modules if m == 'mcp' or m.startswith(('mcp.',"
        " 'prometeu.mcp', 'prometeu.web')))\n"
        "print(ruins)\n"
        "raise SystemExit(1 if ruins else 0)\n"
    )
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
