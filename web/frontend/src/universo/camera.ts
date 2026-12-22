// Zoom e deslocamento do cosmos: geometria pura, igual para o universo, o cérebro e a árvore.

import type { Geometria } from "./cena";

export interface Camera {
  zoom: number;
  /** Deslocamento do centro da tela, em pixels CSS. */
  x: number;
  y: number;
}

export const CAMERA_INICIAL: Camera = { zoom: 1, x: 0, y: 0 };
export const ZOOM_MINIMO = 0.5;
export const ZOOM_MAXIMO = 8;
/** Um clique em + ou −. */
export const PASSO_ZOOM = 1.35;

export function cameraParada(c: Camera): boolean {
  return Math.abs(c.zoom - 1) < 0.01 && Math.abs(c.x) < 1 && Math.abs(c.y) < 1;
}

function limitar(c: Camera, largura: number, altura: number): Camera {
  // O centro do desenho nunca se afasta tanto que a tela fique vazia.
  const mx = largura * 0.45 * Math.max(1, c.zoom);
  const my = altura * 0.45 * Math.max(1, c.zoom);
  return { zoom: c.zoom, x: Math.max(-mx, Math.min(mx, c.x)), y: Math.max(-my, Math.min(my, c.y)) };
}

/** Aproxima (fator > 1) ou afasta mantendo parado o ponto `(px, py)` da tela. */
export function zoomEm(c: Camera, fator: number, px: number, py: number, largura: number, altura: number): Camera {
  const zoom = Math.max(ZOOM_MINIMO, Math.min(ZOOM_MAXIMO, c.zoom * fator));
  const razao = zoom / c.zoom;
  const dx = px - largura / 2;
  const dy = py - altura / 2;
  return limitar({ zoom, x: dx - (dx - c.x) * razao, y: dy - (dy - c.y) * razao }, largura, altura);
}

export function mover(c: Camera, dx: number, dy: number, largura: number, altura: number): Camera {
  return limitar({ zoom: c.zoom, x: c.x + dx, y: c.y + dy }, largura, altura);
}

/** Aproximação suave até o alvo; `passo` de 0 (parado) a 1 (chega já). */
export function aproximar(de: Camera, ate: Camera, passo: number): Camera {
  if (passo >= 1 || (Math.abs(ate.zoom - de.zoom) < 0.001 && Math.hypot(ate.x - de.x, ate.y - de.y) < 0.2)) return ate;
  const ir = (a: number, b: number) => a + (b - a) * passo;
  return { zoom: ir(de.zoom, ate.zoom), x: ir(de.x, ate.x), y: ir(de.y, ate.y) };
}

export function aplicarCamera(g: Geometria, c: Camera, largura: number, altura: number): Geometria {
  return {
    ...g,
    cx: largura / 2 + (g.cx - largura / 2) * c.zoom + c.x,
    cy: altura / 2 + (g.cy - altura / 2) * c.zoom + c.y,
    raio: g.raio * c.zoom,
  };
}
