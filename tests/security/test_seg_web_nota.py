"""Leitor de notas (``GET /api/nota/<id>``): o Markdown do arquivo, só de dentro do vault.

O pedido leva o id; o caminho vem do índice. Mesmo com o índice adulterado ou o arquivo trocado
por link depois da indexação, nada de fora do vault é lido, e o erro não traz texto nem caminho.
"""

import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import escrever_nota_usuario, requisitar, servidor_web

_DOC = "doc-11111111"
_SEGREDO = "SEGREDO-FORA-DO-VAULT"
_NOTA = """---
tags: [estudo]
aliases:
  - LGPD
autor: "Autora fictícia"
cssclasses: larga
---
# Bases

| A | B |
|---|---|
| **x** | [[Alvo]] |

Veja [[Alvo#Prazo|o prazo]], [relativo](../Pasta/Alvo.md), [[Repetida]] e [[Não existe]].
"""


def _vault_com_notas(vault: Path) -> None:
    escrever_nota_usuario(vault, "Estudos/Bases.md", _NOTA)
    escrever_nota_usuario(vault, "Pasta/Alvo.md", "# Alvo\n\n## Prazo\n\nCinco dias.\n")
    escrever_nota_usuario(vault, "A/Repetida.md", "um\n")
    escrever_nota_usuario(vault, "B/Repetida.md", "dois\n")


def _id_de(vault: Path, caminho: str) -> str:
    with sqlite3.connect(vault / ".prometeu" / "indice.sqlite") as db:
        linha = db.execute(
            "SELECT n.id FROM nos AS n JOIN arquivos AS a ON a.id = n.arquivo_id "
            "WHERE a.caminho = ? AND n.tipo = 'documento'",
            (caminho,),
        ).fetchone()
    return str(linha[0])


def _ler(servidor: Any, id_no: str) -> Any:
    return requisitar(servidor, "GET", f"/api/nota/{id_no}")


def test_devolve_o_markdown_com_propriedades_e_links_resolvidos(tmp_path: Path) -> None:
    with servidor_web(tmp_path, preparar=_vault_com_notas, indexar=True) as servidor:
        vault = tmp_path / "vault"
        alvo = _id_de(vault, "Pasta/Alvo.md")
        resposta = _ler(servidor, _id_de(vault, "Estudos/Bases.md"))
    nota = resposta.json()
    assert resposta.status == 200
    assert nota["texto"].startswith("# Bases\n\n| A | B |\n|---|---|\n| **x** | [[Alvo]] |")
    assert nota["caminho"] == "Estudos/Bases.md"
    assert nota["tags"] == ["estudo"]
    assert nota["propriedades"] == [
        {"nome": "Outros nomes", "valor": "LGPD"},
        {"nome": "Autor", "valor": "Autora fictícia"},
    ]
    # Nome repetido e nota que não existe ficam sem link, como no índice.
    assert {(link["alvo"], link["id"]) for link in nota["links"]} == {
        ("Alvo", alvo),
        ("../Pasta/Alvo.md", alvo),
    }
    assert nota["cortada"] is False


def test_nota_de_documento_sai_sem_a_sentinela_e_a_secao_vazia(tmp_path: Path) -> None:
    def preparar(vault: Path) -> None:
        nota = vault / "prometeu" / "documentos" / f"{_DOC}.md"
        nota.write_text(
            nota.read_text(encoding="utf-8") + "\n%% prometeu:usuario %%\n## Notas\n",
            encoding="utf-8",
        )

    with servidor_web(tmp_path, preparar=preparar, indexar=True) as servidor:
        texto = _ler(servidor, _DOC).json()["texto"]
    assert "Parágrafo do documento" in texto
    assert "prometeu:usuario" not in texto
    assert "## Notas" not in texto


def test_entidade_abre_com_as_notas_do_usuario_e_sem_arquivo_vem_vazia(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        vault = tmp_path / "vault"
        norma = "norma-lei-13709-2018"
        gerada = vault / "prometeu" / "normas" / "lei-13709-2018.md"
        gerada.write_text(
            gerada.read_text(encoding="utf-8").replace("## Notas\n", "## Notas\n\nRevisar.\n"),
            encoding="utf-8",
        )
        com_nota = _ler(servidor, norma)
        gerada.unlink()
        sem_arquivo = _ler(servidor, norma)
    assert com_nota.status == sem_arquivo.status == 200
    assert com_nota.json()["texto"] == "## Notas\n\nRevisar."
    assert (sem_arquivo.json()["texto"], sem_arquivo.json()["caminho"]) == ("", None)


@pytest.mark.parametrize(
    "caminho",
    [
        "../fora.md",
        "prometeu/../../fora.md",
        "/etc/passwd",
        ".prometeu/interno.md",
        "C:/fora.md",
        "a\\..\\fora.md",
        "prometeu//documentos/x.md",
        "fora.txt",
    ],
)
def test_indice_adulterado_nao_abre_arquivo_de_fora(tmp_path: Path, caminho: str) -> None:
    (tmp_path / "fora.md").write_text(_SEGREDO, encoding="utf-8")
    with servidor_web(tmp_path, indexar=True) as servidor:
        vault = tmp_path / "vault"
        (vault / ".prometeu" / "interno.md").write_text(_SEGREDO, encoding="utf-8")
        (vault / "fora.txt").write_text(_SEGREDO, encoding="utf-8")
        with sqlite3.connect(vault / ".prometeu" / "indice.sqlite") as db:
            db.execute(
                "UPDATE arquivos SET caminho = ? WHERE caminho = ?",
                (caminho, f"prometeu/documentos/{_DOC}.md"),
            )
        resposta = _ler(servidor, _DOC)
    assert (resposta.status, resposta.json()["codigo"]) == (404, "NOTE_UNAVAILABLE")
    assert _SEGREDO not in resposta.corpo.decode()
    assert "fora" not in resposta.json()["mensagem"]


@pytest.mark.skipif(os.name == "nt", reason="criar link simbólico pede privilégio no Windows")
@pytest.mark.parametrize("nivel", ["arquivo", "pasta"])
def test_link_simbolico_posto_depois_da_indexacao_e_recusado(tmp_path: Path, nivel: str) -> None:
    fora = tmp_path / "fora"
    fora.mkdir()
    (fora / f"{_DOC}.md").write_text(_SEGREDO, encoding="utf-8")
    with servidor_web(tmp_path, indexar=True) as servidor:
        pasta = tmp_path / "vault" / "prometeu" / "documentos"
        if nivel == "arquivo":
            (pasta / f"{_DOC}.md").unlink()
            (pasta / f"{_DOC}.md").symlink_to(fora / f"{_DOC}.md")
        else:
            shutil.rmtree(pasta)
            pasta.symlink_to(fora, target_is_directory=True)
        resposta = _ler(servidor, _DOC)
    assert resposta.status == 404
    assert _SEGREDO not in resposta.corpo.decode()


@pytest.mark.parametrize("dados", [b"\xff\xfe\x00", b"texto\x00nulo", None])
def test_arquivo_ilegivel_ou_apagado_vira_404_sem_detalhe(
    tmp_path: Path, dados: bytes | None
) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        nota = tmp_path / "vault" / "prometeu" / "documentos" / f"{_DOC}.md"
        if dados is None:
            nota.unlink()
        else:
            nota.write_bytes(dados)
        resposta = _ler(servidor, _DOC)
    assert (resposta.status, resposta.json()["codigo"]) == (404, "NOTE_UNAVAILABLE")
    assert str(tmp_path) not in resposta.corpo.decode()


def test_nota_longa_e_cortada_e_avisa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("prometeu.web.leitor.MAX_TEXTO", 60)
    with servidor_web(
        tmp_path,
        preparar=lambda v: escrever_nota_usuario(v, "Longa.md", "parágrafo curto\n\n" * 20),
        indexar=True,
    ) as servidor:
        nota = _ler(servidor, _id_de(tmp_path / "vault", "Longa.md")).json()
    assert nota["cortada"] is True
    assert nota["texto"].endswith("parágrafo curto")
    assert len(nota["texto"]) <= 60


def test_id_e_parametros_sao_validados(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        casos = {
            "/api/nota/": 404,
            f"/api/nota/{_DOC}/extra": 404,
            "/api/nota/..%2f..%2ffora": 400,
            "/api/nota/doc-deadbeef": 404,
            f"/api/nota/{_DOC}?cursor=x": 400,
        }
        obtidos = {rota: requisitar(servidor, "GET", rota).status for rota in casos}
        post = requisitar(servidor, "POST", f"/api/nota/{_DOC}", corpo=b"")
    assert obtidos == casos
    assert post.status == 405
