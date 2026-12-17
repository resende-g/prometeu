import Graph from "graphology";
import type { Filtros, RespostaGrafo, TipoNo } from "./tipos";

// Cores por tipo: paleta do projeto (tokens.css), escolhidas para contrastar com o vidro claro.
export const COR_TIPO: Record<TipoNo, string> = {
  documento: "#237D31",
  secao: "#43A046",
  trecho: "#81C784",
  norma: "#2194F3",
  julgado: "#E53835",
  orgao: "#FBC02D",
  obra: "#263238",
  pessoa: "#717171",
  tag: "#28CB8B",
  url: "#89939E",
};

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

const COR_DESMAIADA = "#ABBED1";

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
}

export interface EstadoVisual {
  hidden: boolean;
  destaque: boolean;
  esmaecido: boolean;
}

export function estadoVisual(id: string, ctx: ContextoVisual): EstadoVisual {
  if (!ctx.visiveis.has(id)) return { hidden: true, destaque: false, esmaecido: false };
  if (ctx.hover !== null) {
    const destaque = id === ctx.hover || vizinhosDe(ctx.grafo, ctx.hover).has(id);
    return { hidden: false, destaque, esmaecido: !destaque };
  }
  if (ctx.busca.size > 0) {
    const destaque = ctx.busca.has(id);
    return { hidden: false, destaque, esmaecido: !destaque };
  }
  return { hidden: false, destaque: false, esmaecido: false };
}

export { COR_DESMAIADA };
