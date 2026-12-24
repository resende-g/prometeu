import type Graph from "graphology";
import { useEffect, useMemo, useRef } from "react";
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

/**
 * Aplica as posições num único lote: um evento do graphology para o grafo todo, em vez de
 * 2 × N `setNodeAttribute` (cada um agendava reprocessamento no sigma: ~10 s com 10⁴ nós).
 */
export function aplicarPosicoes(grafo: Graph, posicoes: Resposta["posicoes"]): void {
  grafo.updateEachNodeAttributes(
    (id, atributos) => {
      const p = posicoes[id];
      return p === undefined ? atributos : { ...atributos, x: p.x, y: p.y };
    },
    { attributes: ["x", "y"] },
  );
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
    aplicarPosicoes(grafo, e.data.posicoes);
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

/**
 * Roda o layout em worker enquanto o componente estiver montado e a rede, à vista. Cada grafo é
 * disposto uma vez: voltar da árvore para a rede encontra os nós onde estavam.
 */
export function useLayout(
  grafo: Graph,
  aoAplicar: () => void,
  criar: CriarTrabalhador = criarTrabalhadorPadrao,
  ligado = true,
): void {
  const pronto = useRef<Graph | null>(null);
  useEffect(() => {
    if (!ligado || pronto.current === grafo || grafo.order === 0 || typeof Worker === "undefined") return;
    return iniciarLayout(grafo, criar, () => {
      pronto.current = grafo;
      aoAplicar();
    });
  }, [grafo, criar, aoAplicar, ligado]);
}
