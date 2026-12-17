import { calcularLayout, type EntradaLayout } from "../grafo/layout";

// Worker do ForceAtlas2: recebe nós e arestas, devolve posições. Sem rede, sem acesso ao DOM.
interface Pedido extends EntradaLayout {
  iteracoes?: number;
}

const escopo = self as unknown as {
  onmessage: ((e: { data: Pedido }) => void) | null;
  postMessage: (m: unknown) => void;
};

escopo.onmessage = (e) => {
  const { iteracoes, ...entrada } = e.data;
  escopo.postMessage({ posicoes: calcularLayout(entrada, iteracoes ?? 300) });
};
