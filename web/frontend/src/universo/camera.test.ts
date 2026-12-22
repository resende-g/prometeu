import { describe, expect, it } from "vitest";
import { CAMERA_INICIAL, ZOOM_MAXIMO, ZOOM_MINIMO, aplicarCamera, aproximar, cameraParada, mover, zoomEm } from "./camera";

const G = { cx: 400, cy: 300, raio: 200, inclinacao: 0.5 };

describe("zoom do cosmos", () => {
  it("mantém parado o ponto sob o mouse", () => {
    const naTela = (z: ReturnType<typeof zoomEm>, x: number, y: number) => {
      const g = aplicarCamera(G, z, 800, 600);
      return { x: g.cx + x * g.raio, y: g.cy + y * g.raio };
    };
    const antes = naTela(CAMERA_INICIAL, 0.5, 0.25);
    const depois = naTela(zoomEm(CAMERA_INICIAL, 1.5, antes.x, antes.y, 800, 600), 0.5, 0.25);
    expect(depois.x).toBeCloseTo(antes.x);
    expect(depois.y).toBeCloseTo(antes.y);
  });

  it("para nos limites e não deixa a tela vazia", () => {
    let c = CAMERA_INICIAL;
    for (let i = 0; i < 40; i++) c = zoomEm(c, 1.35, 400, 300, 800, 600);
    expect(c.zoom).toBe(ZOOM_MAXIMO);
    for (let i = 0; i < 60; i++) c = zoomEm(c, 1 / 1.35, 400, 300, 800, 600);
    expect(c.zoom).toBe(ZOOM_MINIMO);
    expect(mover(CAMERA_INICIAL, 1e6, -1e6, 800, 600)).toEqual({ zoom: 1, x: 360, y: -270 });
  });

  it("chega ao alvo e reconhece o enquadramento inicial", () => {
    const alvo = { zoom: 2, x: 50, y: 0 };
    let c = CAMERA_INICIAL;
    for (let i = 0; i < 200; i++) c = aproximar(c, alvo, 0.2);
    expect(c).toBe(alvo);
    expect(aproximar(CAMERA_INICIAL, alvo, 1)).toBe(alvo);
    expect(cameraParada(CAMERA_INICIAL)).toBe(true);
    expect(cameraParada(alvo)).toBe(false);
  });
});
