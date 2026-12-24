"""Gera os ícones do Prometeu a partir de ``assets/icone-fonte.webp`` (o busto).

Uso, na raiz: ``python docs/brand/gerar_icones.py``. Usa o Pillow, que já vem com o
``pdfplumber`` (dependência do projeto). Determinístico: mesma fonte, mesmos arquivos.

Saídas:
- ``web/frontend/public/``: ``favicon.ico`` (16, 32, 48), ``icone-192.png``, ``icone-512.png`` e
  ``apple-touch-icon.png`` (180), copiados pelo Vite para a raiz da interface;
- ``apps/desktop/src-tauri/icons/``: ``32x32.png``, ``128x128.png``, ``128x128@2x.png``,
  ``icon.png`` (512) e ``icon.ico``;
- ``apps/ios/Prometeu/Assets.xcassets/``: o ícone do iPhone (1024) e o busto das telas de abertura.

Com ``--assistente <pasta>``, grava só as imagens das telas do instalador do Windows, em BMP (o
formato que o Inno Setup aceita em qualquer versão 6). ``apps/windows/montar.ps1`` chama assim; elas
não ficam no repositório.

Com ``--linux <pasta>``, grava só os ícones do menu do Linux, um PNG por tamanho, na estrutura do
tema ``hicolor``. ``apps/linux/montar.sh`` chama assim; eles também não ficam no repositório.

O fundo é transparente: nenhum quadrado atrás do busto. Até ``FIO_ATE`` px, o rosto clareia, os
olhos crescem e a silhueta ganha um fio cinza: sem ele, o cabelo branco some em fundo branco e o
queixo preto some na barra de tarefas escura do Windows. Só o ``apple-touch-icon`` e o ícone do
iPhone têm fundo (preto): o iOS não aceita transparência.
"""

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

RAIZ = Path(__file__).resolve().parents[2]
FONTE = RAIZ / "docs" / "brand" / "assets" / "icone-fonte.webp"
WEB = RAIZ / "web" / "frontend" / "public"
DESKTOP = RAIZ / "apps" / "desktop" / "src-tauri" / "icons"
IPHONE = RAIZ / "apps" / "ios" / "Prometeu" / "Assets.xcassets"
BRASA = (236, 32, 36)  # #ec2024, o vermelho da marca
FIO = (120, 120, 122)  # cinza que aparece tanto no branco quanto no preto
FIO_ATE = 48  # px; acima disso o desenho se sustenta sozinho
NOME = RAIZ / "docs" / "brand" / "fonte" / "prometeu-nome.png"
# Medidas do Inno Setup para cada escala do Windows, de 100% a 250%.
PEQUENAS = ((55, 55), (64, 68), (83, 80), (92, 97), (110, 106), (119, 123), (138, 140))
LATERAIS = ((164, 314), (192, 386), (246, 459), (273, 556), (328, 604), (355, 700), (410, 797))
LINUX = (16, 24, 32, 48, 64, 128, 256, 512)
LINUX_ID = "io.github.resende_g.Prometeu"  # o nome do atalho em apps/linux
_AMPLIACAO = 4  # o fio é desenhado maior e reduzido no fim, para ficar liso


def reforcar(base: Image.Image) -> Image.Image:
    """Versão para tamanho pequeno: rosto mais claro e olhos maiores, para não sumirem na redução."""
    vermelho, verde, _ = base.convert("RGB").split()
    olhos = ImageChops.subtract(vermelho, verde).point(lambda v: 255 if v > 60 else 0)
    olhos = olhos.filter(ImageFilter.GaussianBlur(9)).point(lambda v: min(255, v * 4))
    # O verde é o canal neutro da pedra: usá-lo como cinza apaga o vermelho original dos olhos.
    cinza = verde.point(lambda v: round(255 * (v / 255) ** 0.78))
    clara = Image.merge("RGB", (cinza, cinza, cinza))
    clara.paste(BRASA, (0, 0), olhos)
    clara.putalpha(base.getchannel("A"))
    return clara


def com_fio(base: Image.Image, lado: int) -> Image.Image:
    """O busto reforçado, com um fio cinza em volta da silhueta."""
    grande = lado * _AMPLIACAO
    fio = max(2, round(grande * 0.02))
    menor = grande - 2 * fio
    tela = Image.new("RGBA", (grande, grande))
    tela.paste(reforcar(base).resize((menor, menor), Image.Resampling.LANCZOS), (fio, fio))
    contorno = tela.getchannel("A").filter(ImageFilter.MaxFilter(2 * fio + 1))
    contorno = contorno.filter(ImageFilter.GaussianBlur(fio / 3))
    saida = Image.new("RGBA", tela.size, (*FIO, 0))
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


def assistente(base: Image.Image, pasta: Path) -> None:
    """Telas do instalador: o busto no canto (fundo branco) e o painel preto da última página."""
    pasta.mkdir(parents=True, exist_ok=True)
    for largura, altura in PEQUENAS:
        lado = min(largura, altura)
        tela = Image.new("RGBA", (largura, altura), (255, 255, 255, 255))
        tela.alpha_composite(com_fio(base, lado), ((largura - lado) // 2, (altura - lado) // 2))
        tela.convert("RGB").save(pasta / f"pequena-{largura}.bmp")
    nome = Image.open(NOME).convert("RGBA")
    for largura, altura in LATERAIS:
        tela = Image.new("RGBA", (largura, altura), (0, 0, 0, 255))
        lado = round(largura * 0.86)
        topo = round(altura * 0.24)
        busto = base.resize((lado, lado), Image.Resampling.LANCZOS)
        tela.alpha_composite(busto, ((largura - lado) // 2, topo))
        faixa = round(largura * 0.72)
        letra = nome.resize(
            (faixa, round(faixa * nome.height / nome.width)), Image.Resampling.LANCZOS
        )
        tela.alpha_composite(letra, ((largura - faixa) // 2, topo + lado + round(altura * 0.05)))
        tela.convert("RGB").save(pasta / f"lateral-{largura}.bmp")


def linux(base: Image.Image, pasta: Path) -> None:
    for lado in LINUX:
        salvar(icone(base, lado), pasta / f"{lado}x{lado}" / "apps" / f"{LINUX_ID}.png")


def com_fundo(base: Image.Image, lado: int) -> Image.Image:
    """O busto sobre preto, para o iOS."""
    tela = Image.new("RGBA", (lado, lado), (0, 0, 0, 255))
    tela.alpha_composite(icone(base, lado))
    return tela.convert("RGB")


def main() -> None:
    base = Image.open(FONTE).convert("RGBA")
    if len(sys.argv) == 3 and sys.argv[1] == "--assistente":
        assistente(base, Path(sys.argv[2]))
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--linux":
        linux(base, Path(sys.argv[2]))
        return
    for lado in (192, 512):
        salvar(icone(base, lado), WEB / f"icone-{lado}.png")
    salvar(com_fundo(base, 180), WEB / "apple-touch-icon.png")
    salvar(com_fundo(base, 1024), IPHONE / "AppIcon.appiconset" / "icone-1024.png")
    salvar(icone(base, 504), IPHONE / "Busto.imageset" / "busto.png")
    salvar_ico(base, WEB / "favicon.ico", (16, 32, 48))
    for nome, lado in (("32x32.png", 32), ("128x128.png", 128), ("128x128@2x.png", 256)):
        salvar(icone(base, lado), DESKTOP / nome)
    salvar(icone(base, 512), DESKTOP / "icon.png")
    salvar_ico(base, DESKTOP / "icon.ico", (16, 24, 32, 48, 64, 128, 256))


if __name__ == "__main__":
    main()
