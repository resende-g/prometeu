import { describe, expect, it } from "vitest";
import { ANEIS, CICLO, MEIA_LARGURA, PLACAS, folga, placasEm } from "./dyson";
import type { Ponto3 } from "./neural";

const escalar = (a: Ponto3, b: Ponto3) => a.x * b.x + a.y * b.y + a.z * b.z;
const RAIO_DO_CANTO = Math.hypot(1, MEIA_LARGURA);

describe("esfera de Dyson de anéis", () => {
  it("quinze anéis diferentes, cada um com seu plano", () => {
    expect(ANEIS).toHaveLength(15);
    for (const { eixo, u, v } of ANEIS) {
      for (const w of [eixo, u, v]) expect(escalar(w, w)).toBeCloseTo(1, 9);
      for (const [a, b] of [[eixo, u], [eixo, v], [u, v]] as const) expect(escalar(a, b)).toBeCloseTo(0, 9);
    }
    ANEIS.forEach((a, i) => {
      for (const b of ANEIS.slice(i + 1)) expect(Math.abs(escalar(a.eixo, b.eixo))).toBeLessThan(0.95);
    });
  });

  it("encaixados, cinco anéis se cruzam em cada vértice do icosaedro", () => {
    const t = (1 + Math.sqrt(5)) / 2;
    const n = Math.hypot(1, t);
    const vertices = [[0, 1, t], [1, t, 0], [t, 0, 1], [0, -1, t], [-1, t, 0], [t, 0, -1]];
    const cruzam = (troca: boolean) =>
      vertices.every(([a, b, c]) => {
        const p = troca ? { x: b! / n, y: a! / n, z: c! / n } : { x: a! / n, y: b! / n, z: c! / n };
        return ANEIS.filter((anel) => Math.abs(escalar(anel.eixo, p)) < 1e-9).length === 5;
      });
    // O icosaedro tem duas orientações nos mesmos eixos; os anéis seguem uma delas.
    expect(cruzam(false) || cruzam(true)).toBe(true);
  });

  it("as placas ficam na esfera em qualquer instante, metade à frente e metade atrás", () => {
    for (const tempo of [0, 7, CICLO / 2, 100]) {
      const placas = placasEm(tempo, 0.4);
      expect(placas).toHaveLength(15 * PLACAS);
      for (const p of placas) for (const c of p.cantos) expect(Math.sqrt(escalar(c, c))).toBeCloseTo(RAIO_DO_CANTO, 9);
      const frente = placas.filter((p) => p.z >= 0).length / placas.length;
      expect(frente).toBeGreaterThan(0.45);
      expect(frente).toBeLessThan(0.55);
    }
  });

  it("os anéis se movem, abrem e voltam a se encaixar; o mesmo instante dá o mesmo desenho", () => {
    expect(folga(0)).toBe(0);
    expect(folga(CICLO / 2)).toBeCloseTo(1, 9);
    expect(folga(CICLO)).toBeCloseTo(0, 9);
    const andou = (a: Ponto3, b: Ponto3) => Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z);
    const antes = placasEm(10, 0.4);
    const depois = placasEm(12, 0.4);
    const media = antes.reduce((s, p, i) => s + andou(p.cantos[0], depois[i]!.cantos[0]), 0) / antes.length;
    expect(media).toBeGreaterThan(0.1);
    expect(placasEm(10, 0.4)).toEqual(antes);
  });
});
