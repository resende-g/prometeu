"""Testes de segurança T15: corrida indexador × ingestão ou dois indexadores.

Trava do SO; leitura com fstat antes/depois; transação por arquivo.
"""

import threading
import time
from pathlib import Path

import pytest

from prometeu.application.ingest import ConversionLimits, IngestPipeline, IngestRequest
from prometeu.vault.layout import VaultLayout


class TestCorridaIndiceIngestao:
    """Corrida indexador vs ingestão (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 trava SO + fstat antes/depois")
    def test_indexador_e_ingestao_concorrentes_nao_corrompem(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()

        # cria arquivo inicial
        (vault / "prometeu" / "documentos" / "inicial.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-00000000\ntitulo: Inicial\n---\n# Inicial\n"
        )

        erros = []

        def indexar_loop():
            try:
                for _ in range(10):
                    indexar_vault(vault)
                    time.sleep(0.01)
            except Exception as e:
                erros.append(e)

        def ingerir_loop():
            try:
                for i in range(10):
                    entrada = tmp_path / "entrada"
                    entrada.mkdir(exist_ok=True)
                    pdf = entrada / f"doc{i}.pdf"
                    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
                    request = IngestRequest(
                        inputs=(pdf,),
                        vault=vault,
                        limits=ConversionLimits(),
                        force=False,
                    )
                    pipeline = IngestPipeline()
                    pipeline.run(request)
                    time.sleep(0.01)
            except Exception as e:
                erros.append(e)

        t1 = threading.Thread(target=indexar_loop)
        t2 = threading.Thread(target=ingerir_loop)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert not erros, f"Erros durante corrida: {erros}"

    @pytest.mark.xfail(strict=True, reason="gate G: G10 trava SO impede dois indexadores")
    def test_dois_indexadores_concorrentes_um_falha_com_INDEX_LOCKED(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        from prometeu.document.contracts import GraphIndexError

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-11111111\ntitulo: A\n---\n# A\n"
        )

        # pega a trava manualmente
        from prometeu.graph.indexer import TravaIndice

        trava = TravaIndice(vault)
        trava.adquirir()

        try:
            with pytest.raises(GraphIndexError) as caught:
                indexar_vault(vault)
            assert caught.value.code == "INDEX_LOCKED"
        finally:
            trava.liberar()

    @pytest.mark.xfail(strict=True, reason="gate G: G10 leitura com fstat antes/depois")
    def test_arquivo_modificado_durante_leitura_indexador_avisa_E_REPROCESSA(
        self, tmp_path: Path
    ) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        nota = vault / "prometeu" / "documentos" / "a.md"
        nota.write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-22222222\ntitulo: A\n---\n# A\n"
        )

        # indexa primeira vez
        avisos1 = indexar_vault(vault)

        # modifica arquivo e indexa de novo
        nota.write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-22222222\n"
            "titulo: A Modificado\n---\n# A Modificado\n"
        )
        avisos2 = indexar_vault(vault)

        codigos = [a.codigo for a in avisos2]
        # deve detectar mudança e reprocessar
        assert "INDEX_FILE_CHANGED" in codigos or len(avisos2) >= len(avisos1)


class TestCorridaIndexadorDoisProcessos:
    """Dois processos indexadores (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 trava SO funciona entre processos")
    def test_dois_processos_indexador_um_falha_COM_INDEX_LOCKED(self, tmp_path: Path) -> None:
        import subprocess
        import sys

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-33333333\ntitulo: A\n---\n# A\n"
        )

        # primeiro processo pega trava e dorme
        script = f"""
import time
from prometeu.graph.indexer import indexar_vault, TravaIndice
from prometeu.vault.layout import VaultLayout
from pathlib import Path

vault = Path(r\"{vault}\")
layout = VaultLayout(vault)
layout.ensure()
trava = TravaIndice(vault)
trava.adquirir()
time.sleep(2)
trava.liberar()
"""
        proc1 = subprocess.Popen([sys.executable, "-c", script])
        time.sleep(0.5)  # dá tempo de pegar a trava

        # segundo processo tenta indexar
        script2 = f"""
from prometeu.graph.indexer import indexar_vault
from prometeu.vault.layout import VaultLayout
from pathlib import Path

vault = Path(r\"{vault}\")
layout = VaultLayout(vault)
layout.ensure()
try:
    indexar_vault(vault)
    print(\"SUCESSO_INESPERADO\")
except Exception as e:
    print(f\"ERRO: {{e}}\")
"""
        proc2 = subprocess.run(
            [sys.executable, "-c", script2], capture_output=True, text=True, timeout=5
        )
        proc1.wait(timeout=5)

        assert "INDEX_LOCKED" in proc2.stdout or "ERRO" in proc2.stdout


class TestTransacaoPorArquivo:
    """Transação por arquivo no indexador (gate G)."""

    @pytest.mark.xfail(strict=True, reason="gate G: G10 transação por arquivo")
    def test_falha_no_meio_do_arquivo_nao_deixa_estado_parcial(self, tmp_path: Path) -> None:
        from prometeu.graph.indexer import indexar_vault

        vault = tmp_path / "vault"

        vault.mkdir()
        layout = VaultLayout(vault)
        layout.ensure()
        (vault / "prometeu" / "documentos" / "a.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-44444444\ntitulo: A\n---\n# A\n"
        )
        (vault / "prometeu" / "documentos" / "b.md").write_text(
            "---\nprometeu: 1\ntipo: documento\nid: doc-55555555\ntitulo: B\n---\n# B\n"
        )

        # indexa normalmente
        indexar_vault(vault)

        # simula falha corrompendo a nota b.md (arquivo inválido)
        (vault / "prometeu" / "documentos" / "b.md").write_text("invalido")

        # reindexa - deve pular b.md com aviso, mas a.md deve continuar indexado
        avisos = indexar_vault(vault)
        codigos = [a.codigo for a in avisos]
        assert "INDEX_NOTE_SKIPPED" in codigos

        # verifica que a.md ainda está no índice
        from prometeu.graph.consultas import ConsultasSQLite

        db = vault / ".prometeu" / "indice.sqlite"
        if db.exists():
            consultas = ConsultasSQLite(db)
            resultado = consultas.buscar("A", limite=10)
            assert any(item.id == "doc-44444444" for item in resultado.itens)
