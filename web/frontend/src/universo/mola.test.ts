import { describe, expect, it } from "vitest";
import { avancarMolas, parado, passoDaMola, type Deslocamento } from "./mola";

describe("mola de arrastar e soltar", () => {
  it("a nota solta volta ao lugar em menos de um segundo e meio", () => {
    let d: Deslocamento = { dx: 120, dy: -80, vx: 0, vy: 0 };
    let t = 0;
    while (!parado(d) && t < 3) {
      d = passoDaMola(d, 1 / 60);
      t += 1 / 60;
    }
    expect(parado(d)).toBe(true);
    expect(t).toBeLessThan(1.5);
  });

  it("um quadro longo não faz a mola explodir", () => {
    const d = passoDaMola({ dx: 100, dy: 0, vx: 0, vy: 0 }, 5);
    expect(Math.abs(d.dx)).toBeLessThan(100);
  });

  it("a nota segurada não anda; as paradas saem do mapa", () => {
    const molas = new Map<string, Deslocamento>([
      ["segura", { dx: 50, dy: 50, vx: 0, vy: 0 }],
      ["quase", { dx: 0.01, dy: 0, vx: 0, vy: 0 }],
      ["solta", { dx: 40, dy: 0, vx: 0, vy: 0 }],
    ]);
    avancarMolas(molas, "segura", 1 / 60);
    expect(molas.get("segura")).toEqual({ dx: 50, dy: 50, vx: 0, vy: 0 });
    expect(molas.has("quase")).toBe(false);
    expect(molas.get("solta")!.dx).toBeLessThan(40);
  });
});
