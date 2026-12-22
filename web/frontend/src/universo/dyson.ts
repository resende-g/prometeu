// Esfera de Dyson do centro do Universo: geometria pura (sem DOM), para o canvas desenhar.
//
// Quinze anéis finos de placas em volta da estrela, nos planos de simetria do icosaedro: cruzam-se
// em nós de cinco, três e dois anéis, como uma gaiola. A gaiola gira, as placas correm pelos anéis
// e, a cada ciclo, os anéis saem do lugar (os vãos mudam e a luz passa) e voltam a se encaixar.
// É decoração: placa e anel não representam notas.

import type { Ponto3 } from "./neural";

/** Placas por anel e quanto do passo cada uma ocupa (o resto é a fresta). */
export const PLACAS = 40;
const OCUPA = 0.92;
/** Meia largura do anel, em raios da esfera. */
export const MEIA_LARGURA = 0.017;
const GIRO = 0.11;
/** Inclinação máxima de um anel fora do encaixe, em radianos, e a duração do ciclo em segundos. */
const FOLGA = 0.34;
export const CICLO = 26;

const escalar = (a: Ponto3, b: Ponto3) => a.x * b.x + a.y * b.y + a.z * b.z;
const combinar = (a: Ponto3, p: number, b: Ponto3, q: number): Ponto3 => ({
  x: a.x * p + b.x * q,
  y: a.y * p + b.y * q,
  z: a.z * p + b.z * q,
});
const vetorial = (a: Ponto3, b: Ponto3): Ponto3 => ({
  x: a.y * b.z - a.z * b.y,
  y: a.z * b.x - a.x * b.z,
  z: a.x * b.y - a.y * b.x,
});
const unitario = (a: Ponto3): Ponto3 => combinar(a, 1 / Math.sqrt(escalar(a, a)), a, 0);

export interface Anel {
  eixo: Ponto3;
  /** Dois vetores do plano do anel. */
  u: Ponto3;
  v: Ponto3;
  /** Ritmo próprio de cada anel, para não se moverem em bloco. */
  fase: number;
  passo: number;
}

/** Os quinze eixos de ordem 2 do icosaedro: três nos eixos coordenados, doze entre eles. */
export function gerarAneis(): Anel[] {
  const t = (1 + Math.sqrt(5)) / 2;
  const eixos: Ponto3[] = [
    { x: 1, y: 0, z: 0 },
    { x: 0, y: 1, z: 0 },
    { x: 0, y: 0, z: 1 },
  ];
  for (const a of [1, -1]) {
    for (const b of [1, -1]) {
      const [p, q, r] = [1 / 2, (a * t) / 2, (b * (t - 1)) / 2];
      eixos.push({ x: p, y: q, z: r }, { x: r, y: p, z: q }, { x: q, y: r, z: p });
    }
  }
  return eixos.map((eixo, i) => {
    const u = unitario(vetorial(eixo, Math.abs(eixo.y) < 0.9 ? { x: 0, y: 1, z: 0 } : { x: 1, y: 0, z: 0 }));
    return {
      eixo,
      u,
      v: vetorial(eixo, u),
      fase: i * 2.4,
      passo: (i % 2 === 0 ? 1 : -1) * (0.05 + 0.012 * (i % 5)),
    };
  });
}

export const ANEIS: readonly Anel[] = gerarAneis();

/** 0 com os anéis encaixados, 1 com a folga toda: abre e fecha uma vez por ciclo. */
export function folga(tempo: number): number {
  return (1 - Math.cos((tempo / CICLO) * Math.PI * 2)) / 2;
}

export interface Placa {
  /** Em raios, `y` para baixo; `z` positivo está à frente da estrela. */
  cantos: readonly [Ponto3, Ponto3, Ponto3, Ponto3];
  z: number;
  /** 0 a 1, fixo por placa: pequenas diferenças de tom. */
  tom: number;
}

/** As placas de todos os anéis num instante, já vistas pela mesma câmera das órbitas. */
export function placasEm(tempo: number, inclinacao: number): Placa[] {
  const cg = Math.cos(0.4 + tempo * GIRO);
  const sg = Math.sin(0.4 + tempo * GIRO);
  const ce = Math.sqrt(1 - inclinacao * inclinacao);
  const camera = (p: Ponto3): Ponto3 => {
    const x = p.x * cg + p.z * sg;
    const z = -p.x * sg + p.z * cg;
    return { x, y: -p.y * ce + z * inclinacao, z: p.y * inclinacao + z * ce };
  };
  const aberto = folga(tempo) * FOLGA;
  const arco = (Math.PI * 2) / PLACAS;
  return ANEIS.flatMap((anel, i) => {
    const desvio = aberto * Math.sin(anel.fase + tempo * 0.16);
    const u = camera(anel.u);
    const v = camera(combinar(anel.v, Math.cos(desvio), anel.eixo, Math.sin(desvio)));
    const eixo = camera(combinar(anel.eixo, Math.cos(desvio), anel.v, -Math.sin(desvio)));
    return Array.from({ length: PLACAS }, (_, k): Placa => {
      const a = k * arco + tempo * anel.passo;
      const de = combinar(u, Math.cos(a), v, Math.sin(a));
      const ate = combinar(u, Math.cos(a + arco * OCUPA), v, Math.sin(a + arco * OCUPA));
      return {
        cantos: [
          combinar(de, 1, eixo, MEIA_LARGURA),
          combinar(ate, 1, eixo, MEIA_LARGURA),
          combinar(ate, 1, eixo, -MEIA_LARGURA),
          combinar(de, 1, eixo, -MEIA_LARGURA),
        ],
        z: (de.z + ate.z) / 2,
        tom: ((i * 31 + k * 17) % 23) / 22,
      };
    });
  });
}
