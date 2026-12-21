"""Gera os ativos em bitmap do Prometeu a partir da arte-mestra.

A arte-mestra (`docs/brand/fonte/prometeu-arte.png`, 1536 × 1024) foi fornecida pelo
mantenedor em 2026-12-21 e define a identidade visual: retrato sobre chapa de aço escovado,
cabelo em chamas cor de osso, chama vermelha e o logotipo PRO/ME/TEU em grafite escorrido.

Uso, na raiz do repositório (Pillow já vem como dependência do pdfplumber):
    python docs/brand/gerar_ativos_raster.py

Saída:
- docs/brand/assets/prometeu-capa.jpg: a arte inteira, para o topo do README;
- docs/brand/assets/prometeu-retrato.jpg: só o retrato na chapa de aço;
- docs/brand/assets/prometeu-logotipo.png: o logotipo cor de osso sobre fundo transparente;
- versões menores do retrato e do logotipo para a interface web e o desktop;
- apps/desktop/src-tauri/icons/icon.png: ícone do app desktop (a cabeça em chamas, 512 × 512).

Não edite as saídas à mão: mude este script ou a arte-mestra e gere de novo.
"""

from __future__ import annotations

import pathlib

from PIL import Image, ImageDraw

RAIZ = pathlib.Path(__file__).resolve().parents[2]
FONTE = RAIZ / "docs/brand/fonte/prometeu-arte.png"
SAIDA = RAIZ / "docs/brand/assets"
COPIAS = [RAIZ / "web/frontend/src/assets", RAIZ / "apps/desktop/src/assets"]
ICONE_DESKTOP = RAIZ / "apps/desktop/src-tauri/icons/icon.png"

# Osso (DESIGN_TOKENS.md §1): a cor do logotipo na arte.
OSSO = (0xEB, 0xD5, 0xB3)

# Regiões da arte-mestra, medidas nela (x0, y0, x1, y1).
RETRATO = (90, 0, 975, 940)
LOGOTIPO = (965, 55, 1465, 972)
ICONE = (130, 0, 930, 800)  # quadrado com a cabeça em chamas e a chama vermelha

# Luminância abaixo de PRETO vira transparente; acima de CHEIO, opaca. Entre os dois, rampa:
# preserva as rachaduras e o spray das bordas sem halo escuro.
PRETO, CHEIO = 48, 150


def jpeg(img: Image.Image, destino: pathlib.Path, qualidade: int) -> None:
    img.convert("RGB").save(destino, "JPEG", quality=qualidade, optimize=True, progressive=True)


def logotipo(arte: Image.Image) -> Image.Image:
    recorte = arte.crop(LOGOTIPO)
    luz = recorte.convert("L")
    rampa = [0 if v <= PRETO else 255 if v >= CHEIO else (v - PRETO) * 255 // (CHEIO - PRETO)
             for v in range(256)]  # fmt: skip
    alfa = luz.point(rampa)
    saida = Image.new("RGBA", recorte.size, (*OSSO, 0))
    saida.putalpha(alfa)
    caixa = alfa.getbbox()
    return saida.crop(caixa) if caixa else saida


def icone(arte: Image.Image, lado: int = 512) -> Image.Image:
    """A cabeça em chamas num quadrado de cantos arredondados (RGBA, como o Tauri exige)."""
    img = arte.crop(ICONE).resize((lado, lado), Image.LANCZOS).convert("RGBA")
    grande = lado * 4  # máscara em 4× e reduzida: borda suave sem serrilhado
    mascara = Image.new("L", (grande, grande), 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, grande - 1, grande - 1), grande // 6, fill=255)
    img.putalpha(mascara.resize((lado, lado), Image.LANCZOS))
    return img


def main() -> None:
    arte = Image.open(FONTE).convert("RGB")
    SAIDA.mkdir(parents=True, exist_ok=True)

    jpeg(arte, SAIDA / "prometeu-capa.jpg", 86)

    retrato = arte.crop(RETRATO)
    retrato = retrato.resize((640, round(640 * retrato.height / retrato.width)), Image.LANCZOS)
    jpeg(retrato, SAIDA / "prometeu-retrato.jpg", 84)

    logo = logotipo(arte)
    logo = logo.resize((round(logo.width * 600 / logo.height), 600), Image.LANCZOS)
    logo.save(SAIDA / "prometeu-logotipo.png", optimize=True)

    # Nas interfaces o logotipo aparece com até ~100 px de altura e o retrato com até ~320 px
    # de largura: o dobro disso cobre telas de alta densidade sem pesar no pacote.
    logo_ui = logo.resize((round(logo.width * 200 / logo.height), 200), Image.LANCZOS)
    retrato_ui = retrato.resize((480, round(480 * retrato.height / retrato.width)), Image.LANCZOS)
    for pasta in COPIAS:
        pasta.mkdir(parents=True, exist_ok=True)
        logo_ui.save(pasta / "prometeu-logotipo.png", optimize=True)
        jpeg(retrato_ui, pasta / "prometeu-retrato.jpg", 82)

    icone(arte).save(ICONE_DESKTOP, optimize=True)

    gerados = sorted(p.name for p in SAIDA.iterdir() if p.suffix in {".jpg", ".png"})
    print("ok:", ", ".join(gerados))


if __name__ == "__main__":
    main()
