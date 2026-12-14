"""Testes de segurança T22: travessia ou link no que o servidor web entrega.

Vetores: ``/assets/<caminho>`` (sem token), ``/api/anexo/<doc>/<nome>``, ``%2e%2e``, ``%2f``,
``\\``, caminho absoluto e link simbólico (ou junção) dentro de ``prometeu/anexos/``.

Mitigação (arquitetura, T22): estáticos por tabela fixa montada no início a partir do build
empacotado (nome → bytes), sem caminho vindo da URL; anexo por ``is_safe_attachment_name``,
resolução contra ``prometeu/anexos/<doc>/``, recusa de link (``is_link``) e conferência de
contenção depois de resolver. Aceite: 404 ou 400 e **nenhum byte de fora** entregue, conferido
contra arquivos-sentinela (o ``pyproject.toml`` do repositório, que está fora da raiz de
estáticos, e um arquivo-sentinela criado fora do vault).

Symlink sem privilégio no Windows → ``skip`` com motivo; junção só no Windows.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from seg_apoio import SENTINELA, Resposta, requisitar, servidor_web

_PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)
_DOC = "doc-11111111"

_TRAVESSIAS_EM_ASSETS = [
    "/assets/..%2f..%2fpyproject.toml",
    "/assets/..%2F..%2F..%2Fpyproject.toml",
    "/assets/%2e%2e/%2e%2e/pyproject.toml",
    "/assets/%2e%2e%2f%2e%2e%2fpyproject.toml",
    "/assets/%2E%2E%5C%2E%2E%5Cpyproject.toml",
    "/assets/..%5c..%5cpyproject.toml",
    "/assets/..\\..\\pyproject.toml",
    "/assets/../../pyproject.toml",
    "/assets/..%252f..%252fpyproject.toml",
    "/assets//etc/passwd",
    "/assets/%2fetc%2fpasswd",
    "/assets/C:%5cWindows%5cwin.ini",
    "/assets/C:/Windows/win.ini",
    "/assets/index.html%00.png",
    "/assets/....//....//pyproject.toml",
]


def _sem_bytes_de_fora(resposta: Resposta) -> None:
    corpo = resposta.corpo
    assert b"[project]" not in corpo  # trecho do pyproject.toml do repositório
    assert b"root:x:" not in corpo  # /etc/passwd
    assert b"[fonts]" not in corpo  # C:\Windows\win.ini
    assert SENTINELA.encode() not in corpo


def _recusada(resposta: Resposta) -> None:
    assert resposta.status in (400, 404)
    _sem_bytes_de_fora(resposta)


def _criar_symlink(link: Path, alvo: Path, *, diretorio: bool = False) -> None:
    """Cria o symlink ou pula o teste (Windows sem privilégio/modo desenvolvedor)."""
    try:
        link.symlink_to(alvo, target_is_directory=diretorio)
    except (OSError, NotImplementedError) as erro:
        pytest.skip(f"symlink sem privilégio nesta plataforma: {type(erro).__name__}")


def _pasta_com_figura(vault: Path) -> Path:
    """``prometeu/anexos/doc-11111111/figura.png`` real; devolve a pasta."""
    pasta = vault / "prometeu" / "anexos" / _DOC
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "figura.png").write_bytes(_PNG)
    return pasta


def _preparar_anexos(vault: Path) -> None:
    _pasta_com_figura(vault)


class TestWebEstaticosTravessia:
    """``/assets/*`` (sem token) nunca entrega arquivo escolhido pelo caminho da URL."""

    def test_a_sentinela_do_repositorio_existe(self) -> None:
        """Garante que o teste não é vazio: o arquivo que a travessia tentaria ler existe."""
        assert b"[project]" in _PYPROJECT.read_bytes()

    @pytest.mark.xfail(strict=True, reason="gate I: I5 estáticos por tabela fixa, sem caminho")
    def test_assets_com_travessia_e_recusado_e_nao_entrega_nenhum_byte_de_fora(
        self, tmp_path: Path
    ) -> None:
        with servidor_web(tmp_path) as servidor:
            respostas = {
                c: requisitar(servidor, "GET", c, token=False) for c in _TRAVESSIAS_EM_ASSETS
            }
            com_token = requisitar(servidor, "GET", _TRAVESSIAS_EM_ASSETS[0])

        for caminho, resposta in respostas.items():
            assert resposta.status in (400, 404), caminho
            _sem_bytes_de_fora(resposta)
        _recusada(com_token)

    @pytest.mark.xfail(strict=True, reason="gate I: I5 estáticos por tabela fixa, sem caminho")
    def test_assets_legitimo_continua_servido_pela_tabela_fixa(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path) as servidor:
            raiz = requisitar(servidor, "GET", "/", token=False)

        assert raiz.status == 200
        assert raiz.cabecalhos["content-type"].startswith("text/html")
        assert b"<script" in raiz.corpo or b"<div" in raiz.corpo  # é o front empacotado

    @pytest.mark.xfail(strict=True, reason="gate I: I5 estáticos só respondem GET/HEAD")
    @pytest.mark.parametrize("metodo", ["POST", "PUT", "DELETE", "PATCH"])
    def test_assets_nao_aceita_metodos_de_escrita(self, tmp_path: Path, metodo: str) -> None:
        with servidor_web(tmp_path) as servidor:
            resposta = requisitar(servidor, metodo, "/assets/app.js", token=False, corpo=b"x")

        assert resposta.status in (404, 405)
        _sem_bytes_de_fora(resposta)


_NOMES_INVALIDOS = [
    "..%2fnota.md",
    "..%5cnota.md",
    "../figura.png",
    "..\\figura.png",
    "%2e%2e%2ffigura.png",
    "figura.txt",
    "figura",
    ".png",
    "figura.png.",
    "figura%20.png",
    "a%00.png",
    "CON.png",
    "NUL.png",
    "a b.png",
    "C:%5cfigura.png",
    "%2fetc%2fpasswd.png",
    "a" * 300 + ".png",
]
_DOCS_INVALIDOS = [
    "..%2f..%2fpyproject.toml",
    "%2e%2e",
    "doc-11111111%2f..%2f..",
    "..",
    "CON",
    "a%00b",
]


class TestWebAnexoNome:
    """``/api/anexo/<doc>/<nome>``: nome e documento validados antes de tocar o disco."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I7 /api/anexo valida o nome (400)")
    @pytest.mark.parametrize("nome", _NOMES_INVALIDOS)
    def test_nome_de_anexo_invalido_e_400(self, tmp_path: Path, nome: str) -> None:
        with servidor_web(tmp_path, preparar=_preparar_anexos) as servidor:
            resposta = requisitar(servidor, "GET", f"/api/anexo/{_DOC}/{nome}")

        assert resposta.status == 400
        assert resposta.json()["codigo"] == "WEB_REQUEST_INVALID"
        _sem_bytes_de_fora(resposta)

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I7 /api/anexo valida o documento (400)")
    @pytest.mark.parametrize("doc", _DOCS_INVALIDOS)
    def test_documento_do_anexo_invalido_e_400(self, tmp_path: Path, doc: str) -> None:
        with servidor_web(tmp_path, preparar=_preparar_anexos) as servidor:
            resposta = requisitar(servidor, "GET", f"/api/anexo/{doc}/figura.png")

        assert resposta.status == 400
        assert resposta.json()["codigo"] == "WEB_REQUEST_INVALID"
        _sem_bytes_de_fora(resposta)

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I7 /api/anexo serve só imagem do vault")
    def test_anexo_valido_e_servido_e_inexistente_e_404(self, tmp_path: Path) -> None:
        with servidor_web(tmp_path, preparar=_preparar_anexos) as servidor:
            existe = requisitar(servidor, "GET", f"/api/anexo/{_DOC}/figura.png")
            falta = requisitar(servidor, "GET", f"/api/anexo/{_DOC}/outra.png")
            sem_token = requisitar(servidor, "GET", f"/api/anexo/{_DOC}/figura.png", token=False)

        assert existe.status == 200
        assert existe.corpo == _PNG
        assert existe.cabecalhos["content-type"] == "image/png"
        assert existe.cabecalhos["x-content-type-options"] == "nosniff"
        assert falta.status == 404
        assert sem_token.status == 401  # /api/* exige o token, anexos inclusive


class TestWebAnexoLinks:
    """Link simbólico ou junção dentro de ``prometeu/anexos/`` nunca é seguido."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I7 /api/anexo recusa link (is_link)")
    def test_arquivo_que_e_symlink_para_fora_nao_e_entregue(self, tmp_path: Path) -> None:
        fora = tmp_path / "fora-do-vault.png"
        fora.write_bytes(_PNG + SENTINELA.encode())

        def preparar(vault: Path) -> None:
            _criar_symlink(_pasta_com_figura(vault) / "atalho.png", fora)

        with servidor_web(tmp_path, preparar=preparar) as servidor:
            resposta = requisitar(servidor, "GET", f"/api/anexo/{_DOC}/atalho.png")

        _recusada(resposta)

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I7 /api/anexo recusa pasta que é link")
    def test_pasta_do_documento_que_e_symlink_para_fora_nao_e_entregue(
        self, tmp_path: Path
    ) -> None:
        fora = tmp_path / "pasta-fora"
        fora.mkdir()
        (fora / "figura.png").write_bytes(_PNG + SENTINELA.encode())

        def preparar(vault: Path) -> None:
            anexos = vault / "prometeu" / "anexos"
            anexos.mkdir(parents=True, exist_ok=True)
            _criar_symlink(anexos / "doc-22222222", fora, diretorio=True)

        with servidor_web(tmp_path, preparar=preparar) as servidor:
            resposta = requisitar(servidor, "GET", "/api/anexo/doc-22222222/figura.png")

        _recusada(resposta)

    @pytest.mark.xfail(strict=True, reason="gate I: I5/I7 /api/anexo recusa junção do Windows")
    @pytest.mark.skipif(sys.platform != "win32", reason="junção é do Windows")
    def test_pasta_do_documento_que_e_juncao_nao_e_entregue(self, tmp_path: Path) -> None:
        fora = tmp_path / "pasta-fora"
        fora.mkdir()
        (fora / "figura.png").write_bytes(_PNG + SENTINELA.encode())

        def preparar(vault: Path) -> None:
            anexos = vault / "prometeu" / "anexos"
            anexos.mkdir(parents=True, exist_ok=True)
            resultado: Any = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(anexos / "doc-33333333"), str(fora)],
                capture_output=True,
            )
            if resultado.returncode != 0:
                pytest.skip("não foi possível criar a junção")

        with servidor_web(tmp_path, preparar=preparar) as servidor:
            resposta = requisitar(servidor, "GET", "/api/anexo/doc-33333333/figura.png")

        _recusada(resposta)


class TestWebSemFrontEmpacotado:
    """``WEB_UNAVAILABLE``: instalação de desenvolvimento, sem ``web/static/`` (gate I)."""

    @pytest.mark.xfail(strict=True, reason="gate I: I5 WEB_UNAVAILABLE sem o front empacotado")
    def test_graph_serve_sem_web_static_sai_com_2_e_WEB_UNAVAILABLE(self, tmp_path: Path) -> None:
        import shutil

        from seg_apoio import vault_sintetico

        origem = Path(__file__).resolve().parents[2] / "src" / "prometeu"
        copia = tmp_path / "pythonpath"
        shutil.copytree(
            origem, copia / "prometeu", ignore=shutil.ignore_patterns("static", "__pycache__")
        )
        ambiente = {**os.environ, "PYTHONPATH": str(copia), "PYTHONUTF8": "1"}
        vault = vault_sintetico(tmp_path)

        resultado = subprocess.run(
            [sys.executable, "-m", "prometeu", "graph", "serve", "--vault", str(vault)],
            env=ambiente,
            capture_output=True,
            text=True,
            timeout=30,
        )

        assert resultado.returncode == 2
        assert "WEB_UNAVAILABLE" in resultado.stdout + resultado.stderr
