import type Graph from "graphology";
import { useEffect, useMemo } from "react";
import { construirGrafo } from "../grafo/modelo";
import type { RespostaGrafo } from "../grafo/tipos";

export interface TrabalhadorLayout {
  postMessage: (mensagem: unknown) => void;
  terminate: () => void;
  set onmessage(f: (e: { data: unknown }) => void);
}

export type CriarTrabalhador = () => TrabalhadorLayout;

/** O Worker real do Vite; o ForceAtlas2 roda lá dentro, nunca na main thread. */
export const criarTrabalhadorPadrao: CriarTrabalhador = () =>
  new Worker(new URL("../workers/forceatlas2.worker.ts", import.meta.url), {
    type: "module",
  }) as unknown as TrabalhadorLayout;

interface Resposta {
  posicoes: Record<string, { x: number; y: number }>;
}

function ehResposta(d: unknown): d is Resposta {
  return typeof d === "object" && d !== null && "posicoes" in d;
}

/** Envia o grafo ao worker e aplica as posições devolvidas. Retorna a função que encerra o worker. */
export function iniciarLayout(
  grafo: Graph,
  criar: CriarTrabalhador,
  aoAplicar: () => void,
): () => void {
  const worker = criar();
  worker.onmessage = (e) => {
    if (!ehResposta(e.data)) return;
    for (const [id, p] of Object.entries(e.data.posicoes)) {
      if (!grafo.hasNode(id)) continue;
      grafo.setNodeAttribute(id, "x", p.x);
      grafo.setNodeAttribute(id, "y", p.y);
    }
    aoAplicar();
  };
  worker.postMessage({
    nos: grafo.mapNodes((id, a) => ({ id, x: a.x as number, y: a.y as number })),
    arestas: grafo.mapEdges((_e, _a, o, d) => [o, d]),
    iteracoes: 300,
  });
  return () => worker.terminate();
}

/** Constrói o grafo graphology da resposta da API. */
export function useGrafo(dados: RespostaGrafo): Graph {
  return useMemo(() => construirGrafo(dados), [dados]);
}

/** Roda o layout em worker enquanto o componente estiver montado. */
export function useLayout(
  grafo: Graph,
  aoAplicar: () => void,
  criar: CriarTrabalhador = criarTrabalhadorPadrao,
): void {
  useEffect(() => {
    if (grafo.order === 0 || typeof Worker === "undefined") return;
    return iniciarLayout(grafo, criar, aoAplicar);
  }, [grafo, criar, aoAplicar]);
}
