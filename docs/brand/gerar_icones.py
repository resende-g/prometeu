"""Gera os ícones do Prometeu a partir de ``assets/icone-fonte.webp`` (imagem do Gabriel).

Uso, na raiz: ``python docs/brand/gerar_icones.py``. Usa o Pillow, que já vem com o
``pdfplumber`` (dependência do projeto). Determinístico: mesma fonte, mesmos arquivos.

Saídas:
- ``web/frontend/public/``: ``favicon.ico`` (16, 32, 48), ``icone-192.png``, ``icone-512.png`` e
  ``apple-touch-icon.png`` (180), copiados pelo Vite para a raiz da interface;
- ``apps/desktop/src-tauri/icons/``: ``32x32.png``, ``128x128.png``, ``128x128@2x.png``,
  ``icon.png`` (512) e ``icon.ico``.

O fundo é transparente: nenhum quadrado atrás do busto. Até ``FIO_ATE`` px, a silhueta ganha um
fio claro, porque o busto é escuro e sumiria na barra de tarefas escura do Windows. Só o
``apple-touch-icon`` tem fundo (osso): o iOS pinta de preto o que for transparente.
"""

from pathlib import Path

from PIL import Image, ImageFilter

RAIZ = Path(__file__).resolve().parents[2]
FONTE = RAIZ / "docs" / "brand" / "assets" / "icone-fonte.webp"
WEB = RAIZ / "web" / "frontend" / "public"
DESKTOP = RAIZ / "apps" / "desktop" / "src-tauri" / "icons"
OSSO = (235, 213, 179)  # #ebd5b3, cor principal da marca
TOPO = 68  # px da fonte acima da cabeça que ficam de fora
FIO_ATE = 48  # px; acima disso o desenho se sustenta sozinho
_AMPLIACAO = 4  # o fio é desenhado maior e reduzido no fim, para ficar liso


def quadrado(imagem: Image.Image) -> Image.Image:
    """Quadrado da largura inteira (nenhuma ponta do cabelo cortada), com o fundo da fonte."""
    lado = imagem.width
    return imagem.convert("RGBA").crop((0, TOPO, lado, TOPO + lado))


def com_fio(base: Image.Image, lado: int) -> Image.Image:
    """A silhueta com um fio de osso em volta, encostada embaixo e à direita, como na fonte."""
    grande = lado * _AMPLIACAO
    fio = max(2, round(grande * 0.03))
    menor = grande - 2 * fio
    tela = Image.new("RGBA", (grande, grande))
    tela.paste(base.resize((menor, menor), Image.Resampling.LANCZOS), (2 * fio, 2 * fio))
    contorno = tela.getchannel("A").filter(ImageFilter.MaxFilter(fio | 1))
    contorno = contorno.filter(ImageFilter.GaussianBlur(fio / 3)).point(lambda v: v * 7 // 10)
    saida = Image.new("RGBA", tela.size, (*OSSO, 0))
    saida.putalpha(contorno)
    saida.alpha_composite(tela)
    return saida.resize((lado, lado), Image.Resampling.LANCZOS)


def icone(base: Image.Image, lado: int) -> Image.Image:
    if lado <= FIO_ATE:
        return com_fio(base, lado)
    return base.resize((lado, lado), Image.Resampling.LANCZOS)


def salvar(imagem: Image.Image, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    imagem.save(destino, optimize=True)


def salvar_ico(base: Image.Image, destino: Path, lados: tuple[int, ...]) -> None:
    imagens = [icone(base, lado) for lado in lados]
    imagens[-1].save(destino, sizes=[(n, n) for n in lados], append_images=imagens[:-1])


def main() -> None:
    base = quadrado(Image.open(FONTE))
    for lado in (192, 512):
        salvar(icone(base, lado), WEB / f"icone-{lado}.png")
    ios = Image.new("RGBA", (180, 180), (*OSSO, 255))
    ios.alpha_composite(icone(base, 180))
    salvar(ios.convert("RGB"), WEB / "apple-touch-icon.png")
    salvar_ico(base, WEB / "favicon.ico", (16, 32, 48))
    for nome, lado in (("32x32.png", 32), ("128x128.png", 128), ("128x128@2x.png", 256)):
        salvar(icone(base, lado), DESKTOP / nome)
    salvar(icone(base, 512), DESKTOP / "icon.png")
    salvar_ico(base, DESKTOP / "icon.ico", (16, 24, 32, 48, 64, 128, 256))


if __name__ == "__main__":
    main()
