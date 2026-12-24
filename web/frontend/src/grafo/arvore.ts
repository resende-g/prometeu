// Forma Árvore do grafo detalhado: as pastas do vault são o caule e os galhos; as notas, folhas.
//
// Plana e determinística, para ler e filtrar no sigma (a do cosmos, universo/arvore.ts, gira em
// 3D). Cada pasta ganha uma fatia da copa e as folhas ocupam fileiras dentro da fatia da sua
// pasta, então uma não cai em cima da outra. O que não tem nota no vault fica no chão.

import Graph from "graphology";
import { nomeDaPasta } from "../universo/cena";
import { type Pasta, emOrdem, lerPastas } from "../universo/arvore";
import { COR_TIPO, normalizar } from "./modelo";
import type { NoGrafo, RespostaGrafo } from "./tipos";

export interface ArvoreDoGrafo {
  grafo: Graph;
  /** Galho em que cada folha e cada galho está preso; o que está no chão não tem. */
  pai: ReadonlyMap<string, string>;
  galhos: number;
}

export const PE = "arvore:pe";
export const idDoGalho = (pasta: string): string => `galho:${pasta}`;

const COR_GALHO = "#D9C3A0";
const COR_MADEIRA = "#7A6248";
const COR_RAMO = "#4A4038";
const COR_LIGACAO = "#C9472F";
/** Abertura da copa, em radianos: pouco mais que meia volta, com o caule embaixo. */
const COPA = 1.24 * Math.PI;
const PASSO = 3.4;
/** Trechos em que se desenha a curva de cada galho. */
const CURVA = 6;
/** Só os galhos mais cheios têm o nome sempre à vista; os outros aparecem ao aproximar. */
const NOMES_FIXOS = 16;
const RAIO_MAXIMO = 80;
const AFASTAR = 0.6;
// Os tamanhos abaixo são na escala do desenho (o sigma os aumenta com o zoom): duas folhas
// vizinhas ficam a cerca de 1 de distância, e a maior tem raio 0,4.

/** Seção e trecho ficam no galho do documento de que fazem parte. */
function comPastaDoDocumento(dados: RespostaGrafo): RespostaGrafo {
  const soltos = (n: NoGrafo) => (n.pasta ?? null) === null && (n.tipo === "secao" || n.tipo === "trecho");
  if (!dados.nos.some(soltos)) return dados;
  const pastas = new Map(dados.nos.map((n) => [n.id, n.pasta ?? null]));
  const partes = dados.arestas.filter((a) => a.tipo === "contem" || a.tipo === "parte_de");
  const faltam = new Set(dados.nos.filter(soltos).map((n) => n.id));
  // Duas passadas: documento → seção → trecho.
  for (let i = 0; i < 2; i++) {
    for (const { origem, destino } of partes) {
      for (const [de, para] of [[origem, destino], [destino, origem]] as const) {
        const pasta = pastas.get(de) ?? null;
        if (faltam.has(para) && pasta !== null && (pastas.get(para) ?? null) === null) pastas.set(para, pasta);
      }
    }
  }
  return { ...dados, nos: dados.nos.map((n) => ({ ...n, pasta: pastas.get(n.id) ?? null })) };
}

const peso = (quantas: number): number => (quantas === 0 ? 0 : Math.max(3, quantas ** 0.75));
const pesoDe = (p: Pasta): number =>
  peso(p.notas.length) + [...p.filhas.values()].reduce((s, f) => s + pesoDe(f), 0);

interface Fatia {
  pasta: Pasta;
  nivel: number;
  de: number;
  ate: number;
  pai: Pasta | null;
  /** Parte da fatia que é das notas soltas na própria pasta. */
  notas: { de: number; ate: number };
}

/** Reparte a copa: cada pasta recebe um ângulo conforme o que tem dentro. */
function repartir(raiz: Pasta): Fatia[] {
  const fatias: Fatia[] = [];
  const abrir = (pasta: Pasta, pai: Pasta | null, nivel: number, de: number, ate: number) => {
    const total = pesoDe(pasta) || 1;
    // As pastas mais cheias perto do meio, as mais vazias nas pontas; as notas da própria pasta, no centro.
    const ordem = emOrdem(pasta);
    const filhas = [...ordem.filter((_, i) => i % 2 === 0).reverse(), ...ordem.filter((_, i) => i % 2 === 1)];
    const metade = Math.ceil(filhas.length / 2);
    let em = de;
    const avancar = (p: number) => (em += ((ate - de) * p) / total);
    const fatia: Fatia = { pasta, nivel, de, ate, pai, notas: { de, ate: de } };
    fatias.push(fatia);
    const abrirFilha = (f: Pasta) => abrir(f, pasta, nivel + 1, em, avancar(pesoDe(f)));
    filhas.slice(0, metade).forEach(abrirFilha);
    fatia.notas = { de: em, ate: avancar(peso(pasta.notas.length)) };
    filhas.slice(metade).forEach(abrirFilha);
  };
  abrir(raiz, null, 0, Math.PI / 2 + COPA / 2, Math.PI / 2 - COPA / 2);
  return fatias;
}

export function construirArvore(dados: RespostaGrafo): ArvoreDoGrafo {
  const grafo = new Graph({ type: "undirected", multi: true });
  const pai = new Map<string, string>();
  const { raiz, caidas } = lerPastas(comPastaDoDocumento(dados));
  const porId = new Map(dados.nos.map((n) => [n.id, n]));

  const folha = (id: string, x: number, y: number) => {
    const no = porId.get(id)!;
    grafo.addNode(id, {
      label: no.titulo,
      tituloBase: no.titulo,
      corBase: COR_TIPO[no.tipo],
      tipo: no.tipo,
      size: 0.26 + 0.02 * Math.min(Math.sqrt(no.grau), 8),
      color: COR_TIPO[no.tipo],
      rotulo: "auto",
      x,
      y,
    });
  };

  /** Emenda da madeira: sem nome, responde ao mouse como o galho `dono`. */
  const madeira = (id: string, dono: string, x: number, y: number, grossura: number) =>
    grafo.addNode(id, {
      label: "", tituloBase: "", corBase: COR_MADEIRA, color: COR_MADEIRA,
      tipo: "galho", dono, rotulo: "hidden", size: grossura / 4, x, y,
    });

  // Pasta única dentro de pasta única faz parte do caule.
  let base = raiz;
  while (base.notas.length === 0 && base.filhas.size === 1) base = [...base.filhas.values()][0]!;
  const fatias = repartir(base);
  const maisCheias = new Set(
    [...fatias].sort((a, b) => a.nivel - b.nivel || b.pasta.total - a.pasta.total).slice(0, NOMES_FIXOS),
  );
  // A copa começa longe o bastante do caule para a fatia mais fina ainda ter lugar para uma folha.
  // Num vault de muitas pastas isso é longe: os níveis se afastam também, para a copa não ficar oca.
  let raio0 = PASSO;
  for (const f of fatias) {
    if (f.nivel === 0) continue;
    const preciso = 1 / Math.max(1e-6, f.de - f.ate);
    raio0 = Math.max(raio0, Math.min(preciso - (f.nivel - 1) * PASSO, preciso / (1 + (f.nivel - 1) * AFASTAR)));
  }
  raio0 = Math.min(raio0, RAIO_MAXIMO);
  const passo = Math.max(PASSO, raio0 * AFASTAR);
  const raioDe = (nivel: number) => (nivel === 0 ? 0 : raio0 + (nivel - 1) * passo);
  // A madeira engrossa com a árvore, para não virar um fio quando ela é vista inteira.
  const escala = Math.max(1, raio0 / 9);

  /** Liga um galho ao de baixo numa curva que afina até a ponta. */
  const brotar = (de: string, para: string, doCaule: boolean) => {
    const a = grafo.getNodeAttributes(de) as { x: number; y: number; grossura: number };
    const b = grafo.getNodeAttributes(para) as { x: number; y: number; grossura: number };
    // Do caule, sobe antes de abrir; de outro galho, segue um pouco no rumo dele.
    const longe = Math.hypot(a.x, a.y) || 1;
    const meia = 0.45 * Math.hypot(b.x - a.x, b.y - a.y);
    const c = doCaule ? { x: 0, y: meia } : { x: a.x + (a.x / longe) * meia, y: a.y + (a.y / longe) * meia };
    let anterior = de;
    for (let i = 1; i <= CURVA; i++) {
      const t = i / CURVA;
      const grossura = b.grossura * (1 + 0.7 * (1 - t));
      let id = para;
      if (i < CURVA) {
        id = `curva:${i}:${para}`;
        const ponto = (k: "x" | "y") => (1 - t) ** 2 * a[k] + 2 * t * (1 - t) * c[k] + t ** 2 * b[k];
        madeira(id, para, ponto("x"), ponto("y"), grossura);
      }
      pai.set(id, anterior);
      grafo.addEdge(anterior, id, { tipo: "galho", size: grossura, color: COR_MADEIRA });
      anterior = id;
    }
  };

  let copa = raio0;
  for (const f of fatias) {
    const id = idDoGalho(f.pasta.caminho);
    const meio = (f.de + f.ate) / 2;
    const r = raioDe(f.nivel);
    const nome = nomeDaPasta(f.pasta.caminho);
    const parte = Math.sqrt(f.pasta.total / Math.max(1, base.total));
    grafo.addNode(id, {
      label: nome,
      tituloBase: nome,
      corBase: COR_GALHO,
      tipo: "galho",
      size: (0.35 + 0.45 * parte) * Math.min(escala, 1.6),
      grossura: (0.12 + 0.75 * parte) * escala,
      color: COR_GALHO,
      rotulo: maisCheias.has(f) ? "visible" : "auto",
      x: Math.cos(meio) * r,
      y: Math.sin(meio) * r,
    });
    if (f.pai !== null) {
      const de = idDoGalho(f.pai.caminho);
      brotar(de, id, f.nivel === 1);
    }

    // Fileiras de folhas, de dentro para fora, sem encostar nas fatias vizinhas.
    const abertura = (f.notas.de - f.notas.ate) * 0.94;
    const centro = (f.notas.de + f.notas.ate) / 2;
    let fileira = Math.max(r + 1.7, f.nivel === 0 ? raio0 : 0);
    for (let i = 0; i < f.pasta.notas.length; fileira += 0.95) {
      const cabem = Math.max(1, Math.floor(fileira * abertura));
      const nesta = f.pasta.notas.slice(i, i + cabem);
      nesta.forEach((nota, j) => {
        const angulo = centro + abertura / 2 - (abertura * (j + 0.5)) / nesta.length;
        folha(nota, Math.cos(angulo) * fileira, Math.sin(angulo) * fileira);
        pai.set(nota, id);
        grafo.addEdge(id, nota, { tipo: "galho", size: 0.05, color: COR_RAMO });
      });
      copa = Math.max(copa, fileira);
      i += nesta.length;
    }
    copa = Math.max(copa, r);
  }

  // O caule passa abaixo da ponta mais baixa da copa.
  const chao = -(copa * Math.max(0, Math.sin(COPA / 2 - Math.PI / 2)) + 0.35 * copa + 1);
  madeira(PE, idDoGalho(base.caminho), 0, chao, 1.6 * escala);
  grafo.addEdge(PE, idDoGalho(base.caminho), { tipo: "galho", size: 1.6 * escala, color: COR_MADEIRA });
  pai.set(idDoGalho(base.caminho), PE);

  const porFileira = Math.max(12, Math.floor(copa * 1.8));
  caidas.forEach((id, i) => {
    const linha = Math.floor(i / porFileira);
    const nesta = Math.min(porFileira, caidas.length - linha * porFileira);
    folha(id, (i % porFileira) - (nesta - 1) / 2, chao - 1.4 - linha);
  });

  // As ligações entre notas só aparecem na nota em foco: todas juntas esconderiam a árvore.
  for (const a of dados.arestas) {
    if (!grafo.hasNode(a.origem) || !grafo.hasNode(a.destino)) continue;
    grafo.addEdge(a.origem, a.destino, {
      tipo: "ligacao",
      size: 0.07 + 0.1 * a.intensidade,
      color: COR_LIGACAO,
      hidden: true,
    });
  }
  return { grafo, pai, galhos: fatias.length - 1 };
}

/** Junta a cada nó os galhos até o pé da árvore. */
export function comCaminho(ids: Iterable<string>, pai: ReadonlyMap<string, string>): Set<string> {
  const saida = new Set<string>();
  for (const id of ids) {
    for (let em: string | undefined = id; em !== undefined && !saida.has(em); em = pai.get(em)) saida.add(em);
  }
  return saida;
}

/** O que há dentro das pastas dadas, em qualquer nível. */
export function dentroDe(galhos: ReadonlySet<string>, pai: ReadonlyMap<string, string>): Set<string> {
  const saida = new Set<string>();
  for (const id of pai.keys()) {
    let em = pai.get(id);
    while (em !== undefined && !galhos.has(em)) em = pai.get(em);
    if (em !== undefined) saida.add(id);
  }
  return saida;
}

/** Em foco: na pasta, tudo o que há nela; na nota, as ligações. Sempre com o caminho até o pé. */
export function focoNaArvore({ grafo, pai }: ArvoreDoGrafo, id: string): Set<string> {
  if (!grafo.hasNode(id)) return new Set();
  const galho = grafo.getNodeAttribute(id, "tipo") === "galho";
  const foco = comCaminho([id], pai);
  for (const outro of galho ? dentroDe(new Set([id]), pai) : grafo.neighbors(id)) foco.add(outro);
  return foco;
}

/** Resultado da busca na árvore: as notas achadas e as pastas com esse nome, com o que há nelas. */
export function buscarNaArvore({ grafo, pai }: ArvoreDoGrafo, achadas: ReadonlySet<string>, texto: string): Set<string> {
  const alvo = normalizar(texto);
  if (alvo === "") return new Set();
  const pastas = new Set<string>();
  grafo.forEachNode((id, a) => {
    if (a.tipo !== "galho" || a.dono !== undefined) return;
    if (normalizar(a.tituloBase as string).includes(alvo)) pastas.add(id);
  });
  return comCaminho([...achadas, ...pastas, ...dentroDe(pastas, pai)], pai);
}
