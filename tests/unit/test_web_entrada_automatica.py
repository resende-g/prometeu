"""Ingestão automática de ``_entrada/``: regras da varredura, com um ingestor simulado."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from prometeu.web.entrada_automatica import ARQUIVO_ESTADO, EntradaAutomatica
from prometeu.web.middleware import ErroWeb
from prometeu.web.upload import IngestaoManager

PDF = b"%PDF-1.7 sintetico"


class _Ingestor:
    def __init__(self) -> None:
        self.nomes: list[str] = []
        self.falhas: dict[str, str] = {}
        self.ao_ler: Any = None

    def __call__(self, vault: Path, nome: str) -> dict[str, Any]:
        self.nomes.append(nome)
        if self.ao_ler is not None:
            self.ao_ler()
        if nome in self.falhas:
            return {"status": "failed", "codigo": self.falhas[nome], "nota": None}
        return {"status": "ingested", "codigo": None, "nota": f"prometeu/documentos/{nome}.md"}


class _Cenario:
    def __init__(self, vault: Path) -> None:
        self.vault = vault
        self.pasta = vault / "prometeu" / "_entrada"
        self.pasta.mkdir(parents=True)
        self.arquivo = vault / ".prometeu" / ARQUIVO_ESTADO
        self.ingestor = _Ingestor()
        self.vaga = IngestaoManager()
        self.entrada = self.nova()

    def nova(self) -> EntradaAutomatica:
        return EntradaAutomatica(self.vault, self.vaga, ingestor=self.ingestor)

    def soltar(self, nome: str, dados: bytes = PDF) -> Path:
        (self.pasta / nome).write_bytes(dados)
        return self.pasta / nome

    def passar(self, vezes: int = 2) -> list[str]:
        """Roda passadas e devolve só o que foi lido nelas."""
        antes = len(self.ingestor.nomes)
        for _ in range(vezes):
            self.entrada.passada()
        return self.ingestor.nomes[antes:]


@pytest.fixture
def c(tmp_path: Path) -> _Cenario:
    return _Cenario(tmp_path)


def test_desligada_por_padrao_nao_le_nem_escreve_nada(c: _Cenario) -> None:
    c.soltar("a.pdf")
    assert c.passar(3) == []
    assert c.entrada.estado()["ligada"] is False
    assert not (c.vault / ".prometeu").exists()


def test_ligada_le_so_o_que_chega_depois_e_uma_vez(c: _Cenario) -> None:
    c.soltar("antigo.pdf")
    c.entrada.ligar()
    assert c.passar(3) == []
    novo = c.soltar("novo.pdf")
    assert c.passar(4) == ["novo.pdf"]
    assert novo.read_bytes() == PDF
    estado = c.entrada.estado()
    assert estado["convertidas"] == 1
    assert estado["recentes"] == [{"nome": "novo.pdf", "nota": "prometeu/documentos/novo.pdf.md"}]


def test_espera_a_copia_terminar(c: _Cenario) -> None:
    c.entrada.ligar()
    c.soltar("a.pdf", PDF)
    assert c.passar(1) == []
    c.soltar("a.pdf", PDF + b" mais")
    assert c.passar(1) == []
    assert c.passar(1) == ["a.pdf"]


def test_reiniciar_nao_repete_e_le_o_que_chegou_com_o_app_fechado(c: _Cenario) -> None:
    c.entrada.ligar()
    c.soltar("a.pdf")
    c.passar()
    c.soltar("b.pdf")
    c.entrada = c.nova()
    assert c.passar(3) == ["b.pdf"]


def test_falha_nao_se_repete_ate_o_arquivo_mudar_ou_pedirem(c: _Cenario) -> None:
    c.ingestor.falhas["a.pdf"] = "PDF_ENCRYPTED"
    c.entrada.ligar()
    c.soltar("a.pdf")
    assert c.passar(4) == ["a.pdf"]
    assert c.entrada.estado()["falhas"] == [{"nome": "a.pdf", "codigo": "PDF_ENCRYPTED"}]
    c.entrada.tentar_de_novo()
    assert c.entrada.estado()["falhas"] == []
    assert c.passar(3) == ["a.pdf"]
    c.ingestor.falhas.clear()
    c.soltar("a.pdf", PDF + b" sem senha")
    assert c.passar(3) == ["a.pdf"]
    assert c.entrada.estado()["total_falhas"] == 0


def test_arquivo_retirado_e_devolvido_e_lido_de_novo(c: _Cenario) -> None:
    caminho = c.soltar("antigo.pdf")
    c.entrada.ligar()
    guardado = c.vault / "antigo.pdf"
    caminho.rename(guardado)
    c.passar(1)
    guardado.rename(caminho)
    assert c.passar(2) == ["antigo.pdf"]


def test_ignora_link_pasta_oculto_temporario_e_outros_formatos(c: _Cenario) -> None:
    c.entrada.ligar()
    fora = c.vault / "fora.pdf"
    fora.write_bytes(PDF)
    try:
        (c.pasta / "link.pdf").symlink_to(fora)
    except OSError:
        pass  # Windows sem permissão para criar links
    (c.pasta / "pasta.pdf").mkdir()
    c.soltar(".oculto.pdf")
    c.soltar("~$aberto.docx", b"PK\x03\x04")
    c.soltar("leia.txt", b"texto")
    assert c.passar(3) == []
    assert c.entrada.estado()["falhas"] == []


def test_markdown_vira_nota_sem_passar_pelo_leitor_de_documentos(c: _Cenario) -> None:
    c.soltar("antiga.md", b"# Antiga\n")
    c.entrada.ligar()
    original = c.soltar("Ideia.md", b"# Ideia\n\nVer [[Lei]].\n")
    c.soltar("Livro.md", PDF)  # os bytes mandam: é um PDF com o nome errado
    c.soltar("torta.md", b"\xff\xfe\x00")
    assert c.passar(4) == ["Livro.md"]
    notas = c.vault / "prometeu" / "notas"
    assert [p.name for p in notas.iterdir()] == ["Ideia.md"]
    assert (notas / "Ideia.md").read_bytes() == original.read_bytes()
    estado = c.entrada.estado()
    assert {"nome": "Ideia.md", "nota": "prometeu/notas/Ideia.md"} in estado["recentes"]
    assert estado["falhas"] == [{"nome": "torta.md", "codigo": "INPUT_FORMAT_UNKNOWN"}]


def test_upload_em_andamento_segura_a_vez_e_o_enviado_nao_e_lido_duas_vezes(c: _Cenario) -> None:
    c.entrada.ligar()
    id_ = c.vaga.iniciar("enviado.pdf")
    c.soltar("enviado.pdf")
    c.soltar("solto.pdf")
    assert c.passar(3) == []
    c.entrada.registrar("enviado.pdf")
    c.vaga.concluir(id_, nota=None)
    assert c.passar(3) == ["solto.pdf"]


def test_a_vaga_fica_ocupada_durante_a_leitura_e_livre_depois(c: _Cenario) -> None:
    def durante() -> None:
        assert c.entrada.estado()["processando"] == "a.pdf"
        with pytest.raises(ErroWeb) as erro:
            c.vaga.iniciar("outro.pdf")
        assert erro.value.codigo == "WEB_BUSY"

    c.ingestor.ao_ler = durante
    c.entrada.ligar()
    c.soltar("a.pdf")
    assert c.passar() == ["a.pdf"]
    assert c.entrada.estado()["convertidas"] == 1  # as asserções de ``durante`` passaram
    assert c.entrada.estado()["processando"] is None
    c.vaga.finalizar(c.vaga.iniciar("outro.pdf"))


def test_desligar_no_meio_para_depois_do_arquivo_em_andamento(c: _Cenario) -> None:
    c.entrada.ligar()
    c.soltar("a.pdf")
    c.soltar("b.pdf")
    c.ingestor.ao_ler = c.entrada.desligar
    assert c.passar(4) == ["a.pdf"]
    assert c.entrada.estado()["ligada"] is False
    assert json.loads(c.arquivo.read_text("utf-8")) == {"ligada": False, "vistos": {}}


def test_erro_inesperado_vira_codigo_fixo_e_libera_a_vaga(c: _Cenario) -> None:
    def quebrar() -> None:
        raise RuntimeError("texto do documento")

    c.ingestor.ao_ler = quebrar
    c.entrada.ligar()
    c.soltar("a.pdf")
    c.passar()
    assert c.entrada.estado()["falhas"] == [{"nome": "a.pdf", "codigo": "INGEST_FAILED"}]
    assert "texto do documento" not in c.arquivo.read_text("utf-8")
    c.vaga.finalizar(c.vaga.iniciar("outro.pdf"))


def test_estado_que_nao_grava_nao_vira_leitura_sem_fim(
    c: _Cenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    c.entrada.ligar()
    c.soltar("a.pdf")
    c.passar(1)

    def cheio(*_: object) -> None:
        raise OSError("disco cheio")

    monkeypatch.setattr(os, "replace", cheio)
    assert c.passar(4) == ["a.pdf"]
    assert [p.name for p in c.arquivo.parent.iterdir()] == [ARQUIVO_ESTADO]
    with pytest.raises(ErroWeb) as erro:
        c.entrada.desligar()
    assert erro.value.status == 503


@pytest.mark.parametrize(
    "corpo",
    [
        b"",
        b"{lixo",
        b"[]",
        b"\xff\xfe",
        b'{"ligada": 1}',
        b'{"ligada": "true"}',
        b"[" * 100_000,
    ],
)
def test_estado_invalido_vale_como_desligada(c: _Cenario, corpo: bytes) -> None:
    c.arquivo.parent.mkdir()
    c.arquivo.write_bytes(corpo)
    c.soltar("a.pdf")
    assert c.passar(3) == []
    assert c.entrada.estado()["ligada"] is False


def test_registros_tortos_sao_descartados(c: _Cenario) -> None:
    c.arquivo.parent.mkdir()
    vistos = {
        "a.pdf": [1, 2, "<b>texto</b>"],
        "b.pdf": [True, 2, "X"],
        "c.pdf": "x",
        "d.pdf": [1, 2, "OK_1"],
    }
    c.arquivo.write_text(json.dumps({"ligada": True, "vistos": vistos}), "utf-8")
    assert c.entrada.estado()["falhas"] == [{"nome": "d.pdf", "codigo": "OK_1"}]
