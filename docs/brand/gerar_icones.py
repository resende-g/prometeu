"""Gera os ícones do Prometeu a partir de ``assets/icone-fonte.webp`` (imagem do Gabriel).

Uso, na raiz: ``python docs/brand/gerar_icones.py``. Usa o Pillow, que já vem com o
``pdfplumber`` (dependência do projeto). Determinístico: mesma fonte, mesmos arquivos.

Saídas:
- ``web/frontend/public/``: ``favicon.ico`` (16, 32, 48), ``icone-192.png``, ``icone-512.png`` e
  ``apple-touch-icon.png`` (180), copiados pelo Vite para a raiz da interface;
- ``apps/desktop/src-tauri/icons/``: ``32x32.png``, ``128x128.png``, ``128x128@2x.png``,
  ``icon.png`` (512) e ``icon.ico``.
"""

from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parents[2]
FONTE = RAIZ / "docs" / "brand" / "assets" / "icone-fonte.webp"
WEB = RAIZ / "web" / "frontend" / "public"
DESKTOP = RAIZ / "apps" / "desktop" / "src-tauri" / "icons"


def quadrado(imagem: Image.Image) -> Image.Image:
    """Recorte quadrado do lado menor, centrado na horizontal e colado no topo (as chamas)."""
    largura, altura = imagem.size
    lado = min(largura, altura)
    esquerda = (largura - lado) // 2
    return imagem.crop((esquerda, 0, esquerda + lado, lado)).convert("RGBA")


def salvar(base: Image.Image, destino: Path, lado: int) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    base.resize((lado, lado), Image.Resampling.LANCZOS).save(destino, optimize=True)


def main() -> None:
    base = quadrado(Image.open(FONTE))
    salvar(base, WEB / "icone-192.png", 192)
    salvar(base, WEB / "icone-512.png", 512)
    salvar(base, WEB / "apple-touch-icon.png", 180)
    base.resize((256, 256), Image.Resampling.LANCZOS).save(
        WEB / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)]
    )
    for nome, lado in (("32x32.png", 32), ("128x128.png", 128), ("128x128@2x.png", 256)):
        salvar(base, DESKTOP / nome, lado)
    salvar(base, DESKTOP / "icon.png", 512)
    base.resize((256, 256), Image.Resampling.LANCZOS).save(
        DESKTOP / "icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    )


if __name__ == "__main__":
    main()
