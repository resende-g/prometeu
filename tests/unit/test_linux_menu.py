"""Menu do sistema no Linux: atalho, ficha do aplicativo, ícones e a janela que os usa."""

import configparser
import shlex
import subprocess
import sys
import types
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image

from prometeu import app

RAIZ = Path(__file__).resolve().parents[2]
LINUX = RAIZ / "apps" / "linux"
ID = app.APP_ID_LINUX


def _atalho() -> configparser.ConfigParser:
    leitor = configparser.ConfigParser(interpolation=None)
    leitor.optionxform = str  # type: ignore[assignment,method-assign]
    leitor.read(LINUX / f"{ID}.desktop", "utf-8")
    return leitor


def _ficha() -> ET.Element:
    return ET.parse(LINUX / f"{ID}.metainfo.xml").getroot()


def test_atalho_metainfo_e_janela_usam_o_mesmo_identificador(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entrada = _atalho()["Desktop Entry"]
    assert (entrada["Icon"], entrada["StartupWMClass"]) == (ID, ID)
    ficha = _ficha()
    assert ficha.findtext("id") == ID
    assert ficha.findtext("launchable[@type='desktop-id']") == f"{ID}.desktop"

    ditos: dict[str, str] = {}
    versoes: dict[str, str] = {}
    gi = types.ModuleType("gi")
    gi.require_version = versoes.__setitem__  # type: ignore[attr-defined]
    repositorio = types.ModuleType("gi.repository")
    repositorio.GLib = types.SimpleNamespace(  # type: ignore[attr-defined]
        set_prgname=lambda nome: ditos.update(programa=nome)
    )
    repositorio.Gdk = types.SimpleNamespace(  # type: ignore[attr-defined]
        set_program_class=lambda nome: ditos.update(classe=nome)
    )
    repositorio.Gtk = types.SimpleNamespace(  # type: ignore[attr-defined]
        Window=types.SimpleNamespace(set_default_icon_name=lambda nome: ditos.update(icone=nome))
    )
    monkeypatch.setitem(sys.modules, "gi", gi)
    monkeypatch.setitem(sys.modules, "gi.repository", repositorio)
    monkeypatch.setattr(sys, "platform", "linux")
    app._identidade_no_linux()
    assert ditos == {"programa": ID, "classe": ID, "icone": ID}
    assert versoes == {"Gdk": "3.0", "Gtk": "3.0"}


def test_sem_o_gtk_a_janela_ainda_explica_o_que_falta(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "gi", None)  # o import falha, como sem o PyGObject
    monkeypatch.setattr(sys, "platform", "linux")
    app._identidade_no_linux()


def test_o_atalho_so_aponta_para_o_que_o_pacote_instala() -> None:
    atalho = _atalho()
    entrada = atalho["Desktop Entry"]
    assert entrada["Actions"] == "trocar-vault;"
    abrir = shlex.split(entrada["Exec"])
    trocar = shlex.split(atalho["Desktop Action trocar-vault"]["Exec"])
    assert abrir == ["/opt/prometeu/python/bin/python3", "-I", "-m", "prometeu.app"]
    assert trocar == [*abrir, "--escolher-vault"]
    assert entrada["TryExec"] == abrir[0]
    # Abre na pasta do aplicativo, como o atalho do Windows.
    assert entrada["Path"] == "/opt/prometeu"


def test_icones_saem_da_arte_da_marca_com_fundo_transparente(tmp_path: Path) -> None:
    subprocess.run(
        [sys.executable, str(RAIZ / "docs/brand/gerar_icones.py"), "--linux", str(tmp_path)],
        check=True,
    )
    lados = set()
    for arquivo in tmp_path.rglob("*.*"):
        lado = int(arquivo.parent.parent.name.split("x")[0])
        assert arquivo == tmp_path / f"{lado}x{lado}" / "apps" / f"{ID}.png"
        with Image.open(arquivo) as imagem:
            assert imagem.size == (lado, lado)
            assert imagem.convert("RGBA").getpixel((0, 0))[3] == 0  # type: ignore[index]
        lados.add(lado)
    assert lados == {16, 24, 32, 48, 64, 128, 256, 512}
    desktop = RAIZ / "apps" / "desktop" / "src-tauri" / "icons" / "icon.png"
    with (
        Image.open(tmp_path / "512x512" / "apps" / f"{ID}.png") as nova,
        Image.open(desktop) as atual,
    ):
        assert nova.convert("RGBA").tobytes() == atual.convert("RGBA").tobytes()
