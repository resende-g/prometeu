// Vista Neural: o conhecimento desenhado como um cérebro de pontos (gate J).
//
// Geometria pura, determinística (hash do id e semente fixa): dois hemisférios com sulcos, o
// cerebelo e o tronco. A "poeira" desenha o contorno do cérebro; cada nota é um ponto na
// superfície do lobo que corresponde à sua órbita (tipo de nota ou pasta), nos dois lados.

import { type Cena, type Geometria, type Projecao, aleatorio, hash32 } from "./cena";

export interface Ponto3 {
  x: number;
  y: number;
  z: number;
}

/** Lobos na ordem em que as órbitas os ocupam; depois do quinto, as órbitas repetem os lobos
 * com o centro deslocado, para nove órbitas caberem sem se sobrepor. */
export const LOBOS = ["frontal", "parietal", "temporal", "occipital", "cerebelo"] as const;
export type Lobo = (typeof LOBOS)[number];

const HEMISFERIO = { cx: 0.2, cy: 0.06, rx: 0.36, ry: 0.4, rz: 0.62 };
const CEREBELO = { cy: -0.3, cz: -0.42, rx: 0.34, ry: 0.16, rz: 0.2 };

function normalizar(v: Ponto3): Ponto3 {
  const n = Math.hypot(v.x, v.y, v.z) || 1;
  return { x: v.x / n, y: v.y / n, z: v.z / n };
}

/** Superfície do hemisfério (lado -1 = esquerdo, 1 = direito) na direção ``d`` (unitária). */
export function superficieHemisferio(d: Ponto3, lado: -1 | 1): Ponto3 {
  const theta = Math.atan2(d.x, d.z);
  const phi = Math.asin(Math.max(-1, Math.min(1, d.y)));
  // Sulcos e giros: uma ondulação suave da superfície, como no desenho do cérebro.
  const giro = 1 + 0.045 * Math.sin(11 * theta + 5 * phi) * Math.cos(9 * phi - 3 * theta);
  const medial = d.x * lado < 0 ? 0.22 : 1; // o lado de dentro é achatado contra o outro
  const baixo = d.y < 0 ? 0.82 : 1;
  return {
    x: lado * HEMISFERIO.cx + d.x * HEMISFERIO.rx * giro * medial,
    y: HEMISFERIO.cy + d.y * HEMISFERIO.ry * giro * baixo,
    z: d.z * HEMISFERIO.rz * giro,
  };
}

export function superficieCerebelo(d: Ponto3): Ponto3 {
  const phi = Math.asin(Math.max(-1, Math.min(1, d.y)));
  const folha = 1 + 0.035 * Math.sin(42 * phi); // as dobras finas horizontais
  return {
    x: d.x * CEREBELO.rx * folha,
    y: CEREBELO.cy + d.y * CEREBELO.ry * folha,
    z: CEREBELO.cz + d.z * CEREBELO.rz * folha,
  };
}

function direcaoAleatoria(r: () => number): Ponto3 {
  const u = r() * 2 - 1;
  const t = r() * Math.PI * 2;
  const s = Math.sqrt(1 - u * u);
  return { x: s * Math.cos(t), y: u, z: s * Math.sin(t) };
}

/** Quanto um ponto da superfície está sobre um giro (0 = sulco, 1 = crista): as dobras. */
export function giro(d: Ponto3): number {
  const theta = Math.atan2(d.x, d.z);
  const phi = Math.asin(Math.max(-1, Math.min(1, d.y)));
  // Ondas cruzadas e torcidas: linhas curvas que lembram as dobras do córtex.
  const a = Math.sin(13 * theta + 4 * Math.sin(5 * phi) + 7 * phi);
  const b = Math.sin(11 * phi - 3 * Math.sin(4 * theta) + 2 * theta);
  return 1 - Math.min(Math.abs(a), Math.abs(b));
}

/** Pontos que desenham o cérebro (sem significado): hemisférios, cerebelo e tronco. Nos
 * hemisférios, os pontos se juntam nas cristas dos giros, para as dobras aparecerem. */
export function gerarCerebro(quantos = 5200, semente = 0x51ed270b): Ponto3[] {
  const r = aleatorio(semente);
  const pontos: Ponto3[] = [];
  let tentativas = 0;
  while (pontos.length < quantos && tentativas < quantos * 20) {
    tentativas++;
    const sorteio = r();
    if (sorteio < 0.78) {
      const d = direcaoAleatoria(r);
      if (giro(d) < 0.72 && r() > 0.12) continue; // a maioria nas cristas; um pouco de fundo
      pontos.push(superficieHemisferio(d, r() < 0.5 ? -1 : 1));
    } else if (sorteio < 0.93) {
      const d = direcaoAleatoria(r);
      const folha = Math.abs(Math.sin(42 * Math.asin(Math.max(-1, Math.min(1, d.y)))));
      if (folha < 0.6 && r() > 0.2) continue; // as lâminas do cerebelo
      pontos.push(superficieCerebelo(d));
    } else {
      const t = r();
      const a = r() * Math.PI * 2;
      const raio = 0.075 * (1 - 0.3 * t);
      pontos.push({
        x: Math.cos(a) * raio,
        y: -0.24 - t * 0.42,
        z: -0.16 - t * 0.06 + Math.sin(a) * raio,
      });
    }
  }
  return pontos;
}

function direcaoDoLobo(lobo: Lobo, lado: -1 | 1, variante: number): Ponto3 {
  const base: Record<Exclude<Lobo, "cerebelo">, Ponto3> = {
    frontal: { x: 0.45, y: 0.45, z: 0.77 },
    parietal: { x: 0.4, y: 0.82, z: -0.42 },
    temporal: { x: 0.92, y: -0.25, z: 0.2 },
    occipital: { x: 0.42, y: 0.25, z: -0.88 },
  };
  if (lobo === "cerebelo") return { x: lado * 0.5, y: -0.2 + variante * 0.25, z: -0.6 };
  const b = base[lobo];
  // A segunda volta de órbitas usa o mesmo lobo um pouco mais para cima e para dentro.
  return normalizar({ x: lado * b.x * (1 - 0.35 * variante), y: b.y + 0.35 * variante, z: b.z });
}

/** Lobo de cada órbita, na ordem: frontal, parietal, temporal, occipital, cerebelo, de novo. */
export function loboDaOrbita(orbita: number): { lobo: Lobo; variante: number } {
  return { lobo: LOBOS[orbita % LOBOS.length] ?? "frontal", variante: Math.floor(orbita / 5) };
}

/** Onde cada nota fica no cérebro: superfície do lobo da sua órbita, com espalhamento por hash. */
export function posicoesNeurais(cena: Cena): Map<string, Ponto3> {
  const saida = new Map<string, Ponto3>();
  for (const e of cena.estrelas) {
    const h = hash32(`neural:${e.id}`);
    const lado: -1 | 1 = h & 1 ? 1 : -1;
    const { lobo, variante } = loboDaOrbita(e.orbita);
    const centro = direcaoDoLobo(lobo, lado, variante);
    const espalhar = 0.55;
    const jitter = {
      x: (((h >>> 1) & 0x3ff) / 0x3ff - 0.5) * espalhar,
      y: (((h >>> 11) & 0x3ff) / 0x3ff - 0.5) * espalhar,
      z: (((h >>> 21) & 0x3ff) / 0x3ff - 0.5) * espalhar,
    };
    const d = normalizar({ x: centro.x + jitter.x, y: centro.y + jitter.y, z: centro.z + jitter.z });
    const ponto =
      lobo === "cerebelo"
        ? superficieCerebelo(d)
        : superficieHemisferio(lado * d.x < 0 ? { ...d, x: -d.x } : d, lado);
    // Um pouco para fora da superfície: a nota aparece por cima da poeira.
    saida.set(e.id, { x: ponto.x * 1.025, y: ponto.y * 1.025, z: ponto.z * 1.025 });
  }
  return saida;
}

export function geometriaNeural(largura: number, altura: number): Geometria {
  return {
    cx: largura / 2,
    // Entre a dock com a busca, em cima, e o nome, embaixo.
    cy: altura * 0.47,
    raio: Math.min(largura * 0.32, altura * 0.5),
    inclinacao: 1,
  };
}

/** Gira em volta do eixo vertical (devagar, com o tempo) e projeta em perspectiva. */
export function projetarNeural(p: Ponto3, tempo: number, g: Geometria): Projecao {
  const giro = 0.6 + tempo * 0.12;
  const inclinacao = -0.22;
  const cg = Math.cos(giro);
  const sg = Math.sin(giro);
  const x1 = p.x * cg + p.z * sg;
  const z1 = -p.x * sg + p.z * cg;
  const ci = Math.cos(inclinacao);
  const si = Math.sin(inclinacao);
  const y2 = p.y * ci - z1 * si;
  const z2 = p.y * si + z1 * ci;
  const perspectiva = 2.2 / (2.2 - z2);
  return {
    x: g.cx + x1 * g.raio * perspectiva,
    y: g.cy - y2 * g.raio * perspectiva,
    z: Math.max(-1, Math.min(1, z2 / 0.7)),
  };
}
