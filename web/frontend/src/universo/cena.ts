// Cena do Universo: geometria pura (sem DOM), para o canvas desenhar e os testes conferirem.
//
// Cada nó do grafo vira uma estrela numa órbita; a órbita é o grupo (tipo de nó ou pasta do
// vault). O ângulo de cada estrela vem de um hash do id: a mesma nota fica sempre no mesmo
// lugar do céu, entre sessões e entre máquinas. Nada aqui é aleatório.

import { normalizar } from "../grafo/modelo";
import type { NoGrafo, RespostaGrafo, TipoNo } from "../grafo/tipos";

export type Agrupamento = "tipo" | "pasta";

export interface Orbita {
  chave: string;
  nome: string;
  /** Raio relativo ao raio máximo do céu (0 a 1). */
  raio: number;
  estrelas: number;
}

export interface Estrela {
  id: string;
  titulo: string;
  tipo: TipoNo;
  pasta: string | null;
  grau: number;
  orbita: number;
  /** Ângulo inicial, em radianos. */
  angulo: number;
  /** Raio relativo, já com o pequeno desvio que dá espessura ao anel. */
  raio: number;
  /** 0 a 1: as mais ligadas brilham mais. */
  brilho: number;
}

export interface Cena {
  orbitas: readonly Orbita[];
  estrelas: readonly Estrela[];
  porId: ReadonlyMap<string, Estrela>;
  vizinhos: ReadonlyMap<string, readonly string[]>;
}

/** Ordem do centro para fora quando o céu é agrupado por tipo. */
export const ORDEM_TIPOS: readonly TipoNo[] = [
  "documento",
  "secao",
  "trecho",
  "norma",
  "julgado",
  "orgao",
  "obra",
  "pessoa",
  "tag",
  "url",
];

export const NOME_ORBITA_TIPO: Record<TipoNo, string> = {
  documento: "Documentos",
  secao: "Seções",
  trecho: "Trechos",
  norma: "Normas",
  julgado: "Julgados",
  orgao: "Órgãos",
  obra: "Obras",
  pessoa: "Pessoas",
  tag: "Tags",
  url: "Links",
};

/** Acima disto as pastas menores juntam-se numa órbita só, para o céu continuar legível. */
export const MAX_ORBITAS = 9;
const RAIO_INTERNO = 0.3;
const ESPESSURA = 0.035;
export const SEM_PASTA = "\u0000sem-pasta";
export const OUTRAS = "\u0000outras";

/** FNV-1a de 32 bits: rápido, estável e suficiente para espalhar ângulos. */
export function hash32(texto: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < texto.length; i++) {
    h ^= texto.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

export function nomeDaPasta(chave: string): string {
  if (chave === SEM_PASTA) return "Entidades sem nota";
  if (chave === OUTRAS) return "Outras pastas";
  if (chave === "") return "Raiz do vault";
  const partes = chave.split("/");
  return partes[partes.length - 1] ?? chave;
}

function chaveDoNo(no: NoGrafo, agrupamento: Agrupamento): string {
  if (agrupamento === "tipo") return no.tipo;
  return no.pasta === null || no.pasta === undefined ? SEM_PASTA : no.pasta;
}

function ordenarGrupos(contagem: Map<string, number>, agrupamento: Agrupamento): string[] {
  if (agrupamento === "tipo") {
    return ORDEM_TIPOS.filter((t) => contagem.has(t));
  }
  // Pastas: as mais cheias por dentro (onde o anel é menor, o céu fica mais denso no centro);
  // entidades sem nota própria ficam sempre na órbita de fora.
  const pastas = [...contagem.keys()]
    .filter((k) => k !== SEM_PASTA)
    .sort((a, b) => (contagem.get(b) ?? 0) - (contagem.get(a) ?? 0) || a.localeCompare(b, "pt-BR"));
  return contagem.has(SEM_PASTA) ? [...pastas, SEM_PASTA] : pastas;
}

export function montarCena(dados: RespostaGrafo, agrupamento: Agrupamento): Cena {
  const contagem = new Map<string, number>();
  for (const no of dados.nos) {
    const k = chaveDoNo(no, agrupamento);
    contagem.set(k, (contagem.get(k) ?? 0) + 1);
  }
  let grupos = ordenarGrupos(contagem, agrupamento);
  const juntar = new Set<string>();
  if (grupos.length > MAX_ORBITAS) {
    const fora = grupos.includes(SEM_PASTA) ? [SEM_PASTA] : [];
    const comuns = grupos.filter((g) => g !== SEM_PASTA);
    const cabem = MAX_ORBITAS - 1 - fora.length;
    for (const g of comuns.slice(cabem)) juntar.add(g);
    const resto = comuns.slice(cabem).reduce((s, g) => s + (contagem.get(g) ?? 0), 0);
    grupos = [...comuns.slice(0, cabem), OUTRAS, ...fora];
    contagem.set(OUTRAS, resto);
  }
  const indice = new Map(grupos.map((g, i) => [g, i]));
  const n = grupos.length;
  const raioDe = (i: number) => (n <= 1 ? 0.62 : RAIO_INTERNO + ((1 - RAIO_INTERNO) * i) / (n - 1));
  const orbitas: Orbita[] = grupos.map((g, i) => ({
    chave: g,
    nome: agrupamento === "tipo" ? NOME_ORBITA_TIPO[g as TipoNo] : nomeDaPasta(g),
    raio: raioDe(i),
    estrelas: contagem.get(g) ?? 0,
  }));

  const maxGrau = Math.max(1, ...dados.nos.map((no) => no.grau));
  const estrelas: Estrela[] = dados.nos.map((no) => {
    const bruto = chaveDoNo(no, agrupamento);
    const orbita = indice.get(juntar.has(bruto) ? OUTRAS : bruto) ?? 0;
    const h = hash32(no.id);
    const desvio = (((h >>> 20) & 0xfff) / 0xfff - 0.5) * 2 * ESPESSURA;
    return {
      id: no.id,
      titulo: no.titulo,
      tipo: no.tipo,
      pasta: no.pasta ?? null,
      grau: no.grau,
      orbita,
      angulo: ((h & 0xfffff) / 0x100000) * Math.PI * 2,
      raio: Math.max(0.12, (orbitas[orbita]?.raio ?? 0.6) + desvio),
      brilho: Math.sqrt(no.grau) / Math.sqrt(maxGrau),
    };
  });

  const vizinhos = new Map<string, string[]>();
  const porId = new Map(estrelas.map((e) => [e.id, e]));
  for (const a of dados.arestas) {
    if (!porId.has(a.origem) || !porId.has(a.destino) || a.origem === a.destino) continue;
    for (const [de, para] of [
      [a.origem, a.destino],
      [a.destino, a.origem],
    ] as const) {
      const lista = vizinhos.get(de);
      if (lista === undefined) vizinhos.set(de, [para]);
      else if (!lista.includes(para)) lista.push(para);
    }
  }
  return { orbitas, estrelas, porId, vizinhos };
}

export interface Geometria {
  cx: number;
  cy: number;
  /** Raio máximo em pixels CSS. */
  raio: number;
  /** Achatamento vertical do disco visto de lado (0 a 1). */
  inclinacao: number;
}

export interface Projecao {
  x: number;
  y: number;
  /** -1 (atrás do núcleo) a 1 (à frente). */
  z: number;
}

/** Velocidade angular por órbita: as de dentro giram mais rápido, como num sistema solar. */
export function velocidade(raio: number): number {
  return 0.018 / Math.pow(Math.max(raio, 0.12), 1.5);
}

export function projetar(e: Estrela, tempo: number, g: Geometria): Projecao {
  const theta = e.angulo + tempo * velocidade(e.raio);
  const r = e.raio * g.raio;
  return {
    x: g.cx + r * Math.cos(theta),
    y: g.cy + r * Math.sin(theta) * g.inclinacao,
    z: Math.sin(theta),
  };
}

export function geometria(largura: number, altura: number): Geometria {
  // Retrato (celular): o disco pode passar das bordas, como um céu visto de perto.
  const raio = largura < altura ? largura * 0.62 : Math.min(largura * 0.46, altura * 1.05);
  const inclinacao = Math.min(0.42, Math.max(0.26, (altura * 0.4) / raio));
  return { cx: largura / 2, cy: altura * 0.54, raio, inclinacao };
}

/** Estrela mais próxima do ponto, dentro do alcance (px); `null` se nenhuma. */
export function estrelaEm(
  posicoes: ReadonlyMap<string, Projecao>,
  x: number,
  y: number,
  alcance = 10,
): string | null {
  let melhor: string | null = null;
  let menor = alcance * alcance;
  for (const [id, p] of posicoes) {
    const d = (p.x - x) ** 2 + (p.y - y) ** 2;
    if (d <= menor) {
      menor = d;
      melhor = id;
    }
  }
  return melhor;
}

export function buscarEstrelas(cena: Cena, texto: string, limite = 8): Estrela[] {
  const alvo = normalizar(texto);
  if (alvo === "") return [];
  const achadas = cena.estrelas.filter((e) => normalizar(e.titulo).includes(alvo));
  achadas.sort(
    (a, b) =>
      Number(normalizar(b.titulo).startsWith(alvo)) - Number(normalizar(a.titulo).startsWith(alvo)) ||
      b.grau - a.grau ||
      a.titulo.localeCompare(b.titulo, "pt-BR"),
  );
  return achadas.slice(0, limite);
}

/** As mais ligadas, para rótulos fixos e para o passeio quando ninguém mexe. */
export function maisLigadas(cena: Cena, quantas: number): Estrela[] {
  return [...cena.estrelas]
    .sort((a, b) => b.grau - a.grau || a.id.localeCompare(b.id))
    .slice(0, quantas);
}

// --- fundo: nebulosa de fumaça e poeira de estrelas ---------------------------------------------

/** Gerador determinístico (mulberry32): o mesmo céu a cada abertura. */
export function aleatorio(semente: number): () => number {
  let s = semente >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export interface Nuvem {
  x: number;
  y: number;
  r: number;
  /** 0 = fumaça escura, 1 = brasa. */
  calor: number;
  alfa: number;
}

/** Nuvens da nebulosa em coordenadas relativas (0 a 1), concentradas numa faixa diagonal. */
export function gerarNebulosa(semente: number, quantas = 46): Nuvem[] {
  const r = aleatorio(semente);
  return Array.from({ length: quantas }, () => {
    const u = r();
    const faixa = (r() - 0.5) * 0.5;
    return {
      x: 0.08 + u * 0.84,
      y: 0.18 + u * 0.38 + faixa * 0.6,
      r: 0.08 + r() * 0.22,
      calor: r() < 0.22 ? 1 : 0,
      alfa: 0.05 + r() * 0.12,
    };
  });
}

export interface Grao {
  x: number;
  y: number;
  r: number;
  alfa: number;
}

export function gerarPoeira(semente: number, quantos = 420): Grao[] {
  const r = aleatorio(semente);
  return Array.from({ length: quantos }, () => {
    const grande = r() < 0.06;
    return { x: r(), y: r(), r: grande ? 0.9 + r() * 0.6 : 0.3 + r() * 0.5, alfa: 0.15 + r() * 0.55 };
  });
}
