// Enquadramento do Universo na abertura: a mesma cena do aplicativo, vista mais de perto.

import type { Geometria } from "../../web/frontend/src/universo/cena";

/** Até esta largura o texto da abertura fica embaixo do núcleo, e não ao lado. */
export const LARGURA_EMPILHADA = 900;

/**
 * O núcleo tem 4,8% do raio do céu (desenho.ts): com o raio maior que a tela, a esfera de Dyson
 * cresce, as órbitas saem pelas bordas e as notas continuam à mesma distância umas das outras.
 */
export function enquadrarAbertura(largura: number, altura: number): Geometria {
  if (largura <= LARGURA_EMPILHADA) {
    return {
      cx: largura / 2,
      cy: Math.min(altura * 0.25, 215),
      raio: Math.min(1500, Math.max(1150, largura * 2.4)),
      inclinacao: 0.3,
    };
  }
  return {
    cx: largura * 0.71,
    cy: altura * 0.47,
    raio: Math.min(3000, Math.max(1900, largura * 1.65)),
    inclinacao: 0.3,
  };
}
