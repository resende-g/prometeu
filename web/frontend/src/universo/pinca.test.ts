import { describe, expect, it } from "vitest";
import { Pinca } from "./pinca";

describe("Pinça", () => {
  it("um dedo só não é pinça", () => {
    const p = new Pinca();
    expect(p.descer(1, { x: 0, y: 0 })).toBe(false);
    expect(p.mover(1, { x: 50, y: 0 })).toBeNull();
    expect(p.soltar(1)).toBe(false);
  });

  it("afastar os dedos aproxima, em volta do meio deles", () => {
    const p = new Pinca();
    p.descer(1, { x: 100, y: 100 });
    expect(p.descer(2, { x: 200, y: 100 })).toBe(true);
    expect(p.mover(2, { x: 300, y: 100 })).toEqual({ fator: 2, x: 200, y: 100, dx: 50, dy: 0 });
  });

  it("dedos juntos só arrastam", () => {
    const p = new Pinca();
    p.descer(1, { x: 0, y: 0 });
    p.descer(2, { x: 100, y: 0 });
    p.mover(1, { x: 0, y: 40 });
    const passo = p.mover(2, { x: 100, y: 40 })!;
    expect(passo.dy).toBe(20);
    expect(passo.y).toBe(40);
  });

  it("dedos colados não dão salto, e o terceiro dedo não conta", () => {
    const p = new Pinca();
    p.descer(1, { x: 10, y: 10 });
    p.descer(2, { x: 10, y: 10 });
    expect(p.mover(2, { x: 12, y: 10 })!.fator).toBe(1);
    p.descer(3, { x: 500, y: 500 });
    expect(p.mover(3, { x: 600, y: 600 })).toBeNull();
  });

  it("soltar um dos dois avisa que era pinça; o que ficou volta a ser um dedo", () => {
    const p = new Pinca();
    p.descer(1, { x: 0, y: 0 });
    p.descer(2, { x: 100, y: 0 });
    expect(p.soltar(2)).toBe(true);
    expect(p.ativa).toBe(false);
    expect(p.soltar(1)).toBe(false);
  });
});
