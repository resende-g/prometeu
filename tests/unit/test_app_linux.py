"""Motor da janela por sistema: GTK fixo no Linux, nada muda no Windows (PRO-4)."""

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from prometeu import app


class _WebViewException(Exception):
    pass


class _Evento(list[Any]):
    def __iadd__(self, chamada: Any) -> "_Evento":  # type: ignore[override,misc]
        self.append(chamada)
        return self


class _Webview(types.ModuleType):
    """O bastante do pywebview para ``main``: guarda como a janela foi aberta."""

    WebViewException = _WebViewException

    def __init__(self, falha: Exception | None = None) -> None:
        super().__init__("webview")
        self.falha = falha
        self.abertura: dict[str, Any] = {}

    def create_window(self, *_args: Any, **_nomeados: Any) -> Any:
        return types.SimpleNamespace(events=types.SimpleNamespace(closed=_Evento()))

    def start(self, _funcao: Any, _args: Any, **nomeados: Any) -> None:
        self.abertura = nomeados
        if self.falha is not None:
            raise self.falha


def _abrir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, plataforma: str, falha: Exception | None = None
) -> tuple[_Webview, int]:
    webview = _Webview(falha)
    monkeypatch.setitem(sys.modules, "webview", webview)
    monkeypatch.setattr(app, "pasta_de_configuracao", lambda: tmp_path)
    monkeypatch.setattr(app, "_identidade_no_windows", lambda: None)
    monkeypatch.setattr(sys, "platform", plataforma)
    return webview, app.main([])


def test_no_linux_o_motor_e_fixo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("KDE_FULL_SESSION", "true")  # sozinho, faria o pywebview preferir o Qt
    webview, codigo = _abrir(monkeypatch, tmp_path, "linux")
    assert codigo == 0
    assert webview.abertura == {"private_mode": True, "gui": "gtk"}


def test_no_windows_nada_muda_na_abertura(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    webview, codigo = _abrir(monkeypatch, tmp_path, "win32")
    assert codigo == 0
    assert webview.abertura == {"private_mode": True}


def test_sem_o_motor_explica_o_que_instalar_e_sai_com_1(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    falha = _WebViewException("You must have either QT or GTK")
    _, codigo = _abrir(monkeypatch, tmp_path, "linux", falha)
    assert codigo == 1
    erro = capsys.readouterr().err
    assert "gir1.2-webkit2-4.1" in erro and "gir1.2-gtk-3.0" in erro
    assert "prometeu graph serve" in erro


def test_no_windows_a_falha_do_motor_continua_aparecendo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(_WebViewException):
        _abrir(monkeypatch, tmp_path, "win32", _WebViewException("pythonnet"))
