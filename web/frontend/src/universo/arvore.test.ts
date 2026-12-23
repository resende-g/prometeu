import { describe, expect, it } from "vitest";
import type { NoGrafo, RespostaGrafo } from "../grafo/tipos";
import { CHAO, MAX_NIVEL, montarArvore } from "./arvore";

const no = (id: string, pasta: string | null): NoGrafo =>
  ({ id, tipo: pasta === null ? "tag" : "documento", titulo: id, tags: [], resumo: "", grau: 0, pasta }) as unknown as NoGrafo;
const grafo = (nos: NoGrafo[]): RespostaGrafo => ({ nos, arestas: [] }) as unknown as RespostaGrafo;

const VAULT = grafo([
  no("solta", ""),
  no("d1", "Direito"),
  no("d2", "Direito/Civil"),
  no("d3", "Direito/Civil"),
  no("r1", "Receitas"),
  no("t1", null),
]);

describe("árvore", () => {
  it("o vault é o caule e cada pasta, um galho que nasce do galho de cima", () => {
    const a = montarArvore(VAULT);
    expect(a.galhos.map((g) => [g.pasta, g.nivel, g.notas])).toEqual([
      ["", 0, 5],
      ["Direito", 1, 3],
      ["Direito/Civil", 2, 2],
      ["Receitas", 1, 1],
    ]);
    const [caule, direito, civil] = a.galhos;
    const perto = (p: { x: number; y: number; z: number }, g: typeof caule) =>
      Math.min(...g!.pontos.map((q) => Math.hypot(p.x - q.x, p.y - q.y, p.z - q.z)));
    expect(perto(direito!.pontos[0]!, caule)).toBeLessThan(0.06);
    expect(perto(civil!.pontos[0]!, direito)).toBeLessThan(0.06);
    // Do pé para a ponta afina, e o filho é mais fino que o pai.
    expect(caule!.pontos[0]!.grossura).toBeGreaterThan(caule!.pontos.at(-1)!.grossura);
    expect(direito!.pontos[0]!.grossura).toBeLessThan(caule!.pontos[0]!.grossura);
  });

  it("toda nota vira folha; a solta sai do caule e a tag cai no chão", () => {
    const a = montarArvore(VAULT);
    expect(new Set(a.folhas.keys())).toEqual(new Set(VAULT.nos.map((n) => n.id)));
    expect(a.ramos.map((r) => r.id)).not.toContain("t1");
    expect(a.folhas.get("t1")!.y).toBeCloseTo(CHAO + 0.02);
    const solta = a.ramos.find((r) => r.id === "solta")!;
    expect(Math.min(...a.galhos[0]!.pontos.map((p) => Math.hypot(p.x - solta.de.x, p.y - solta.de.y)))).toBeLessThan(0.06);
  });

  it("sai igual para o mesmo vault, em qualquer ordem", () => {
    expect(montarArvore(grafo([...VAULT.nos].reverse())).folhas).toEqual(montarArvore(VAULT).folhas);
  });

  it("aguenta vault vazio, pasta única e pasta funda sem perder nota", () => {
    expect(montarArvore(grafo([])).folhas.size).toBe(0);
    const unica = montarArvore(grafo([no("a", "Tudo/Mesmo"), no("b", "Tudo/Mesmo")]));
    expect(unica.galhos).toHaveLength(1);
    const funda = montarArvore(grafo([no("x", ""), no("y", "a/b/c/d/e/f/g"), no("z", "a")]));
    expect(Math.max(...funda.galhos.map((g) => g.nivel))).toBe(MAX_NIVEL);
    expect(funda.folhas.has("y")).toBe(true);
    for (const p of funda.folhas.values()) expect(Number.isFinite(p.x + p.y + p.z)).toBe(true);
  });
});
