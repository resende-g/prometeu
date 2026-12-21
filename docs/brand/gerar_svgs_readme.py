"""Gera os SVGs da marca a partir de código: o diagrama da arquitetura e a marca (a chama).

A identidade vem da arte-mestra `docs/brand/fonte/prometeu-arte.png` (retrato sobre chapa de aço
escovado, cabelo em chamas cor de osso, chama vermelha, logotipo em grafite escorrido). A capa,
o retrato e o logotipo em bitmap saem de `gerar_ativos_raster.py`; este script desenha só o que
precisa ser vetor. Cores: docs/brand/DESIGN_TOKENS.md.

Uso, na raiz do repositório:
    python docs/brand/gerar_svgs_readme.py

Saída, em docs/brand/assets/: readme-arquitetura.svg (diagrama) e prometeu-marca.svg (a chama
vermelha sobre a chapa de aço, para ícone e favicon), copiada para
web/frontend/public/favicon.svg.
Só biblioteca padrão, sem rede e sem fonte externa: títulos são desenhados em blocos com
escorridos de tinta e o texto corrido usa as fontes do sistema. A saída é determinística (rodar
duas vezes dá os mesmos bytes) e sai em UTF-8 com fim de linha LF em qualquer sistema.
"""

from __future__ import annotations

import math
import pathlib
import re
from xml.sax.saxutils import escape

RAIZ = pathlib.Path(__file__).resolve().parents[2]
SAIDA = RAIZ / "docs/brand/assets"

# Tokens (DESIGN_TOKENS.md §1), medidos na arte-mestra.
TINTA = "#000000"  # fundo: o preto da moldura
CARVAO = "#121110"  # superfícies e cartões
ACO_ESCURO = "#5F5A54"  # aço na sombra; contornos e setas (só gráfico)
ACO = "#8A837B"  # aço escovado, tom médio
ACO_CLARO = "#B5AEA6"  # aço na luz; texto de apoio
OSSO = "#EBD5B3"  # logotipo, títulos e texto principal
OSSO_CLARO = "#F6EAD5"  # brilho do cabelo em chamas
BRASA = "#EC2024"  # a chama vermelha: sinal, estado ativo, nós do grafo
BRASA_ESCURA = "#9C1015"  # profundidade da chama e arestas

MONO = "ui-monospace,'Cascadia Mono','SF Mono',Menlo,Consolas,'Liberation Mono',monospace"
SANS = "system-ui,-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif"

Ponto = tuple[float, float]


def num(v: float) -> str:
    """Número curto e estável: até duas casas, sem zeros à direita."""
    texto = f"{round(v, 2):.2f}".rstrip("0").rstrip(".")
    return "0" if texto == "-0" else texto


def pontos(pts: list[Ponto]) -> str:
    return " ".join(f"{num(x)},{num(y)}" for x, y in pts)


def poligono(pts: list[Ponto], fill: str, extra: str = "") -> str:
    sep = " " if extra else ""
    return f"<polygon points='{pontos(pts)}' fill='{fill}'{sep}{extra}/>"


# --------------------------------------------------------------------------- blocos


def caminho_blocos(linhas: list[str], char: str, bloco: float, x0: float, y0: float) -> str:
    """Um <path d> com um retângulo por sequência horizontal do caractere."""
    d = []
    for y, linha in enumerate(linhas):
        for m in re.finditer(re.escape(char) + "+", linha):
            w = (m.end() - m.start()) * bloco
            d.append(
                f"M{num(x0 + m.start() * bloco)} {num(y0 + y * bloco)}"
                f"h{num(w)}v{num(bloco)}h-{num(w)}z"
            )
    return "".join(d)


FONTE = {
    "A": ".###.|#...#|#...#|#####|#...#|#...#|#...#",
    "B": "####.|#...#|#...#|####.|#...#|#...#|####.",
    "C": ".###.|#...#|#....|#....|#....|#...#|.###.",
    "D": "####.|#...#|#...#|#...#|#...#|#...#|####.",
    "E": "#####|#....|#....|####.|#....|#....|#####",
    "F": "#####|#....|#....|####.|#....|#....|#....",
    "G": ".###.|#...#|#....|#.###|#...#|#...#|.###.",
    "H": "#...#|#...#|#...#|#####|#...#|#...#|#...#",
    "I": "#####|..#..|..#..|..#..|..#..|..#..|#####",
    "K": "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#",
    "L": "#....|#....|#....|#....|#....|#....|#####",
    "M": "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#",
    "N": "#...#|##..#|#.#.#|#..##|#...#|#...#|#...#",
    "O": ".###.|#...#|#...#|#...#|#...#|#...#|.###.",
    "P": "####.|#...#|#...#|####.|#....|#....|#....",
    "R": "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
    "S": ".####|#....|#....|.###.|....#|....#|####.",
    "T": "#####|..#..|..#..|..#..|..#..|..#..|..#..",
    "U": "#...#|#...#|#...#|#...#|#...#|#...#|.###.",
    "V": "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..",
    "W": "#...#|#...#|#...#|#.#.#|#.#.#|##.##|#...#",
    "Q": ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#",
    "Y": "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..",
    "·": ".....|.....|.....|..#..|.....|.....|.....",
    " ": ".....|.....|.....|.....|.....|.....|.....",
}

# Diacríticos como blocos próprios, acima (3 linhas: 2 do sinal + 1 de folga) ou abaixo da letra.
# Em blocos o acento continua visível quando o GitHub reduz a imagem; num <text> pequeno ele
# vira 1 px e some no antialiasing (era o "SUA MAQUINA" do diagrama em telas estreitas).
SINAIS_ACIMA = {
    "agudo": ("...#.", "..#..", "....."),
    "grave": (".#...", "..#..", "....."),
    "circunflexo": ("..#..", ".#.#.", "....."),
    "til": (".##.#", "#..#.", "....."),
}
CEDILHA = ("..#..", ".##..")
VAZIO_ACIMA = (".....", ".....", ".....")
VAZIO_ABAIXO = (".....", ".....")
DIACRITICOS = {
    "Á": ("A", "agudo"),
    "À": ("A", "grave"),
    "Â": ("A", "circunflexo"),
    "Ã": ("A", "til"),
    "É": ("E", "agudo"),
    "Ê": ("E", "circunflexo"),
    "Í": ("I", "agudo"),
    "Ó": ("O", "agudo"),
    "Ô": ("O", "circunflexo"),
    "Õ": ("O", "til"),
    "Ú": ("U", "agudo"),
    "Ç": ("C", "cedilha"),
}


def glifo_completo(ch: str) -> list[str]:
    """As 12 linhas de um caractere: 3 acima (acento), 7 da letra, 2 abaixo (cedilha)."""
    base, sinal = DIACRITICOS.get(ch, (ch, ""))
    if base not in FONTE:
        raise ValueError(f"caractere sem glifo em blocos: {ch!r}")
    acima = SINAIS_ACIMA.get(sinal, VAZIO_ACIMA)
    abaixo = CEDILHA if sinal == "cedilha" else VAZIO_ABAIXO
    return [*acima, *FONTE[base].split("|"), *abaixo]


def texto_blocos(texto: str, x: float, y: float, bloco: float, cor: str) -> tuple[str, float]:
    """Desenha o texto em blocos 5 × 7, com acentos acima e cedilha abaixo. Devolve (svg, largura).

    `y` é o topo das maiúsculas; acentos ocupam até 3 blocos acima e a cedilha 2 abaixo.
    """
    linhas = [""] * 12
    for i, ch in enumerate(texto):
        glifo = glifo_completo(ch)
        sep = "." if i < len(texto) - 1 else ""
        for r in range(12):
            linhas[r] += glifo[r] + sep
    d = caminho_blocos(linhas, "#", bloco, x, y - 3 * bloco)
    return f"<path fill='{cor}' d='{d}'/>", len(linhas[0]) * bloco


def largura_blocos(texto: str, bloco: float) -> float:
    return (len(texto) * 6 - 1) * bloco


# --------------------------------------------------------------------------- escorridos


def _sorteio(semente: int):
    """Gerador congruencial fixo: a saída não depende da implementação de `random`."""
    estado = semente

    def proximo() -> float:
        nonlocal estado
        estado = (estado * 1103515245 + 12345) % 2**31
        return estado / 2**31

    return proximo


def escorridos(texto: str, x: float, y: float, bloco: float, cor: str, semente: int) -> str:
    """Pingos de tinta que escorrem do pé das letras, como no logotipo em grafite.

    Em cerca de um quarto das colunas, o bloco mais baixo solta um escorrido de 1 a 5 blocos,
    mais fino que o traço e terminado numa gota. A escolha é determinística (semente fixa).
    """
    linhas = [""] * 12
    for i, ch in enumerate(texto):
        glifo = glifo_completo(ch)
        sep = "." if i < len(texto) - 1 else ""
        for r in range(12):
            linhas[r] += glifo[r] + sep
    sorteio = _sorteio(semente)
    topo = y - 3 * bloco
    d = []
    for col in range(len(linhas[0])):
        fundo = max((r for r in range(12) if linhas[r][col] == "#"), default=None)
        if fundo is None or sorteio() > 0.24:
            continue
        comp = bloco * (1.2 + sorteio() * 4)
        largura = bloco * (0.5 + sorteio() * 0.25)
        cx = x + (col + 0.5) * bloco
        y0 = topo + (fundo + 1) * bloco
        r = largura * 0.62
        d.append(
            f"M{num(cx - largura / 2)} {num(y0 - 0.5)}h{num(largura)}v{num(comp)}"
            f"a{num(r)} {num(r)} 0 1 1 -{num(largura)} 0z"
        )
    return f"<path fill='{cor}' d='{''.join(d)}'/>" if d else ""


# --------------------------------------------------------------------------- aço e chama


def defs_aco(sufixo: str = "") -> str:
    """Gradiente e textura de aço escovado (riscos horizontais finos), como a chapa da arte."""
    return (
        f"<linearGradient id='aco{sufixo}' x1='0' y1='0' x2='1' y2='1'>"
        f"<stop offset='0' stop-color='{ACO_CLARO}'/><stop offset='.55' stop-color='{ACO}'/>"
        f"<stop offset='1' stop-color='{ACO_ESCURO}'/></linearGradient>"
        f"<filter id='escovado{sufixo}' x='0' y='0' width='100%' height='100%'>"
        "<feTurbulence type='fractalNoise' baseFrequency='.004 .85' numOctaves='2' seed='7'/>"
        "<feColorMatrix values='0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -2.2 1.25'/>"
        "<feComposite in2='SourceGraphic' operator='in'/></filter>"
    )


def chapa(x: float, y: float, w: float, h: float, rx: float, sufixo: str = "") -> str:
    """Retângulo de aço escovado: gradiente e, por cima, os riscos em tinta translúcida."""
    base = f"x='{num(x)}' y='{num(y)}' width='{num(w)}' height='{num(h)}' rx='{num(rx)}'"
    return (
        f"<rect {base} fill='url(#aco{sufixo})'/>"
        f"<rect {base} fill='{TINTA}' opacity='.38' filter='url(#escovado{sufixo})'/>"
    )


# Chama em coordenadas normalizadas: u em [-0,5; 0,5] (largura), v em [0; 1] (altura, 1 no topo).
# Três línguas, a do meio mais alta, como a chama vermelha da arte.
CHAMA = [
    ("M", [(0.0, 0.0)]),
    ("C", [(-0.40, 0.0), (-0.52, 0.28), (-0.30, 0.48)]),
    ("C", [(-0.22, 0.56), (-0.32, 0.66), (-0.22, 0.78)]),
    ("C", [(-0.12, 0.66), (-0.12, 0.60), (-0.05, 0.58)]),
    ("C", [(-0.10, 0.78), (0.06, 0.88), (0.02, 1.0)]),
    ("C", [(0.18, 0.86), (0.12, 0.72), (0.15, 0.63)]),
    ("C", [(0.21, 0.70), (0.27, 0.74), (0.31, 0.85)]),
    ("C", [(0.39, 0.66), (0.30, 0.56), (0.38, 0.44)]),
    ("C", [(0.52, 0.26), (0.40, 0.0), (0.0, 0.0)]),
]  # fmt: skip
NUCLEO = [
    ("M", [(0.0, 0.0)]),
    ("C", [(-0.22, 0.0), (-0.26, 0.18), (-0.12, 0.32)]),
    ("C", [(-0.06, 0.38), (-0.02, 0.44), (0.03, 0.56)]),
    ("C", [(0.08, 0.44), (0.20, 0.34), (0.20, 0.20)]),
    ("C", [(0.22, 0.06), (0.12, 0.0), (0.0, 0.0)]),
]  # fmt: skip


def caminho_chama(forma: list, cx: float, base: float, w: float, h: float) -> str:
    d = []
    for cmd, pts in forma:
        d.append(cmd + " ".join(f"{num(cx + u * w)} {num(base - v * h)}" for u, v in pts))
    return "".join(d) + "z"


def chama(cx: float, base: float, w: float, h: float) -> str:
    """A chama vermelha: corpo em brasa, núcleo escuro e um fio de luz cor de osso."""
    return (
        "<g class='chama'>"
        f"<path d='{caminho_chama(CHAMA, cx, base, w, h)}' fill='{BRASA}'/>"
        f"<path d='{caminho_chama(NUCLEO, cx, base, w * 0.9, h * 0.62)}' fill='{BRASA_ESCURA}'/>"
        f"<path d='{caminho_chama(NUCLEO, cx + w * 0.02, base, w * 0.34, h * 0.26)}' "
        f"fill='{OSSO_CLARO}' opacity='.85'/>"
        "</g>"
    )


CSS_CHAMA = (
    "@keyframes tremor{0%,100%{transform:scale(1,1)}25%{transform:scale(.96,1.05)}"
    "50%{transform:scale(1.03,.96)}75%{transform:scale(.98,1.03)}}"
    ".chama{transform-box:fill-box;transform-origin:50% 100%;"
    "animation:tremor 2.2s ease-in-out infinite}"
    "@media (prefers-reduced-motion:reduce){.chama{animation:none}}"
)


def gerar_marca() -> str:
    """A marca: a chama vermelha sobre a chapa de aço, rompendo a borda de cima como o cabelo
    da arte rompe a moldura. Serve de ícone e favicon."""
    lado = 240
    return "\n".join(
        [
            f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {lado} {lado}' width='{lado}' "
            f"height='{lado}' role='img' aria-labelledby='t d'>",
            "<title id='t'>Marca do Prometeu</title>",
            "<desc id='d'>Uma chama vermelha sobre uma chapa de aço escovado, num quadrado "
            "preto.</desc>",
            f"<defs>{defs_aco()}</defs>",
            f"<style>{CSS_CHAMA}</style>",
            f"<rect width='{lado}' height='{lado}' rx='36' fill='{TINTA}'/>",
            chapa(34, 62, 172, 146, 6),
            chama(120, 196, 128, 176),
            "</svg>",
        ]
    )

# --------------------------------------------------------------------------- arquitetura

ICONES = {
    # 12 × 12, desenhados sobre a chapa de aço. '#' brasa, '+' brasa escura, 'o' tinta.
    "entrada": [
        "..ooooooo...",
        "..o.....oo..",
        "..o.....ooo.",
        "..o.......o.",
        "..o.####..o.",
        "..o.......o.",
        "..o.#####.o.",
        "..o.......o.",
        "..o.###...o.",
        "..o.......o.",
        "..ooooooooo.",
        "............",
    ],
    "worker": [
        "oooooooooooo",
        "o.o.o..o.o.o",
        "o.o.o..o.o.o",
        "o.o.o..o.o.o",
        "o.o.####.o.o",
        "o.o.####.o.o",
        "o.o.####.o.o",
        "o.o.####.o.o",
        "o.o.o..o.o.o",
        "o.o.o..o.o.o",
        "o.o.o..o.o.o",
        "oooooooooooo",
    ],
    "markdown": [
        "............",
        "oooooooooooo",
        "o..........o",
        "o#...#..+..o",
        "o##.##..+..o",
        "o#.#.#..+..o",
        "o#...#.+++.o",
        "o#...#..+..o",
        "o..........o",
        "oooooooooooo",
        "............",
        "............",
    ],
    "mcp": [
        "...o....o...",
        "...o....o...",
        "..oooooooo..",
        "..o++++++o..",
        "..o+####+o..",
        "..o++++++o..",
        "...o++++o...",
        "....oooo....",
        ".....oo.....",
        ".....##.....",
        ".....##.....",
        ".....##.....",
    ],
    "web": [
        "oooooooooooo",
        "o#.+.+.....o",
        "oooooooooooo",
        "o..........o",
        "o..#....#..o",
        "o...+..+...o",
        "o....##....o",
        "o...+..+...o",
        "o..#....#..o",
        "o..........o",
        "oooooooooooo",
        "............",
    ],
}


def grafo_icone() -> list[str]:
    """Ícone do grafo: nós 2 × 2 em brasa e arestas em brasa escura."""
    grade = [["."] * 12 for _ in range(12)]
    nos = {"a": (5, 0), "b": (0, 4), "c": (10, 3), "d": (2, 10), "e": (9, 9)}
    for u, v in ("ab", "ac", "bd", "ce", "de", "ae"):
        x0, y0 = (n + 0.5 for n in nos[u])
        x1, y1 = (n + 0.5 for n in nos[v])
        passos = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
        for i in range(passos + 1):
            t = i / passos
            grade[round(y0 + (y1 - y0) * t)][round(x0 + (x1 - x0) * t)] = "+"
    for x, y in nos.values():
        for dy in (0, 1):
            for dx in (0, 1):
                grade[y + dy][x + dx] = "#"
    return ["".join(r) for r in grade]


ICONES["grafo"] = grafo_icone()


def icone(nome: str, x: float, y: float, bloco: float) -> str:
    out = []
    for ch, cor in (("o", TINTA), ("+", BRASA_ESCURA), ("#", BRASA)):
        d = caminho_blocos(ICONES[nome], ch, bloco, x, y)
        if d:
            out.append(f"<path fill='{cor}' d='{d}'/>")
    return "".join(out)


ESTADOS = {
    # estado → desenho do marcador; o selo também traz o estado escrito,
    # para que a cor nunca seja o único sinal.
    "feito": "cheio",
    "andamento": "meio",
    "planejado": "vazio",
}


def selo(x: float, y: float, texto: str, estado: str) -> str:
    w = 26 + len(texto) * 7.3
    p = [
        f"<rect x='{num(x)}' y='{num(y)}' width='{num(w)}' height='22' rx='11' fill='{TINTA}' "
        f"stroke='{ACO_ESCURO}'/>"
    ]
    cx, cy = x + 12, y + 11
    marcador = ESTADOS[estado]
    if marcador == "cheio":
        p.append(f"<circle cx='{num(cx)}' cy='{num(cy)}' r='4.5' fill='{BRASA}'/>")
    elif marcador == "meio":
        p.append(
            f"<circle cx='{num(cx)}' cy='{num(cy)}' r='4.5' fill='none' stroke='{BRASA}' "
            "stroke-width='1.4'/>"
        )
        p.append(
            f"<path d='M{num(cx)} {num(cy - 4.5)}A4.5 4.5 0 0 0 {num(cx)} {num(cy + 4.5)}z' "
            f"fill='{BRASA}'/>"
        )
    else:
        p.append(
            f"<circle cx='{num(cx)}' cy='{num(cy)}' r='4.5' fill='none' stroke='{ACO_CLARO}' "
            "stroke-width='1.4' stroke-dasharray='2 1.6'/>"
        )
    p.append(
        f"<text x='{num(x + 22)}' y='{num(y + 15)}' font-family=\"{MONO}\" font-size='12' "
        f"fill='{OSSO}'>{escape(texto)}</text>"
    )
    return "".join(p)


FAIXA = 44  # altura da faixa de aço no topo de cada cartão


def cartao(
    x: float,
    y: float,
    w: float,
    h: float,
    nome_icone: str,
    titulo: str,
    rotulo: str,
    linhas: list[str],
    estado: tuple[str, str],
) -> str:
    """Cartão em carvão com uma faixa de aço escovado no topo (ícone e título em tinta)."""
    planejado = estado[1] == "planejado"
    borda = (
        f"stroke='{ACO}' stroke-opacity='.6' stroke-dasharray='6 5'"
        if planejado
        else f"stroke='{ACO_ESCURO}'"
    )
    corte = f"c{num(x)}-{num(y)}"
    p = [
        f"<clipPath id='{corte}'><rect x='{num(x)}' y='{num(y)}' width='{num(w)}' "
        f"height='{num(h)}' rx='10'/></clipPath>",
        f"<rect x='{num(x)}' y='{num(y)}' width='{num(w)}' height='{num(h)}' rx='10' "
        f"fill='{CARVAO}'/>",
        f"<g clip-path='url(#{corte})'>{chapa(x, y, w, FAIXA, 0)}</g>",
        f"<rect x='{num(x)}' y='{num(y)}' width='{num(w)}' height='{num(h)}' rx='10' "
        f"fill='none' {borda}/>",
        icone(nome_icone, x + 16, y + 7, 2.5),
    ]
    t, _ = texto_blocos(titulo, x + 58, y + 13, 2.6, TINTA)
    p.append(t)
    p.append(
        f"<text x='{num(x + 20)}' y='{num(y + FAIXA + (22 if not linhas else 24))}' "
        f"font-family=\"{MONO}\" "
        f"font-size='12.5' fill='{ACO_CLARO}'>{escape(rotulo)}</text>"
    )
    for i, linha in enumerate(linhas):
        p.append(
            f"<text x='{num(x + 20)}' y='{num(y + FAIXA + 52 + i * 21)}' font-family=\"{SANS}\" "
            f"font-size='14.5' fill='{OSSO}'>{escape(linha)}</text>"
        )
    p.append(selo(x + 20, y + h - (30 if not linhas else 34), estado[0], estado[1]))
    return "".join(p)


def seta(d: str, tracejada: bool = False) -> str:
    traco = " stroke-dasharray='6 5'" if tracejada else ""
    return (
        f"<path d='{d}' stroke='{ACO_CLARO}' stroke-width='2' fill='none' "
        f"marker-end='url(#seta)'{traco}/>"
    )


def gerar_arquitetura() -> str:
    w, h = 960, 640
    # Faixa da fronteira em blocos, com escorridos: legível e com o acento de MÁQUINA em
    # qualquer escala.
    texto_faixa = "SUA MÁQUINA · NADA SAI DAQUI"
    faixa, faixa_w = texto_blocos(texto_faixa, 64, 23.5, 2.6, OSSO)
    pingos = escorridos(texto_faixa, 64, 23.5, 2.6, OSSO, semente=20261221)
    p = [
        f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' width='{w}' height='{h}' "
        "role='img' aria-labelledby='t d'>",
        "<title id='t'>Arquitetura do Prometeu</title>",
        "<desc id='d'>PDF, EPUB e DOCX entram num worker supervisionado e sem rede, que publica "
        "Markdown com proveniência no vault do Obsidian. Um grafo determinístico em SQLite com "
        "FTS5 é derivado das notas por regras de normas, julgados, órgãos, obras, pessoas, "
        "links, tags e URLs. Um servidor MCP somente leitura e uma interface web local consultam "
        "o grafo. Tudo acontece dentro da máquina do usuário.</desc>",
        "<defs>",
        defs_aco(),
        "<marker id='seta' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' markerHeight='7' "
        f"orient='auto-start-reverse'><path d='M0 0L10 5L0 10z' fill='{ACO_CLARO}'/></marker>",
        "</defs>",
        f"<rect width='{w}' height='{h}' rx='18' fill='{TINTA}'/>",
        # fronteira: a máquina do usuário
        f"<rect x='20' y='34' width='920' height='536' rx='16' fill='none' stroke='{BRASA}' "
        "stroke-width='1.5' stroke-dasharray='8 6'/>",
        f"<rect x='34' y='12' width='{num(faixa_w + 46)}' height='44' fill='{TINTA}'/>",
        f"<rect x='44' y='27' width='10' height='10' fill='{BRASA}'/>",
        faixa,
        pingos,
        f"<text x='920' y='58' text-anchor='end' font-family=\"{MONO}\" font-size='12' "
        f"fill='{ACO_CLARO}'>sem rede · sem telemetria · sem conta</text>",
        # ligações
        seta("M290 170H350"),
        seta("M610 170H666"),
        seta("M796 270V322"),
        f"<text x='808' y='300' font-family=\"{MONO}\" font-size='12' fill='{ACO_CLARO}'>"
        "indexa</text>",
        seta("M352 380H318"),
        seta("M352 492H318"),
    ]
    p.append(
        cartao(40, 80, 250, 190, "entrada", "ENTRADA", "PDF · EPUB · DOCX", [
            "Arquivos não confiáveis:", "lidos como dado, nunca", "executados.",
        ], ("gate F · feito", "feito"))
    )  # fmt: skip
    p.append(
        cartao(355, 80, 255, 190, "worker", "WORKER", "prometeu.worker", [
            "Subprocesso supervisionado,", "sem rede e com limites;", "Job Objects no Windows.",
        ], ("gate F · feito", "feito"))
    )  # fmt: skip
    p.append(
        cartao(670, 80, 250, 190, "markdown", "MARKDOWN", "vault/prometeu/", [
            "Uma nota por documento,", "proveniência no frontmatter",
            "e âncoras ^p- por parágrafo.",
        ], ("gate F · feito", "feito"))
    )  # fmt: skip
    p.append(
        cartao(355, 326, 565, 222, "grafo", "GRAFO", ".prometeu/indice.sqlite", [
            "SQLite + FTS5, derivado do Markdown (a fonte da verdade).",
            "Regras determinísticas: normas, julgados, órgãos, obras,",
            "pessoas, links, tags e URLs. Sem LLM e sem embeddings.",
        ], ("gate G · feito", "feito"))
    )  # fmt: skip
    p.append(
        cartao(40, 326, 278, 106, "mcp", "MCP", "somente leitura", [], ("gate H · feito", "feito"))
    )
    p.append(cartao(40, 442, 278, 106, "web", "WEB", "127.0.0.1", [], ("gate I · feito", "feito")))
    p.append(
        f"<text x='24' y='{h - 40}' font-family=\"{MONO}\" font-size='12' fill='{ACO_CLARO}'>"
        "O Prometeu não envia nada para fora. Um cliente de IA ligado ao MCP decide</text>"
    )
    p.append(
        f"<text x='24' y='{h - 22}' font-family=\"{MONO}\" font-size='12' fill='{ACO_CLARO}'>"
        "por conta própria o que manda ao provedor dele.</text>"
    )
    p.append("</svg>")
    return "\n".join(p)


def gravar(caminho: pathlib.Path, conteudo: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes((conteudo + "\n").encode("utf-8"))


def main() -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    gravar(SAIDA / "readme-arquitetura.svg", gerar_arquitetura())
    marca = gerar_marca()
    gravar(SAIDA / "prometeu-marca.svg", marca)
    gravar(RAIZ / "web/frontend/public/favicon.svg", marca)
    print("ok:", ", ".join(sorted(f.name for f in SAIDA.glob("*.svg"))))


if __name__ == "__main__":
    main()
