import { describe, expect, it } from "vitest";
import { GRAFO_EXEMPLO } from "../grafo/exemplo";
import { montarCena } from "./cena";
import { LOBOS, gerarCerebro, geometriaNeural, loboDaOrbita, posicoesNeurais, projetarNeural } from "./neural";

describe("cérebro de pontos", () => {
  it("a poeira é determinística e cabe no desenho do cérebro", () => {
    const a = gerarCerebro(800);
    expect(a).toEqual(gerarCerebro(800));
    for (const p of a) {
      expect(Math.abs(p.x)).toBeLessThan(0.65);
      expect(p.y).toBeGreaterThan(-0.75);
      expect(p.y).toBeLessThan(0.55);
      expect(Math.abs(p.z)).toBeLessThan(0.75);
    }
    // os dois hemisférios e o tronco aparecem
    expect(a.some((p) => p.x < -0.3)).toBe(true);
    expect(a.some((p) => p.x > 0.3)).toBe(true);
    expect(a.some((p) => p.y < -0.5)).toBe(true);
  });

  it("cada nota tem lugar no lobo da sua órbita", () => {
    const cena = montarCena(GRAFO_EXEMPLO, "tipo");
    const pos = posicoesNeurais(cena);
    expect(pos.size).toBe(cena.estrelas.length);
    expect(posicoesNeurais(cena)).toEqual(pos);
    expect(loboDaOrbita(0)).toEqual({ lobo: "frontal", variante: 0 });
    expect(loboDaOrbita(4)).toEqual({ lobo: "cerebelo", variante: 0 });
    expect(loboDaOrbita(6)).toEqual({ lobo: LOBOS[1], variante: 1 });
    // documentos (órbita 0) ficam na frente do cérebro, no lobo frontal
    const docs = cena.estrelas.filter((e) => e.orbita === 0).map((e) => pos.get(e.id)!);
    expect(docs.every((p) => p.z > 0)).toBe(true);
  });

  it("a projeção cabe na tela e gira com o tempo", () => {
    const g = geometriaNeural(1200, 800);
    const p = { x: 0.3, y: 0.1, z: 0.4 };
    const a = projetarNeural(p, 0, g);
    const b = projetarNeural(p, 5, g);
    for (const q of [a, b]) {
      expect(q.x).toBeGreaterThan(0);
      expect(q.x).toBeLessThan(1200);
      expect(q.y).toBeGreaterThan(0);
      expect(q.y).toBeLessThan(800);
    }
    expect(a.x).not.toBeCloseTo(b.x);
  });
});
