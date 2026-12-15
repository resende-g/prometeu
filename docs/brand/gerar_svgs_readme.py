"""Gera as imagens do README a partir de código: a capa com o herói e o diagrama da arquitetura.

Nada aqui vem de IA nem de imagem externa. Cores: docs/brand/DESIGN_TOKENS.md. Herói:
docs/brand/CHARACTER_SPECIFICATION.md.

Uso, na raiz do repositório:
    python docs/brand/gerar_svgs_readme.py

Saída, em docs/brand/assets/: readme-hero.svg (capa), readme-arquitetura.svg (diagrama) e
prometeu-marca.svg (a balança em chamas sozinha).
Só biblioteca padrão, sem rede e sem fonte externa: títulos são desenhados em blocos e o
texto corrido usa as fontes do sistema. A saída é determinística (rodar duas vezes dá os
mesmos bytes) e sai em UTF-8 com fim de linha LF em qualquer sistema.
"""

from __future__ import annotations

import math
import pathlib
import re
from xml.sax.saxutils import escape

RAIZ = pathlib.Path(__file__).resolve().parents[2]
SAIDA = RAIZ / "docs/brand/assets"

# Tokens (DESIGN_TOKENS.md §1)
BLACK = "#090A0C"
GRAPHITE = "#24272B"
OFFWHITE = "#F2F0EB"
SILVER = "#D5D7D9"
SILVER_IND = "#AEB3B8"
RED = "#D92332"
RED_DARK = "#8F1722"

# Tons exclusivos da ilustração do herói (CHARACTER_SPECIFICATION §4); não são cores da marca.
PELE = "#5A3A2C"
PELE_SOMBRA = "#3A2519"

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


def membro(a: Ponto, b: Ponto, la: float, lb: float) -> list[Ponto]:
    """Quadrilátero ao longo do segmento a→b, com largura la em a e lb em b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    comp = math.hypot(dx, dy)
    nx, ny = -dy / comp, dx / comp
    return [
        (a[0] + nx * la / 2, a[1] + ny * la / 2),
        (b[0] + nx * lb / 2, b[1] + ny * lb / 2),
        (b[0] - nx * lb / 2, b[1] - ny * lb / 2),
        (a[0] - nx * la / 2, a[1] - ny * la / 2),
    ]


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


# --------------------------------------------------------------------------- grafo de fundo


def grafo_fundo(
    largura: int, altura: int, semente: int, quantidade: int
) -> tuple[list[Ponto], list[tuple[int, int]]]:
    """Nós espalhados por um gerador congruencial fixo e arestas aos dois vizinhos mais próximos.

    O gerador é próprio para que a saída não dependa da implementação de `random`.
    """
    estado = semente

    def sorteio() -> float:
        nonlocal estado
        estado = (estado * 1103515245 + 12345) % 2**31
        return estado / 2**31

    nos: list[Ponto] = []
    tentativas = 0
    while len(nos) < quantidade and tentativas < 5000:
        tentativas += 1
        p = (24 + sorteio() * (largura - 48), 24 + sorteio() * (altura - 48))
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) > 70 for q in nos):
            nos.append(p)
    arestas: set[tuple[int, int]] = set()
    for i, p in enumerate(nos):
        perto = sorted(
            (math.hypot(p[0] - q[0], p[1] - q[1]), j) for j, q in enumerate(nos) if j != i
        )
        for _, j in perto[:2]:
            arestas.add((min(i, j), max(i, j)))
    return nos, sorted(arestas)


def desenhar_grafo(
    nos: list[Ponto], arestas: list[tuple[int, int]], pulsos: int
) -> tuple[str, str]:
    """Arestas e nós em vermelho; algumas sinapses ganham um pulso que corre pela aresta."""
    svg = [f"<g stroke='{RED_DARK}' stroke-width='1.2' opacity='.7'>"]
    for i, j in arestas:
        (x1, y1), (x2, y2) = nos[i], nos[j]
        svg.append(f"<line x1='{num(x1)}' y1='{num(y1)}' x2='{num(x2)}' y2='{num(y2)}'/>")
    svg.append("</g>")
    css = []
    passo = max(1, len(arestas) // max(1, pulsos))
    for k, (i, j) in enumerate(arestas[::passo][:pulsos]):
        (x1, y1), (x2, y2) = nos[i], nos[j]
        comp = math.hypot(x2 - x1, y2 - y1)
        duracao = 2.6 + k * 0.7
        atraso = k * 0.9
        svg.append(
            f"<line class='pulso p{k}' x1='{num(x1)}' y1='{num(y1)}' x2='{num(x2)}' y2='{num(y2)}' "
            f"stroke='{RED}' stroke-width='2' stroke-linecap='round' "
            f"stroke-dasharray='10 {num(comp + 10)}' stroke-dashoffset='10'/>"
        )
        css.append(
            f"@keyframes p{k}{{from{{stroke-dashoffset:10}}to{{stroke-dashoffset:{num(-comp)}}}}}"
            f".p{k}{{animation:p{k} {num(duracao)}s linear {num(atraso)}s infinite}}"
        )
    for n, (x, y) in enumerate(nos):
        grau = sum(1 for a in arestas if n in a)
        r = 2.2 + min(grau, 4) * 0.6
        svg.append(f"<circle cx='{num(x)}' cy='{num(y)}' r='{num(r)}' fill='{RED}' opacity='.85'/>")
        if grau >= 4:
            svg.append(
                f"<circle cx='{num(x)}' cy='{num(y)}' r='{num(r + 4)}' fill='none' "
                f"stroke='{RED}' stroke-opacity='.35'/>"
            )
    # Sem movimento: os pulsos somem e o grafo fica parado.
    css.append("@media (prefers-reduced-motion:reduce){.pulso{animation:none;opacity:0}}")
    return "".join(svg), "".join(css)


# --------------------------------------------------------------------------- herói

# Chama em coordenadas normalizadas: u em [-0,5; 0,5] (largura), v em [0; 1] (altura, 1 no topo).
CHAMA_FORA = [
    (-0.5, 0), (-0.47, 0.28), (-0.36, 0.52), (-0.25, 0.4), (-0.15, 0.78), (-0.05, 0.58),
    (0.05, 1.0), (0.15, 0.62), (0.25, 0.76), (0.32, 0.47), (0.44, 0.34), (0.5, 0),
]  # fmt: skip
CHAMA_DENTRO = [
    (-0.32, 0), (-0.27, 0.24), (-0.15, 0.44), (-0.07, 0.34), (0.03, 0.72), (0.11, 0.42),
    (0.21, 0.52), (0.31, 0),
]  # fmt: skip
CHAMA_NUCLEO = [(-0.13, 0), (-0.07, 0.17), (0.02, 0.4), (0.08, 0.16), (0.13, 0)]


def chama_pts(
    forma: list[Ponto], cx: float, base: float, w: float, h: float, espelho: bool
) -> list[Ponto]:
    s = -1 if espelho else 1
    return [(cx + s * u * w, base - v * h) for u, v in forma]


def chama(cx: float, base: float, w: float, h: float, tipo: str) -> str:
    """Chama vermelha ('vermelha') ou preta com brilho off-white ('preta'), angular e chapada."""
    espelho = tipo == "preta"
    fora = chama_pts(CHAMA_FORA, cx, base, w, h, espelho)
    dentro = chama_pts(CHAMA_DENTRO, cx, base, w, h * 0.92, espelho)
    nucleo = chama_pts(CHAMA_NUCLEO, cx, base, w, h * 0.9, espelho)
    if tipo == "vermelha":
        corpo = (
            poligono(fora, RED, "filter='url(#brilho)' opacity='.55'")
            + poligono(fora, RED_DARK)
            + poligono(dentro, RED)
            + poligono(nucleo, OFFWHITE, "opacity='.9'")
        )
    else:
        corpo = (
            poligono(fora, OFFWHITE, "filter='url(#brilho)' opacity='.5'")
            + poligono(
                fora, BLACK, f"stroke='{OFFWHITE}' stroke-width='1.3' stroke-linejoin='round'"
            )
            + poligono(dentro, GRAPHITE)
            + poligono(nucleo, BLACK, f"stroke='{OFFWHITE}' stroke-opacity='.6' stroke-width='.8'")
        )
    return f"<g class='chama-{tipo}'>{corpo}</g>"


CSS_CHAMAS = (
    "@keyframes tremor{0%,100%{transform:scale(1,1)}25%{transform:scale(.95,1.06)}"
    "50%{transform:scale(1.04,.95)}75%{transform:scale(.97,1.03)}}"
    ".chama-vermelha,.chama-preta{transform-box:fill-box;transform-origin:50% 100%}"
    ".chama-vermelha{animation:tremor 1.7s ease-in-out infinite}"
    ".chama-preta{animation:tremor 2.1s ease-in-out .4s infinite}"
    "@media (prefers-reduced-motion:reduce){.chama-vermelha,.chama-preta{animation:none}}"
)


def balanca(gancho: Ponto, meio: float, queda: float) -> str:
    """Balança da justiça equilibrada, pendurada da mão; prato esquerdo vermelho, direito preto."""
    gx, gy = gancho
    viga_y = gy + 22
    esq, dir_ = gx - meio, gx + meio
    prato_y = viga_y + queda
    p = [
        f"<circle cx='{num(gx)}' cy='{num(gy - 14)}' r='6' fill='none' stroke='{SILVER}' "
        "stroke-width='2.2'/>",
        f"<path d='M{num(gx)} {num(gy - 8)}V{num(viga_y)}' stroke='{SILVER}' stroke-width='3'/>",
    ]
    for x in (esq, dir_):
        for dx in (-26, 26):
            p.append(
                f"<path d='M{num(x)} {num(viga_y + 2)}L{num(x + dx)} {num(prato_y)}' "
                f"stroke='{SILVER_IND}' stroke-width='1.2'/>"
            )
    p.append(chama(esq, prato_y, 46, 50, "vermelha"))
    p.append(chama(dir_, prato_y, 46, 50, "preta"))
    for x in (esq, dir_):
        p.append(
            poligono(
                [
                    (x - 30, prato_y),
                    (x + 30, prato_y),
                    (x + 21, prato_y + 11),
                    (x - 21, prato_y + 11),
                ],
                "url(#prata)",
            )
        )
        p.append(
            f"<path d='M{num(x - 30)} {num(prato_y)}H{num(x + 30)}' stroke='#fff' "
            "stroke-opacity='.6' stroke-width='1'/>"
        )
    viga = [
        (esq, viga_y - 1.5),
        (gx, viga_y - 4),
        (dir_, viga_y - 1.5),
        (dir_, viga_y + 1.5),
        (gx, viga_y + 4),
        (esq, viga_y + 1.5),
    ]
    p.append(poligono(viga, "url(#prata)"))
    for x in (esq, dir_):
        p.append(f"<circle cx='{num(x)}' cy='{num(viga_y)}' r='3.2' fill='{SILVER}'/>")
    p.append(
        f"<circle cx='{num(gx)}' cy='{num(viga_y)}' r='4.5' fill='{SILVER}' stroke='{GRAPHITE}'/>"
    )
    p.append(poligono([(gx - 5, gy + 2), (gx + 5, gy + 2), (gx, gy + 12)], SILVER_IND))
    return "".join(p)


def heroi() -> str:
    """O herói em vista lateral, caminhando para a direita, em coordenadas 90..400 × 30..410.

    Proporções da CHARACTER_SPECIFICATION §3: 7,5 cabeças; cabeça de 48 de altura.
    """
    p = []
    sombra = "opacity='.32'"
    # sombra no chão
    p.append(
        "<ellipse cx='170' cy='401' rx='96' ry='7' fill='#000' opacity='.6' filter='url(#sombra)'/>"
    )

    # braço de trás (atrás do corpo), balançando para trás
    p.append(poligono(membro((138, 112), (128, 164), 19, 16), GRAPHITE))
    p.append(poligono(membro((128, 164), (118, 210), 16, 13), GRAPHITE))
    p.append(poligono([(112, 208), (124, 206), (127, 220), (120, 226), (112, 220)], PELE_SOMBRA))
    p.append(poligono(membro((128, 164), (118, 210), 16, 13), "#000", "opacity='.3'"))

    # perna de trás (impulso), calça
    calca = GRAPHITE
    p.append(poligono(membro((142, 246), (134, 316), 24, 17), calca))
    p.append(poligono(membro((134, 316), (112, 384), 17, 12), calca))
    p.append(poligono(membro((142, 246), (134, 316), 24, 17), "#000", sombra))
    p.append(poligono(membro((134, 316), (112, 384), 17, 12), "#000", sombra))
    p.append(
        poligono(
            [(102, 378), (118, 382), (132, 396), (128, 401), (98, 392)],
            BLACK,
            f"stroke='{GRAPHITE}'",
        )
    )

    # perna da frente
    p.append(poligono(membro((164, 246), (190, 314), 24, 17), calca))
    p.append(poligono(membro((190, 314), (204, 388), 17, 12), calca))
    p.append(
        poligono(
            [(196, 384), (212, 384), (232, 394), (232, 401), (194, 401)],
            BLACK,
            f"stroke='{GRAPHITE}'",
        )
    )
    p.append(
        f"<path d='M196 300L212 386' stroke='{SILVER}' stroke-opacity='.35' stroke-width='1.2'/>"
    )

    # pescoço
    p.append(poligono([(146, 80), (159, 84), (160, 104), (145, 104)], PELE_SOMBRA))

    # casaco longo
    casaco = [
        (130, 108), (142, 98), (160, 97), (172, 105), (177, 150), (181, 200), (192, 294),
        (160, 302), (122, 297), (117, 250), (122, 200), (125, 150),
    ]  # fmt: skip
    p.append(poligono(casaco, GRAPHITE))
    p.append(
        poligono(
            [
                (122, 200),
                (125, 150),
                (130, 108),
                (138, 104),
                (134, 200),
                (128, 298),
                (122, 297),
                (117, 250),
            ],
            "#000",
            "opacity='.25'",
        )
    )
    lapela = [(156, 98), (165, 100), (171, 200), (180, 296), (170, 298), (163, 200), (155, 112)]
    p.append(poligono(lapela, BLACK))
    p.append(
        f"<path d='M141 99L156 113L165 100' fill='none' stroke='{SILVER}' stroke-width='1.6' "
        "stroke-linejoin='round'/>"
    )
    p.append(
        f"<path d='M172 105L177 150L181 200L192 294' fill='none' stroke='{RED}' "
        "stroke-opacity='.55' stroke-width='1.4'/>"
    )

    # braço da frente, erguido, segurando a balança
    p.append(poligono(membro((160, 110), (208, 90), 19, 15), GRAPHITE))
    p.append(poligono(membro((208, 90), (254, 64), 15, 12), GRAPHITE))
    p.append(
        f"<path d='M163 102L206 84L250 58' fill='none' stroke='{OFFWHITE}' "
        "stroke-opacity='.35' stroke-width='1.2'/>"
    )
    p.append(poligono(membro((249, 67), (253, 65), 14, 14), SILVER_IND))  # punho da manga
    mao = poligono([(252, 56), (263, 52), (270, 58), (268, 68), (257, 71), (252, 66)], PELE)

    # cabeça (perfil voltado para a direita)
    cabeca = [
        (138, 44), (152, 40), (163, 45), (167, 53), (168, 58), (172, 64), (175, 69),
        (170, 71), (171, 75), (169, 78), (170, 81), (167, 86), (159, 89), (150, 88),
        (142, 80), (137, 68), (135, 54),
    ]  # fmt: skip
    p.append(poligono(cabeca, PELE))
    # sombra do lado de trás do rosto
    p.append(
        poligono(
            [(135, 54), (137, 68), (142, 80), (150, 88), (152, 78), (146, 66), (143, 54)],
            PELE_SOMBRA,
            "opacity='.8'",
        )
    )
    # cabelo rente
    cabelo = [
        (135, 54),
        (137, 66),
        (141, 64),
        (143, 55),
        (151, 48),
        (161, 48),
        (166, 51),
        (163, 45),
        (152, 40),
        (138, 44),
    ]
    p.append(poligono(cabelo, BLACK))
    # barba curta
    barba = [
        (144, 76),
        (151, 82),
        (160, 83),
        (166, 79),
        (169, 78),
        (170, 81),
        (167, 86),
        (159, 89),
        (150, 88),
        (143, 80),
    ]
    p.append(poligono(barba, BLACK))
    # orelha, olho sereno e sobrancelha
    p.append(poligono([(145, 60), (149, 59), (150, 67), (146, 69)], PELE_SOMBRA))
    p.append(poligono([(159, 59), (166, 58), (165, 60.5), (159, 61)], BLACK))
    p.append(poligono([(158, 55), (167, 53.5), (167, 55), (158, 56.5)], BLACK, "opacity='.7'"))
    # luz da chama vermelha no perfil, vinda de baixo e da frente
    p.append(
        f"<path d='M167 53L168 58L172 64L175 69L170 71L171 75L169 78L170 81L167 86' fill='none' "
        f"stroke='{RED}' stroke-opacity='.6' stroke-width='1.4' stroke-linejoin='round'/>"
    )

    # a balança, pendurada da mão; a mão fecha sobre a haste, na frente dela
    p.append(balanca((262, 64), 70, 74))
    p.append(mao)
    return "".join(p)


DEFS_BALANCA = (
    "<linearGradient id='prata' x1='0' y1='0' x2='1' y2='1'>"
    f"<stop offset='0' stop-color='#EEF0F2'/><stop offset='.4' stop-color='{SILVER}'/>"
    f"<stop offset='1' stop-color='{SILVER_IND}'/></linearGradient>"
    "<filter id='brilho' x='-50%' y='-50%' width='200%' height='200%'>"
    "<feGaussianBlur stdDeviation='4'/></filter>"
)


def gerar_marca() -> str:
    """A marca sozinha: a balança equilibrada com as duas chamas, num quadrado preto."""
    lado = 240
    return "\n".join(
        [
            f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {lado} {lado}' width='{lado}' "
            f"height='{lado}' role='img' aria-labelledby='t d'>",
            "<title id='t'>Marca do Prometeu</title>",
            "<desc id='d'>Balança da justiça equilibrada: um prato com chamas vermelhas e o outro "
            "com chamas pretas de brilho claro.</desc>",
            f"<defs>{DEFS_BALANCA}</defs>",
            f"<style>{CSS_CHAMAS}</style>",
            f"<rect width='{lado}' height='{lado}' rx='28' fill='{BLACK}'/>",
            balanca((120, 66), 70, 74),
            f"<rect x='70' y='192' width='100' height='4' fill='{RED}'/>",
            "</svg>",
        ]
    )


def gerar_hero() -> str:
    w, h = 960, 440
    nos, arestas = grafo_fundo(w, h, semente=20261215, quantidade=34)
    grafo_svg, css_grafo = desenhar_grafo(nos, arestas, pulsos=5)

    x0 = 452
    logo, _ = texto_blocos("PROMETEU", x0, 92, 10, OFFWHITE)
    sub, _ = texto_blocos("CONHECIMENTO LOCAL", x0 + 1, 182, 4, SILVER_IND)
    marca_largura = largura_blocos("PROMETEU", 10)

    partes = [
        f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' width='{w}' height='{h}' "
        "role='img' aria-labelledby='t d'>",
        "<title id='t'>Prometeu: conhecimento local</title>",
        "<desc id='d'>Um homem negro caminha sereno carregando uma balança da justiça equilibrada: "
        "um prato com chamas vermelhas e o outro com chamas pretas de brilho claro. Ao fundo, um "
        "grafo de nós ligados em vermelho; ao lado, o logotipo PROMETEU em blocos.</desc>",
        "<defs>",
        DEFS_BALANCA,
        f"<radialGradient id='halo' cx='.5' cy='.5' r='.5'><stop offset='0' stop-color='{RED}' "
        f"stop-opacity='.22'/><stop offset='1' stop-color='{RED}' stop-opacity='0'/>"
        "</radialGradient>",
        "<linearGradient id='fade' x1='0' x2='1'>"
        f"<stop offset='0' stop-color='{BLACK}' stop-opacity='.15'/>"
        f"<stop offset='.42' stop-color='{BLACK}' stop-opacity='.35'/>"
        f"<stop offset='.6' stop-color='{BLACK}' stop-opacity='.82'/>"
        f"<stop offset='1' stop-color='{BLACK}' stop-opacity='.9'/></linearGradient>",
        "<filter id='sombra' x='-20%' y='-300%' width='140%' height='700%'>"
        "<feGaussianBlur stdDeviation='5'/></filter>",
        f"<clipPath id='moldura'><rect width='{w}' height='{h}' rx='18'/></clipPath>",
        "</defs>",
        f"<style>{css_grafo}{CSS_CHAMAS}</style>",
        f"<rect width='{w}' height='{h}' rx='18' fill='{BLACK}'/>",
        f"<g clip-path='url(#moldura)'>{grafo_svg}",
        f"<rect width='{w}' height='{h}' fill='url(#fade)'/>",
        "<ellipse cx='232' cy='206' rx='210' ry='200' fill='url(#halo)'/>",
        f"<g transform='translate(44 12)'>{heroi()}</g></g>",
        logo,
        f"<rect x='{x0}' y='{92 + 7 * 10 + 8}' width='{num(marca_largura)}' height='4' "
        f"fill='{RED}'/>",
        sub,
        f"<text x='{x0}' y='262' font-family=\"{SANS}\" font-size='22' fill='{OFFWHITE}'>"
        "Seus documentos viram Markdown e um grafo.</text>",
        f"<text x='{x0}' y='292' font-family=\"{SANS}\" font-size='16' fill='{SILVER_IND}'>"
        "Determinístico, auditável e sem rede: nada sai da máquina.</text>",
        f"<rect x='{x0}' y='318' width='{num(marca_largura)}' height='30' rx='6' "
        f"fill='{GRAPHITE}'/>",
        f"<circle cx='{x0 + 16}' cy='333' r='4' fill='{RED}'/>",
        f"<text x='{x0 + 30}' y='338' font-family=\"{MONO}\" font-size='13' fill='{SILVER}' "
        "letter-spacing='.5'>PDF · EPUB · DOCX  →  Markdown  →  grafo</text>",
        f"<text x='{w - 24}' y='{h - 20}' text-anchor='end' font-family=\"{MONO}\" font-size='11' "
        f"fill='{SILVER_IND}'>desenhado por código: "
        "docs/brand/gerar_svgs_readme.py</text>",
        "</svg>",
    ]
    return "\n".join(partes)


# --------------------------------------------------------------------------- arquitetura

ICONES = {
    # 12 × 12. '#' vermelho, '+' vermelho escuro, 'o' prata.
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
    """Ícone do grafo: nós 2 × 2 em vermelho e arestas em vermelho escuro."""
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
    for ch, cor in (("o", SILVER_IND), ("+", RED_DARK), ("#", RED)):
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
        f"<rect x='{num(x)}' y='{num(y)}' width='{num(w)}' height='22' rx='11' fill='{BLACK}' "
        f"stroke='{SILVER_IND}' stroke-opacity='.35'/>"
    ]
    cx, cy = x + 12, y + 11
    marcador = ESTADOS[estado]
    if marcador == "cheio":
        p.append(f"<circle cx='{num(cx)}' cy='{num(cy)}' r='4.5' fill='{RED}'/>")
    elif marcador == "meio":
        p.append(
            f"<circle cx='{num(cx)}' cy='{num(cy)}' r='4.5' fill='none' stroke='{RED}' "
            "stroke-width='1.4'/>"
        )
        p.append(
            f"<path d='M{num(cx)} {num(cy - 4.5)}A4.5 4.5 0 0 0 {num(cx)} {num(cy + 4.5)}z' "
            f"fill='{RED}'/>"
        )
    else:
        p.append(
            f"<circle cx='{num(cx)}' cy='{num(cy)}' r='4.5' fill='none' stroke='{SILVER_IND}' "
            "stroke-width='1.4' stroke-dasharray='2 1.6'/>"
        )
    p.append(
        f"<text x='{num(x + 22)}' y='{num(y + 15)}' font-family=\"{MONO}\" font-size='12' "
        f"fill='{SILVER}'>{escape(texto)}</text>"
    )
    return "".join(p)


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
    planejado = estado[1] == "planejado"
    borda = (
        f"stroke='{SILVER_IND}' stroke-opacity='.45' stroke-dasharray='6 5'"
        if planejado
        else f"stroke='{SILVER_IND}' stroke-opacity='.3'"
    )
    p = [
        f"<rect x='{num(x)}' y='{num(y)}' width='{num(w)}' height='{num(h)}' rx='14' "
        f"fill='{GRAPHITE}' fill-opacity='{'.55' if planejado else '1'}' {borda}/>",
        icone(nome_icone, x + 20, y + 20, 3.5),
    ]
    t, _ = texto_blocos(titulo, x + 72, y + 22, 3.2, OFFWHITE)
    p.append(t)
    p.append(
        f"<text x='{num(x + 72)}' y='{num(y + 60)}' font-family=\"{MONO}\" font-size='12.5' "
        f"fill='{SILVER}'>{escape(rotulo)}</text>"
    )
    for i, linha in enumerate(linhas):
        p.append(
            f"<text x='{num(x + 20)}' y='{num(y + 92 + i * 21)}' font-family=\"{SANS}\" "
            f"font-size='14.5' fill='{SILVER}'>{escape(linha)}</text>"
        )
    p.append(selo(x + 20, y + h - 36, estado[0], estado[1]))
    return "".join(p)


def seta(d: str, tracejada: bool = False) -> str:
    traco = " stroke-dasharray='6 5'" if tracejada else ""
    return (
        f"<path d='{d}' stroke='{SILVER_IND}' stroke-width='2' fill='none' "
        f"marker-end='url(#seta)'{traco}/>"
    )


def gerar_arquitetura() -> str:
    w, h = 960, 640
    # Faixa da fronteira em blocos: legível e com o acento de MÁQUINA em qualquer escala.
    faixa, faixa_w = texto_blocos("SUA MÁQUINA · NADA SAI DAQUI", 64, 23.5, 2.6, OFFWHITE)
    p = [
        f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' width='{w}' height='{h}' "
        "role='img' aria-labelledby='t d'>",
        "<title id='t'>Arquitetura do Prometeu</title>",
        "<desc id='d'>PDF, EPUB e DOCX entram num worker supervisionado e sem rede, que publica "
        "Markdown com proveniência no vault do Obsidian. Um grafo determinístico em SQLite com "
        "FTS5 é derivado das notas por regras de normas, julgados, órgãos, obras, pessoas, "
        "links, tags e URLs. Um servidor MCP somente leitura e uma interface web local, ambos "
        "planejados, vão "
        "consultar o grafo. Tudo acontece dentro da máquina do usuário.</desc>",
        "<defs>",
        f"<pattern id='pontos' width='24' height='24' patternUnits='userSpaceOnUse'>"
        f"<circle cx='1' cy='1' r='1' fill='{GRAPHITE}'/></pattern>",
        "<marker id='seta' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' markerHeight='7' "
        f"orient='auto-start-reverse'><path d='M0 0L10 5L0 10z' fill='{SILVER_IND}'/></marker>",
        "</defs>",
        f"<rect width='{w}' height='{h}' rx='18' fill='{BLACK}'/>",
        f"<rect width='{w}' height='{h}' rx='18' fill='url(#pontos)'/>",
        # fronteira: a máquina do usuário
        f"<rect x='20' y='34' width='920' height='536' rx='16' fill='none' stroke='{RED}' "
        "stroke-width='1.5' stroke-dasharray='8 6'/>",
        f"<rect x='34' y='12' width='{num(faixa_w + 46)}' height='40' fill='{BLACK}'/>",
        f"<rect x='44' y='27' width='10' height='10' fill='{RED}'/>",
        faixa,
        f"<text x='920' y='58' text-anchor='end' font-family=\"{MONO}\" font-size='12' "
        f"fill='{SILVER_IND}'>sem rede · sem telemetria · sem conta</text>",
        # ligações
        seta("M290 170H350"),
        seta("M610 170H666"),
        seta("M796 270V322"),
        f"<text x='808' y='300' font-family=\"{MONO}\" font-size='12' fill='{SILVER_IND}'>"
        "indexa</text>",
        seta("M352 380H318", tracejada=True),
        seta("M352 492H318", tracejada=True),
    ]
    p.append(
        cartao(40, 80, 250, 190, "entrada", "ENTRADA", "PDF · EPUB · DOCX", [
            "Arquivos não confiáveis:", "lidos como dado, nunca", "executados.",
        ], ("0.2.1 · main", "feito"))
    )  # fmt: skip
    p.append(
        cartao(355, 80, 255, 190, "worker", "WORKER", "prometeu.worker", [
            "Subprocesso supervisionado,", "sem rede e com limites;", "Job Objects no Windows.",
        ], ("0.2.1 · main", "feito"))
    )  # fmt: skip
    p.append(
        cartao(670, 80, 250, 190, "markdown", "MARKDOWN", "vault/prometeu/", [
            "Uma nota por documento,", "proveniência no frontmatter",
            "e âncoras ^p- por parágrafo.",
        ], ("0.2.1 · main", "feito"))
    )  # fmt: skip
    p.append(
        cartao(355, 326, 565, 222, "grafo", "GRAFO", ".prometeu/indice.sqlite", [
            "SQLite + FTS5, derivado do Markdown (a fonte da verdade).",
            "Regras determinísticas: normas, julgados, órgãos, obras,",
            "pessoas, links, tags e URLs. Sem LLM e sem embeddings.",
        ], ("gate G · em andamento", "andamento"))
    )  # fmt: skip
    p.append(
        cartao(
            40,
            326,
            278,
            106,
            "mcp",
            "MCP",
            "somente leitura",
            [],
            ("gate H · planejado", "planejado"),
        )
    )
    p.append(
        cartao(
            40, 442, 278, 106, "web", "WEB", "127.0.0.1", [], ("gate I · planejado", "planejado")
        )
    )
    p.append(
        f"<text x='24' y='{h - 40}' font-family=\"{MONO}\" font-size='12' fill='{SILVER_IND}'>"
        "O Prometeu não envia nada para fora. Um cliente de IA ligado ao MCP decide</text>"
    )
    p.append(
        f"<text x='24' y='{h - 22}' font-family=\"{MONO}\" font-size='12' fill='{SILVER_IND}'>"
        "por conta própria o que manda ao provedor dele.</text>"
    )
    p.append("</svg>")
    return "\n".join(p)


def gravar(caminho: pathlib.Path, conteudo: str) -> None:
    caminho.write_bytes((conteudo + "\n").encode("utf-8"))


def main() -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    gravar(SAIDA / "readme-hero.svg", gerar_hero())
    gravar(SAIDA / "readme-arquitetura.svg", gerar_arquitetura())
    gravar(SAIDA / "prometeu-marca.svg", gerar_marca())
    print("ok:", ", ".join(sorted(f.name for f in SAIDA.glob("*.svg"))))


if __name__ == "__main__":
    main()
