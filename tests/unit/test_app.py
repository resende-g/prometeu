"""Aplicativo de desktop (gate J, J8): configuração, telas e o fluxo da janela com um
pywebview simulado (a indexação e o servidor são os de verdade)."""

import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from prometeu import app


class _Eventos:
    def __init__(self) -> None:
        self.closed: list[Any] = []


class _Janela:
    def __init__(self, escolha: list[str] | None) -> None:
        self.escolha = escolha
        self.htmls: list[str] = []
        self.urls: list[str] = []
        self.titulos: list[str] = []
        self.dialogos = 0
        self.native = None
        self.fechada = 0

    def destroy(self) -> None:
        self.fechada += 1

    def load_html(self, conteudo: str) -> None:
        self.htmls.append(conteudo)

    def load_url(self, url: str) -> None:
        self.urls.append(url)

    def set_title(self, titulo: str) -> None:
        self.titulos.append(titulo)

    def create_file_dialog(self, tipo: object) -> list[str] | None:
        self.dialogos += 1
        return self.escolha


class _Webview:
    class FileDialog:
        FOLDER = "pasta"


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    (vault / "notas").mkdir(parents=True)
    (vault / "notas" / "a.md").write_text("# A\n\nArt. 7º da Lei 13.709/2018.\n", "utf-8")
    return vault


def test_configuracao_salva_e_le_o_vault(tmp_path: Path) -> None:
    pasta = tmp_path / "config"
    assert app.Configuracao.carregar(pasta).vault is None
    app.Configuracao(tmp_path).salvar(pasta)
    assert app.Configuracao.carregar(pasta).vault == tmp_path
    (pasta / "app.json").write_text("{lixo", "utf-8")
    assert app.Configuracao.carregar(pasta).vault is None


def test_tela_escapa_o_texto() -> None:
    pagina = app.tela("<script>x</script>", "C:\\a & b")
    assert "<script>x" not in pagina and "&lt;script&gt;" in pagina and "&amp;" in pagina


def test_primeira_abertura_pergunta_o_vault_indexa_e_abre_a_interface(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    pasta = tmp_path / "config"
    janela = _Janela([str(vault)])
    sessao = app._Sessao()
    try:
        sessao.iniciar(janela, _Webview, app.Configuracao(), pasta)
        assert janela.dialogos == 1
        assert app.Configuracao.carregar(pasta).vault == vault
        assert janela.titulos == ["Prometeu · vault"]
        (url,) = janela.urls
        assert url.startswith("http://127.0.0.1:") and "#t=" in url
        token = url.split("#t=", 1)[1]
        base = url.split("#", 1)[0].rstrip("/")
        pedido = urllib.request.Request(f"{base}/api/config", headers={"X-Prometeu-Token": token})
        with urllib.request.urlopen(pedido, timeout=5) as resposta:  # noqa: S310 (loopback)
            assert json.loads(resposta.read())["watch"] is True
        assert (vault / ".prometeu" / "indice.sqlite").is_file()
        assert (vault / "prometeu" / "normas" / "lei-13709-2018.md").is_file()
    finally:
        sessao.parar()
    assert sessao.observador is not None
    sessao.observador.join(timeout=10)
    assert not sessao.observador.is_alive()


def test_vault_salvo_nao_pergunta_de_novo(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    janela = _Janela(None)
    sessao = app._Sessao()
    try:
        sessao.iniciar(janela, _Webview, app.Configuracao(vault), tmp_path / "config")
        assert janela.dialogos == 0 and len(janela.urls) == 1
    finally:
        sessao.parar()


def test_cancelar_a_escolha_explica_e_nao_abre_nada(tmp_path: Path) -> None:
    janela = _Janela(None)
    sessao = app._Sessao()
    sessao.iniciar(janela, _Webview, app.Configuracao(), tmp_path / "config")
    assert janela.urls == [] and "Nenhuma pasta escolhida" in janela.htmls[-1]
    assert not (tmp_path / "config").exists()


def test_sem_pywebview_explica_e_sai_com_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import builtins

    original = builtins.__import__

    def sem_webview(nome: str, *args: Any, **kwargs: Any) -> Any:
        if nome == "webview":
            raise ImportError(nome)
        return original(nome, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", sem_webview)
    assert app.main([]) == 1
    assert "pywebview" in capsys.readouterr().err


def test_so_o_aplicativo_instalado_recebe_o_atualizar_agora(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prometeu.application import atualizar

    vault = _vault(tmp_path)
    for instalado in (None, tmp_path):
        monkeypatch.setattr(atualizar, "pasta_da_instalacao", lambda pasta=instalado: pasta)
        janela, sessao = _Janela(None), app._Sessao()
        try:
            sessao.iniciar(janela, _Webview, app.Configuracao(vault), tmp_path / "config")
            assert (sessao.servidor.atualizador is None) is (instalado is None)
            if instalado is not None:
                sessao.servidor.atualizador._fechar()
                assert janela.fechada == 1
        finally:
            sessao.parar()
