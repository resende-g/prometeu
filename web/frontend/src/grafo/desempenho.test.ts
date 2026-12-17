// @vitest-environment node
import { describe, expect, it } from "vitest";
import { GRAFO_EXEMPLO } from "./exemplo";
import { readFileSync } from "node:fs";
import {
  aplicarEstadoVisual,
  COR_DESMAIADA,
  construirGrafo,
  estadoVisual,
  LIMITE_MODO_LEVE,
  vizinhosDe,
} from "./modelo";
import { aplicarPosicoes } from "../hooks/useGrafo";

const grafo = construirGrafo(GRAFO_EXEMPLO);
const visiveis = new Set(grafo.nodes());

describe("hover em grafos grandes (I13)", () => {
  it("o limite do modo leve fica abaixo de 10 mil nós", () => {
    expect(LIMITE_MODO_LEVE).toBeLessThan(10_000);
  });

  it("no modo leve o hover não esmaece os outros nós", () => {
    const base = { grafo, visiveis, hover: "d1", busca: new Set<string>() };
    expect(estadoVisual("n2", { ...base }).esmaecido).toBe(true);
    expect(estadoVisual("n2", { ...base, modoLeve: true }).esmaecido).toBe(false);
  });

  it("o hover continua destacando o nó e os vizinhos no modo leve", () => {
    const ctx = { grafo, visiveis, hover: "d1", busca: new Set<string>(), modoLeve: true };
    expect(estadoVisual("d1", ctx).destaque).toBe(true);
    for (const v of vizinhosDe(grafo, "d1")) expect(estadoVisual(v, ctx).destaque).toBe(true);
  });

  it("usa os vizinhos já calculados em vez de recalcular por nó", () => {
    const ctx = {
      grafo,
      visiveis,
      hover: "d1",
      busca: new Set<string>(),
      vizinhosHover: new Set(["u1"]),
    };
    expect(estadoVisual("u1", ctx).destaque).toBe(true);
    expect(estadoVisual("n1", ctx).destaque).toBe(false);
  });
});

describe("aplicação do layout em lote (I13)", () => {
  it("aplica todas as posições com um único evento do grafo, não um por nó", () => {
    const g = construirGrafo(GRAFO_EXEMPLO);
    let porNo = 0;
    let emLote = 0;
    g.on("nodeAttributesUpdated", () => (porNo += 1));
    g.on("eachNodeAttributesUpdated", () => (emLote += 1));
    const posicoes = Object.fromEntries(g.nodes().map((id, i) => [id, { x: i, y: -i }]));
    aplicarPosicoes(g, posicoes);
    expect(porNo).toBe(0);
    expect(emLote).toBe(1);
    expect(g.getNodeAttribute("n1", "x")).toBe(g.nodes().indexOf("n1"));
  });

  it("ignora posições de nós que não existem mais", () => {
    const g = construirGrafo(GRAFO_EXEMPLO);
    expect(() => aplicarPosicoes(g, { fantasma: { x: 1, y: 1 } })).not.toThrow();
  });
});

describe("aparência por atributos, sem reducers (I13)", () => {
  const base = { visiveis, hover: null as string | null, busca: new Set<string>() };

  it("o sigma com nodeReducer/edgeReducer reprocessa todos os nós a cada zoom e hover", () => {
    // O sigma 4 trata qualquer reducer como dependente do estado do grafo e reaplica 10⁴ nós
    // + 2·10⁴ arestas a cada quadro de zoom/pan. A aparência vai nos atributos do graphology.
    const fonteGrafo = readFileSync(new URL("../components/Grafo.tsx", import.meta.url), "utf-8");
    expect(fonteGrafo).not.toMatch(/nodeReducer|edgeReducer/);
  });

  it("aplicarEstadoVisual esmaece e esconde pelos atributos do nó", () => {
    const g = construirGrafo(GRAFO_EXEMPLO);
    aplicarEstadoVisual(g, { ...base, grafo: g, hover: "d1", visiveis: new Set(g.nodes()) });
    expect(g.getNodeAttribute("d1", "zIndex")).toBe(1);
    expect(g.getNodeAttribute("n2", "color")).toBe(COR_DESMAIADA);
    expect(g.getNodeAttribute("n2", "label")).toBe("");
    aplicarEstadoVisual(g, { ...base, grafo: g, visiveis: new Set(g.nodes()) });
    expect(g.getNodeAttribute("n2", "color")).toBe(g.getNodeAttribute("n2", "corBase"));
    expect(g.getNodeAttribute("n2", "label")).toBe(g.getNodeAttribute("n2", "tituloBase"));
  });

  it("aplicarEstadoVisual esconde arestas com ponta oculta e as fora do hover", () => {
    const g = construirGrafo(GRAFO_EXEMPLO);
    const sem = new Set(g.nodes());
    sem.delete("u1");
    aplicarEstadoVisual(g, { ...base, grafo: g, visiveis: sem });
    const [aU] = g.edges("d1", "u1");
    expect(g.getEdgeAttribute(aU, "hidden")).toBe(true);
    aplicarEstadoVisual(g, { ...base, grafo: g, hover: "d1", visiveis: new Set(g.nodes()) });
    const [aFora] = g.edges("d2", "n2");
    const [aDentro] = g.edges("d1", "n1");
    expect(g.getEdgeAttribute(aFora, "hidden")).toBe(true);
    expect(g.getEdgeAttribute(aDentro, "hidden")).toBe(false);
  });

  it("aplicarEstadoVisual emite um evento em lote por tipo, não um por elemento", () => {
    const g = construirGrafo(GRAFO_EXEMPLO);
    let unitarios = 0;
    g.on("nodeAttributesUpdated", () => (unitarios += 1));
    g.on("edgeAttributesUpdated", () => (unitarios += 1));
    aplicarEstadoVisual(g, { ...base, grafo: g, visiveis: new Set(g.nodes()) });
    expect(unitarios).toBe(0);
  });

  it("no modo leve o hover não esconde as arestas alheias", () => {
    const g = construirGrafo(GRAFO_EXEMPLO);
    const ctx = { ...base, grafo: g, visiveis: new Set(g.nodes()), hover: "d1", modoLeve: true };
    aplicarEstadoVisual(g, ctx);
    const [aFora] = g.edges("d2", "n2");
    expect(g.getEdgeAttribute(aFora, "hidden")).toBe(false);
    expect(g.getNodeAttribute("n2", "color")).toBe(g.getNodeAttribute("n2", "corBase"));
  });
});
