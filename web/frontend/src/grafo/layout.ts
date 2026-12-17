import Graph from "graphology";
import forceAtlas2 from "graphology-layout-forceatlas2";

// Só o worker (workers/forceatlas2.worker.ts) importa este módulo: a main thread nunca o carrega.

export interface EntradaLayout {
  nos: readonly { id: string; x: number; y: number }[];
  arestas: readonly (readonly [string, string])[];
}

export type Posicoes = Record<string, { x: number; y: number }>;

export function calcularLayout(entrada: EntradaLayout, iteracoes: number): Posicoes {
  const grafo = new Graph({ type: "undirected", multi: true });
  for (const n of entrada.nos) grafo.addNode(n.id, { x: n.x, y: n.y });
  for (const [o, d] of entrada.arestas) {
    if (grafo.hasNode(o) && grafo.hasNode(d)) grafo.addEdge(o, d);
  }
  const ajustes = forceAtlas2.inferSettings(grafo);
  forceAtlas2.assign(grafo, { iterations: iteracoes, settings: ajustes });
  const saida: Posicoes = {};
  grafo.forEachNode((id, a) => {
    saida[id] = { x: a.x as number, y: a.y as number };
  });
  return saida;
}
