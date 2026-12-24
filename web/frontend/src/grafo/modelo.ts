import Graph from "graphology";
import type { Filtros, RespostaGrafo, TipoNo } from "./tipos";

// Cores por tipo: os mesmos valores de --node-* em tokens.css (o sigma desenha em WebGL e não lê
// CSS). Tons de osso, brasa, fogo e aço da arte-mestra, todos ≥ 3:1 sobre o fundo preto.
export const COR_TIPO: Record<TipoNo, string> = {
  documento: "#EBD5B3",
  secao: "#B8A486",
  trecho: "#8F8170",
  norma: "#F23A3A",
  julgado: "#FF7A66",
  orgao: "#E8915A",
  obra: "#D9A15B",
  pessoa: "#C9472F",
  tag: "#A39B93",
  url: "#77716A",
};

/** Cor dos rótulos dos nós: osso sobre o fundo preto. */
export const COR_ROTULO = "#EBD5B3";
/** Fundo do nome do nó sob o mouse. */
export const COR_FUNDO_ROTULO = "#1D1815";

export const ROTULO_TIPO: Record<TipoNo, string> = {
  documento: "Documento",
  secao: "Seção",
  trecho: "Trecho",
  norma: "Norma",
  julgado: "Julgado",
  orgao: "Órgão",
  obra: "Obra",
  pessoa: "Pessoa",
  tag: "Tag",
  url: "URL",
};

export const TIPOS_NO = Object.keys(ROTULO_TIPO) as TipoNo[];

// Esmaecido e arestas: aço quase apagado, que recua para o preto.
const COR_DESMAIADA = "#34302C";

/** Remove caixa e acentos para comparar textos. */
export function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
}

export function construirGrafo(dados: RespostaGrafo): Graph {
  const grafo = new Graph({ type: "undirected", multi: true });
  const total = Math.max(dados.nos.length, 1);
  dados.nos.forEach((no, i) => {
    // Disposição circular determinística: o ForceAtlas2 parte dela (sem aleatório).
    const angulo = (2 * Math.PI * i) / total;
    grafo.addNode(no.id, {
      label: no.titulo,
      tituloBase: no.titulo,
      corBase: COR_TIPO[no.tipo],
      tipo: no.tipo,
      tags: no.tags ?? [],
      size: 4 + Math.min(Math.sqrt(no.grau), 10),
      color: COR_TIPO[no.tipo],
      x: Math.cos(angulo) * 10,
      y: Math.sin(angulo) * 10,
    });
  });
  for (const a of dados.arestas) {
    if (!grafo.hasNode(a.origem) || !grafo.hasNode(a.destino)) continue;
    grafo.addEdge(a.origem, a.destino, {
      tipo: a.tipo,
      size: 0.5 + a.intensidade * 2,
      color: COR_DESMAIADA,
    });
  }
  return grafo;
}

export function vizinhosDe(grafo: Graph, id: string): Set<string> {
  return grafo.hasNode(id) ? new Set(grafo.neighbors(id)) : new Set();
}

export function tagsDisponiveis(dados: RespostaGrafo): string[] {
  const tags = new Set<string>();
  for (const no of dados.nos) for (const t of no.tags ?? []) tags.add(t);
  return [...tags].sort((a, b) => a.localeCompare(b, "pt-BR"));
}

export function nosVisiveis(dados: RespostaGrafo, filtros: Filtros): Set<string> {
  const saida = new Set<string>();
  for (const no of dados.nos) {
    if (filtros.tiposOcultos.has(no.tipo)) continue;
    if (filtros.tag !== null) {
      const daTag = no.tipo === "tag" && no.titulo === filtros.tag;
      if (!daTag && !(no.tags ?? []).includes(filtros.tag)) continue;
    }
    saida.add(no.id);
  }
  return saida;
}

export function buscarNos(dados: RespostaGrafo, texto: string): Set<string> {
  const alvo = normalizar(texto);
  const saida = new Set<string>();
  if (alvo === "") return saida;
  for (const no of dados.nos) if (normalizar(no.titulo).includes(alvo)) saida.add(no.id);
  return saida;
}

export interface ContextoVisual {
  grafo: Graph;
  visiveis: ReadonlySet<string>;
  hover: string | null;
  busca: ReadonlySet<string>;
  /** Vizinhos do nó em hover, calculados uma vez por hover (não uma vez por nó desenhado). */
  vizinhosHover?: ReadonlySet<string>;
  /** Grafos grandes: o hover só destaca; não esmaece nem esconde o resto (evita reprocessar 10⁴ nós). */
  modoLeve?: boolean;
}

/** Acima disto o hover usa o modo leve (LOD de I13). */
export const LIMITE_MODO_LEVE = 2000;

export interface EstadoVisual {
  hidden: boolean;
  destaque: boolean;
  esmaecido: boolean;
}

export function estadoVisual(id: string, ctx: ContextoVisual): EstadoVisual {
  if (!ctx.visiveis.has(id)) return { hidden: true, destaque: false, esmaecido: false };
  if (ctx.hover !== null) {
    const vizinhos = ctx.vizinhosHover ?? vizinhosDe(ctx.grafo, ctx.hover);
    const destaque = id === ctx.hover || vizinhos.has(id);
    return { hidden: false, destaque, esmaecido: !destaque && ctx.modoLeve !== true };
  }
  if (ctx.busca.size > 0) {
    const destaque = ctx.busca.has(id);
    return { hidden: false, destaque, esmaecido: !destaque };
  }
  return { hidden: false, destaque: false, esmaecido: false };
}

export { COR_DESMAIADA };

/**
 * Grava a aparência (hidden/cor/rótulo/zIndex) nos atributos do graphology, em um evento por tipo.
 * O sigma 4 trata `nodeReducer`/`edgeReducer` como dependentes do estado do grafo e reaplica todos
 * os nós e arestas a cada zoom, pan e hover; por atributos, o zoom e o pan custam só a GPU.
 */
export function aplicarEstadoVisual(grafo: Graph, ctx: ContextoVisual): void {
  grafo.updateEachNodeAttributes(
    (id, a) => {
      const e = estadoVisual(id, ctx);
      return {
        ...a,
        hidden: e.hidden,
        color: e.esmaecido ? COR_DESMAIADA : a.corBase,
        label: e.esmaecido ? "" : a.tituloBase,
        zIndex: e.destaque ? 1 : 0,
      };
    },
    { attributes: ["hidden", "color", "label", "zIndex"] },
  );
  const ativo = ctx.hover;
  grafo.updateEachEdgeAttributes(
    (_aresta, a, origem, destino) => {
      const oculta = !ctx.visiveis.has(origem) || !ctx.visiveis.has(destino);
      const toca = ativo !== null && (origem === ativo || destino === ativo);
      // Na árvore, a madeira fica sempre à vista e as ligações só aparecem na nota em foco.
      if (a.tipo === "galho") return { ...a, hidden: oculta };
      if (a.tipo === "ligacao") return { ...a, hidden: oculta || !toca };
      return { ...a, hidden: oculta || (ativo !== null && !toca && ctx.modoLeve !== true) };
    },
    { attributes: ["hidden"] },
  );
}
