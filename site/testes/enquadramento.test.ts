import { describe, expect, it } from "vitest";
import { LARGURA_EMPILHADA, enquadrarAbertura } from "../src/enquadramento";

// A mesma proporção de RAIO_NUCLEO em universo/desenho.ts.
const RAIO_NUCLEO = 0.048;
const nucleo = (largura: number, altura: number) => {
  const g = enquadrarAbertura(largura, altura);
  return { ...g, r: g.raio * RAIO_NUCLEO };
};

describe("enquadramento da abertura", () => {
  it.each([[320, 640], [390, 844], [768, 1024], [1024, 768], [1360, 850], [2560, 1300]])(
    "a esfera cabe inteira em %i × %i",
    (largura, altura) => {
      const n = nucleo(largura, altura);
      expect(n.cx - n.r).toBeGreaterThan(0);
      expect(n.cx + n.r).toBeLessThan(largura);
      expect(n.cy - n.r).toBeGreaterThan(70); // abaixo da barra do topo
      expect(n.cy + n.r).toBeLessThan(altura);
    },
  );

  it("ao lado do texto na tela larga e acima dele na estreita", () => {
    expect(enquadrarAbertura(LARGURA_EMPILHADA + 1, 800).cx).toBeGreaterThan((LARGURA_EMPILHADA + 1) / 2);
    const estreita = nucleo(390, 844);
    expect(estreita.cx).toBe(195);
    expect(estreita.cy + estreita.r).toBeLessThan(336); // 21rem: onde o texto começa
  });
});
