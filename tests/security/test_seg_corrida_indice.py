"""Testes de segurança T15: corrida indexador × ingestão ou dois indexadores.

Trava do SO; leitura com fstat antes/depois; transação por arquivo.

Nomes a confirmar na G10: ``prometeu.graph.indexer.indexar_vault(vault)`` (devolve os avisos,
``Diagnostic`` com ``.code``) e ``prometeu.graph.indexer.TravaIndice(vault)`` com ``adquirir()``
e ``liberar()``. A modificação "durante a leitura" é simulada no ``os.fstat`` (arquitetura,
seção 5, passo 4): a segunda leitura de ``fstat`` do arquivo-alvo só devolve depois de o
teste ter acrescentado bytes ao arquivo.
"""

import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import encerrar, escrever_nota_documento, ler_linha
from tests.support.pdf import TextLine, write_pdf

from prometeu.application.ingest import IngestPipeline
from prometeu.document.contracts import GraphIndexError
from prometeu.document.ingest import IngestRequest
from prometeu.vault.layout import VaultLayout


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    VaultLayout(vault).ensure()
    return vault


def _consultar(db: Path, sql: str, *parametros: object) -> list[tuple[Any, ...]]:
    conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return conexao.execute(sql, parametros).fetchall()
    finally:
        conexao.close()


def _titulo_do_no(db: Path, id_: str) -> str | None:
    linhas = _consultar(db, "SELECT titulo FROM nos WHERE id = ?", id_)
    return linhas[0][0] if linhas else None


class TestCorridaIndiceIngestao:
    """Corrida indexador vs ingestão (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 trava SO + fstat antes/depois")
    def test_indexador_e_ingestao_concorrentes_nao_corrompem(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = _vault(tmp_path)
        escrever_nota_documento(vault, "doc-00000000", "Inicial", "Texto inicial.")
        entrada = tmp_path / "entrada"
        entrada.mkdir()
        erros: list[BaseException] = []

        def indexar_em_loop() -> None:
            try:
                for _ in range(8):
                    indexar_vault(vault)
            except BaseException as erro:  # o teste precisa ver qualquer falha da thread
                erros.append(erro)

        def ingerir_em_loop() -> None:
            try:
                for i in range(4):
                    pdf = write_pdf(
                        entrada / f"doc{i}.pdf",
                        [
                            [
                                TextLine(f"Documento {i}", 72, 770, 20),
                                TextLine(f"Texto {i}.", 72, 730),
                            ]
                        ],
                        {"Title": f"Obra {i}"},
                    )
                    IngestPipeline().run(IngestRequest((pdf,), vault))
            except BaseException as erro:
                erros.append(erro)

        threads = [
            threading.Thread(target=indexar_em_loop),
            threading.Thread(target=ingerir_em_loop),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)
        assert not any(t.is_alive() for t in threads), "thread travada (deadlock ou trava presa)"
        assert erros == []

        indexar_vault(vault)  # passada final, já sem concorrência
        db = vault / ".prometeu" / "indice.sqlite"
        assert _consultar(db, "PRAGMA integrity_check") == [("ok",)]
        notas = list((vault / "prometeu" / "documentos").glob("*.md"))
        documentos = _consultar(db, "SELECT COUNT(*) FROM nos WHERE tipo = 'documento'")
        assert len(notas) == 5  # a inicial + as 4 ingeridas
        assert documentos == [(5,)]  # nenhuma nota ficou de fora nem pela metade

    @pytest.mark.xfail(strict=True, reason="gate G: G10 trava SO impede dois indexadores")
    def test_segundo_indexador_recebe_INDEX_LOCKED_e_o_indice_fica_intacto(
        self, tmp_path: Path
    ) -> None:
        from prometeu.graph.indexer import TravaIndice, indexar_vault

        vault = _vault(tmp_path)
        escrever_nota_documento(vault, "doc-11111111", "Sentinela", "Texto sentinela.")
        indexar_vault(vault)  # cria o índice com a nota-sentinela
        db = vault / ".prometeu" / "indice.sqlite"
        escrever_nota_documento(vault, "doc-12121212", "Nova", "Texto novo.")

        trava = TravaIndice(vault)
        trava.adquirir()
        try:
            with pytest.raises(GraphIndexError) as caught:
                indexar_vault(vault)
        finally:
            trava.liberar()

        assert caught.value.code == "INDEX_LOCKED"
        assert caught.value.exit_code == 8
        assert _titulo_do_no(db, "doc-11111111") == "Sentinela"
        assert _titulo_do_no(db, "doc-12121212") is None  # o indexador barrado não escreveu
        indexar_vault(vault)  # solta a trava → a próxima passada funciona
        assert _titulo_do_no(db, "doc-12121212") == "Nova"

    @pytest.mark.xfail(strict=True, reason="gate G: G10 leitura com fstat antes/depois")
    def test_arquivo_modificado_durante_a_leitura_avisa_e_fica_para_a_proxima_passada(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = _vault(tmp_path)
        nota = escrever_nota_documento(vault, "doc-22222222", "Versao 1", "Texto da versão 1.")
        db = vault / ".prometeu" / "indice.sqlite"
        indexar_vault(vault)
        assert _titulo_do_no(db, "doc-22222222") == "Versao 1"
        # versão 2 em disco; durante a leitura dela o teste acrescenta a "versão 3"
        escrever_nota_documento(vault, "doc-22222222", "Versao 2", "Texto da versão 2.")
        alvo = os.stat(nota)
        chamadas: list[int] = []
        fstat_real = os.fstat

        def fstat_que_modifica_no_meio(fd: int) -> os.stat_result:
            info = fstat_real(fd)
            if info.st_ino == alvo.st_ino and info.st_size == alvo.st_size:
                chamadas.append(fd)
                if len(chamadas) == 2:  # 2ª leitura de fstat = depois de ler os bytes
                    with nota.open("ab") as escrita:
                        escrita.write(b"\nAcrescentado durante a leitura.\n")
                    info = fstat_real(fd)
            return info

        monkeypatch.setattr(os, "fstat", fstat_que_modifica_no_meio)
        avisos = indexar_vault(vault)
        monkeypatch.undo()

        assert len(chamadas) == 2  # o indexador conferiu antes e depois da leitura
        assert [a.code for a in avisos].count("INDEX_FILE_CHANGED") == 1
        assert _titulo_do_no(db, "doc-22222222") == "Versao 1"  # o derivado antigo permanece
        proximos = indexar_vault(vault)  # sem interferência: processa a versão final
        assert "INDEX_FILE_CHANGED" not in [a.code for a in proximos]
        assert _titulo_do_no(db, "doc-22222222") == "Versao 2"
        assert (
            _consultar(db, "SELECT COUNT(*) FROM trechos_fts WHERE texto LIKE ?", "%Acrescentado%")[
                0
            ][0]
            >= 1
        )


_TRAVA_E_ESPERA = textwrap.dedent(
    """\
    import sys
    from pathlib import Path
    from prometeu.graph.indexer import TravaIndice

    trava = TravaIndice(Path(sys.argv[1]))
    trava.adquirir()
    print("PRONTO", flush=True)
    sys.stdin.readline()  # espera o pai fechar o stdin
    trava.liberar()
    """
)

_INDEXA_E_RELATA = textwrap.dedent(
    """\
    import sys
    from pathlib import Path
    from prometeu.document.contracts import GraphIndexError
    from prometeu.graph.indexer import indexar_vault

    try:
        indexar_vault(Path(sys.argv[1]))
        print("SUCESSO_INESPERADO")
    except GraphIndexError as erro:
        print(erro.code)
    """
)


class TestCorridaIndexadorDoisProcessos:
    """Dois processos indexadores (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 trava SO funciona entre processos")
    def test_dois_processos_um_recebe_INDEX_LOCKED(self, tmp_path: Path) -> None:
        # os scripts são gerados com textwrap.dedent e conferidos antes de rodar
        compile(_TRAVA_E_ESPERA, "<processo 1>", "exec")
        compile(_INDEXA_E_RELATA, "<processo 2>", "exec")
        from prometeu.graph.indexer import indexar_vault

        vault = _vault(tmp_path)
        escrever_nota_documento(vault, "doc-33333333", "Sentinela", "Texto sentinela.")
        indexar_vault(vault)
        db = vault / ".prometeu" / "indice.sqlite"
        escrever_nota_documento(vault, "doc-34343434", "Nova", "Texto novo.")

        proc1 = subprocess.Popen(
            [sys.executable, "-c", _TRAVA_E_ESPERA, str(vault)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            assert ler_linha(proc1, prazo_s=15).strip() == b"PRONTO"  # trava de fato pega
            proc2 = subprocess.run(
                [sys.executable, "-c", _INDEXA_E_RELATA, str(vault)],
                capture_output=True,
                text=True,
                timeout=20,
            )
            assert proc2.stdout.strip() == "INDEX_LOCKED"
            assert _titulo_do_no(db, "doc-33333333") == "Sentinela"
            assert _titulo_do_no(db, "doc-34343434") is None
        finally:
            if proc1.stdin is not None:
                proc1.stdin.close()  # o filho 1 solta a trava e sai
            encerrar(proc1)

        indexar_vault(vault)  # trava solta (o SO a solta mesmo se o processo morrer)
        assert _titulo_do_no(db, "doc-34343434") == "Nova"


class TestTransacaoPorArquivo:
    """Transação por arquivo no indexador (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 transação por arquivo")
    def test_nota_ilegivel_e_pulada_sem_estado_parcial_e_sem_afetar_as_outras(
        self, tmp_path: Path
    ) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = _vault(tmp_path)
        a = escrever_nota_documento(vault, "doc-44444444", "Nota A", "Texto A.")
        b = escrever_nota_documento(vault, "doc-55555555", "Nota B", "Texto B.")
        indexar_vault(vault)
        db = vault / ".prometeu" / "indice.sqlite"
        antes = _consultar(
            db,
            "SELECT COUNT(*) FROM nos n JOIN arquivos a ON a.id = n.arquivo_id WHERE a.caminho = ?",
            b.relative_to(vault).as_posix(),
        )[0][0]
        assert antes > 0

        b.write_bytes(b"\xff\xfe\x00 nao e UTF-8")  # b passa a ser ilegível
        a_antes = a.stat().st_mtime_ns
        avisos = indexar_vault(vault)

        assert a.stat().st_mtime_ns == a_antes
        assert [x.code for x in avisos].count("INDEX_NOTE_SKIPPED") == 1
        assert _titulo_do_no(db, "doc-44444444") == "Nota A"
        depois = _consultar(
            db,
            "SELECT COUNT(*) FROM nos n JOIN arquivos a ON a.id = n.arquivo_id WHERE a.caminho = ?",
            b.relative_to(vault).as_posix(),
        )[0][0]
        assert depois in (0, antes)  # tudo ou nada: nunca metade dos nós de b
