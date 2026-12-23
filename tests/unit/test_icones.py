"""Ícones gerados por ``docs/brand/gerar_icones.py``: fundo transparente, sem quadrado."""

from pathlib import Path

import pytest
from PIL import Image

_RAIZ = Path(__file__).resolve().parents[2]
_WEB = _RAIZ / "web" / "frontend" / "public"
_IPHONE = _RAIZ / "apps" / "ios" / "Prometeu" / "Assets.xcassets"
_DESKTOP = _RAIZ / "apps" / "desktop" / "src-tauri" / "icons"


def _canto_vazio(imagem: Image.Image) -> bool:
    """Os cantos de cima (fora do busto) são transparentes."""
    rgba = imagem.convert("RGBA")
    return all(rgba.getpixel((x, 0))[3] == 0 for x in (0, rgba.width - 1))  # type: ignore[index]


@pytest.mark.parametrize(
    "caminho",
    [
        _WEB / "icone-192.png",
        _WEB / "icone-512.png",
        *(_DESKTOP / n for n in ("32x32.png", "128x128.png", "128x128@2x.png", "icon.png")),
    ],
    ids=lambda p: p.name,
)
def test_png_tem_fundo_transparente(caminho: Path) -> None:
    with Image.open(caminho) as imagem:
        assert _canto_vazio(imagem)


@pytest.mark.parametrize(
    ("caminho", "lados"),
    [
        (_WEB / "favicon.ico", {16, 32, 48}),
        (_DESKTOP / "icon.ico", {16, 24, 32, 48, 64, 128, 256}),
    ],
    ids=["favicon.ico", "icon.ico"],
)
def test_ico_tem_todos_os_tamanhos_com_fundo_transparente(caminho: Path, lados: set[int]) -> None:
    for lado in lados:
        with Image.open(caminho) as imagem:
            assert {largura for largura, _ in imagem.info["sizes"]} == lados
            imagem.size = (lado, lado)  # type: ignore[misc]
            imagem.load()
            assert imagem.size == (lado, lado)
            assert _canto_vazio(imagem)


@pytest.mark.parametrize(
    ("caminho", "lado"),
    [
        (_WEB / "apple-touch-icon.png", 180),
        (_IPHONE / "AppIcon.appiconset" / "icone-1024.png", 1024),
    ],
    ids=lambda v: v.name if isinstance(v, Path) else str(v),
)
def test_icone_do_iphone_nao_tem_transparencia(caminho: Path, lado: int) -> None:
    with Image.open(caminho) as imagem:
        assert (imagem.size, imagem.mode) == ((lado, lado), "RGB")
