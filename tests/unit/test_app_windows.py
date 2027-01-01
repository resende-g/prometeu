"""Ícone da janela no Windows: o do Prometeu, e não o do ``pythonw.exe`` que a abre."""

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from prometeu import app


class _Evento(list[Any]):
    def __iadd__(self, chamada: Any) -> "_Evento":  # type: ignore[override,misc]
        self.append(chamada)
        return self

    def set(self) -> None:
        for chamada in self:
            chamada()


class _Janela:
    """Como no pywebview: ``native`` só existe depois que o sistema cria a janela."""

    def __init__(self) -> None:
        self.events = types.SimpleNamespace(before_show=_Evento(), closed=_Evento())
        self.native: Any = None


class _Webview(types.ModuleType):
    WebViewException = RuntimeError

    def __init__(self) -> None:
        super().__init__("webview")
        self.janela = _Janela()
        self.ao_aparecer: Any = None

    def create_window(self, *_args: Any, **_nomeados: Any) -> _Janela:
        return self.janela

    def start(self, funcao: Any, args: Any, **_nomeados: Any) -> None:
        """A ordem do pywebview 6: a função começa antes de a janela ser criada."""
        funcao(*args)
        self.janela.native = types.SimpleNamespace(Icon="python")
        self.janela.events.before_show.set()
        self.ao_aparecer = self.janela.native.Icon


@pytest.fixture
def webview(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Webview:
    falso = _Webview()
    sistema, desenho = types.ModuleType("System"), types.ModuleType("System.Drawing")
    sistema.Action = lambda acao: acao  # type: ignore[attr-defined]
    desenho.Icon = lambda caminho: ("ícone", caminho)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "webview", falso)
    monkeypatch.setitem(sys.modules, "System", sistema)
    monkeypatch.setitem(sys.modules, "System.Drawing", desenho)
    monkeypatch.setattr(app, "pasta_de_configuracao", lambda: tmp_path)
    monkeypatch.setattr(app, "_identidade_no_windows", lambda: None)
    monkeypatch.setattr(app._Sessao, "_abrir", lambda *_a, **_k: True)
    monkeypatch.setattr(app, "vault_valido", lambda _caminho: True)
    monkeypatch.setattr(app.Configuracao, "carregar", lambda _pasta: app.Configuracao(tmp_path))
    return falso


def test_a_janela_ja_aparece_com_o_icone_do_prometeu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, webview: _Webview
) -> None:
    icone = tmp_path / "favicon.ico"
    icone.write_bytes(b"ico")
    monkeypatch.setattr(app, "_ICONE", icone)
    monkeypatch.setattr(sys, "platform", "win32")
    assert app.main([]) == 0
    assert webview.ao_aparecer == ("ícone", str(icone))


@pytest.mark.parametrize("falta", ["arquivo", "evento"])
def test_sem_o_icone_a_janela_abre_mesmo_assim(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, webview: _Webview, falta: str
) -> None:
    icone = tmp_path / "favicon.ico"
    if falta == "evento":  # pywebview antigo
        icone.write_bytes(b"ico")
        webview.janela.events = types.SimpleNamespace(closed=_Evento())
        monkeypatch.setattr(webview, "start", lambda *_a, **_k: None)
    monkeypatch.setattr(app, "_ICONE", icone)
    monkeypatch.setattr(sys, "platform", "win32")
    assert app.main([]) == 0
    assert webview.ao_aparecer in (None, "python")
