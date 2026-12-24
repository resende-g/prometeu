// Vista Árvore: as pastas do vault são o caule e os galhos; as notas, os ramos finos e as folhas.
//
// Geometria pura e determinística, no mesmo espaço 3D do cérebro (neural.ts), que gira em volta
// do eixo vertical. O vault é o caule; cada pasta nasce do galho da pasta de cima; cada nota é
// uma folha no galho da sua pasta. Nota solta na raiz brota do próprio caule. O que não está em
// pasta nenhuma (norma, tag ou link citado, sem nota própria) são folhas caídas ao pé da árvore.

import type { RespostaGrafo } from "../grafo/tipos";
import { type Geometria, aleatorio, hash32, nomeDaPasta } from "./cena";
import type { Ponto3 } from "./neural";

export interface Galho {
  /** Caminho da pasta; `""` é o caule. */
  pasta: string;
  nome: string;
  /** 0 = caule. */
  nivel: number;
  /** Notas da pasta e de tudo dentro dela. */
  notas: number;
  /** Do pé à ponta, com a grossura (raio) em cada ponto. */
  pontos: readonly (Ponto3 & { grossura: number })[];
}

export interface Ramo {
  id: string;
  de: Ponto3;
}

export interface Arvore {
  galhos: readonly Galho[];
  folhas: ReadonlyMap<string, Ponto3>;
  /** De onde sai o ramo fino de cada folha; as folhas caídas não têm. */
  ramos: readonly Ramo[];
  raizes: readonly (readonly (Ponto3 & { grossura: number })[])[];
  /** Pontos que dão corpo à casca e à copa; não são notas. */
  poeira: readonly (Ponto3 & { alfa: number })[];
}

export const CHAO = -0.92;
const COPA = 0.12;
const AUREO = Math.PI * (3 - Math.sqrt(5));
/** Pastas mais fundas que isto põem as notas no último galho desenhado. */
export const MAX_NIVEL = 4;
const PASSOS = 12;

export interface Pasta {
  caminho: string;
  filhas: Map<string, Pasta>;
  notas: string[];
  total: number;
}

const nova = (caminho: string): Pasta => ({ caminho, filhas: new Map(), notas: [], total: 0 });
const soma = (a: Ponto3, b: Ponto3, k = 1): Ponto3 => ({ x: a.x + b.x * k, y: a.y + b.y * k, z: a.z + b.z * k });

function unitario(v: Ponto3): Ponto3 {
  const n = Math.hypot(v.x, v.y, v.z) || 1;
  return { x: v.x / n, y: v.y / n, z: v.z / n };
}

/** Direção com elevação `alto` (radianos acima do chão) e azimute `volta`. */
const direcao = (volta: number, alto: number): Ponto3 => ({
  x: Math.cos(volta) * Math.cos(alto),
  y: Math.sin(alto),
  z: Math.sin(volta) * Math.cos(alto),
});

export function lerPastas(dados: RespostaGrafo): { raiz: Pasta; caidas: string[] } {
  const raiz = nova("");
  const caidas: string[] = [];
  for (const no of [...dados.nos].sort((a, b) => a.id.localeCompare(b.id))) {
    if (no.pasta === null || no.pasta === undefined) {
      caidas.push(no.id);
      continue;
    }
    let atual = raiz;
    atual.total++;
    for (const parte of no.pasta.split("/").filter((p) => p !== "")) {
      const caminho = atual.caminho === "" ? parte : `${atual.caminho}/${parte}`;
      const filha = atual.filhas.get(parte) ?? nova(caminho);
      atual.filhas.set(parte, filha);
      filha.total++;
      atual = filha;
    }
    atual.notas.push(no.id);
  }
  return { raiz, caidas };
}

/** Subpastas, das mais cheias para as mais vazias. */
export const emOrdem = (p: Pasta): Pasta[] =>
  [...p.filhas.values()].sort((a, b) => b.total - a.total || a.caminho.localeCompare(b.caminho, "pt-BR"));

/** Curva do galho: sai na direção dada e vai se virando para a luz. */
function curva(de: Ponto3, rumo: Ponto3, comprimento: number, grossa: number, fina: number, subir: number) {
  const pontos: (Ponto3 & { grossura: number })[] = [{ ...de, grossura: grossa }];
  let p = de;
  let d = rumo;
  for (let i = 1; i <= PASSOS; i++) {
    d = unitario(soma(d, { x: 0, y: 1, z: 0 }, subir / PASSOS));
    p = soma(p, d, comprimento / PASSOS);
    pontos.push({ ...p, grossura: grossa + (fina - grossa) * (i / PASSOS) });
  }
  return pontos;
}

function em(pontos: Galho["pontos"], t: number): Ponto3 & { grossura: number } {
  const u = Math.max(0, Math.min(1, t)) * (pontos.length - 1);
  const i = Math.min(pontos.length - 2, Math.floor(u));
  const a = pontos[i]!;
  const b = pontos[i + 1]!;
  const f = u - i;
  return {
    x: a.x + (b.x - a.x) * f,
    y: a.y + (b.y - a.y) * f,
    z: a.z + (b.z - a.z) * f,
    grossura: a.grossura + (b.grossura - a.grossura) * f,
  };
}

export function montarArvore(dados: RespostaGrafo, semente = 0x2f6e2b1): Arvore {
  const { raiz, caidas } = lerPastas(dados);
  const galhos: Galho[] = [];
  const folhas = new Map<string, Ponto3>();
  const ramos: Ramo[] = [];
  const sorte = aleatorio(semente);

  /** Folhas em espiral ao longo do trecho final do galho; muitas notas abrem mais a copa. */
  const folhear = (notas: readonly string[], pontos: Galho["pontos"], inicio: number, base: number) => {
    const n = notas.length;
    const aberto = base + 0.24 * Math.min(1, Math.sqrt(n / 260));
    notas.forEach((id, i) => {
      const h = hash32(`folha:${id}`);
      const t = n === 1 ? 1 : inicio + (1 - inicio) * Math.sqrt((i + 0.5) / n);
      const de = em(pontos, t);
      const volta = i * AUREO + (h & 0xff) / 0xff;
      const alto = -0.35 + 1.5 * (((h >>> 8) & 0xff) / 0xff);
      const longe = aberto * (0.45 + 0.55 * (((h >>> 16) & 0xff) / 0xff));
      const folha = soma(de, direcao(volta, alto), longe);
      folha.y = Math.max(CHAO + 0.1, folha.y);
      folhas.set(id, folha);
      ramos.push({ id, de: { x: de.x, y: de.y, z: de.z } });
    });
  };

  const todasDe = (p: Pasta): string[] => [...p.notas, ...[...p.filhas.values()].flatMap(todasDe)];
  const crescer = (pasta: Pasta, nivel: number, de: Ponto3 & { grossura: number }, rumo: Ponto3, comprimento: number) => {
    const grossa = Math.min(de.grossura * 0.72, 0.012 + 0.03 * Math.sqrt(pasta.total / Math.max(1, raiz.total)));
    const pontos = curva(de, rumo, comprimento, grossa, 0.004, 0.55);
    galhos.push({ pasta: pasta.caminho, nome: nomeDaPasta(pasta.caminho), nivel, notas: pasta.total, pontos });
    const filhas = nivel < MAX_NIVEL ? emOrdem(pasta) : [];
    folhear(nivel < MAX_NIVEL ? pasta.notas : todasDe(pasta), pontos, filhas.length > 0 ? 0.45 : 0.3, 0.09);
    const volta0 = Math.atan2(rumo.z, rumo.x);
    filhas.forEach((filha, i) => {
      const t = filhas.length === 1 ? 0.62 : 0.4 + (0.5 * i) / (filhas.length - 1);
      const lado = i % 2 === 0 ? 1 : -1;
      const abre = 0.5 + 0.25 * ((hash32(filha.caminho) & 0xff) / 0xff) + 0.12 * Math.floor(i / 2);
      const para = direcao(volta0 + lado * Math.min(abre, 1.5), 0.35 + 0.3 * sorte());
      const parte = 0.55 + 0.45 * Math.sqrt(filha.total / Math.max(1, pasta.total));
      crescer(filha, nivel + 1, em(pontos, t), para, comprimento * 0.68 * parte);
    });
  };

  // Cadeia de pastas únicas (vault com uma pasta só dentro da outra) faz parte do caule.
  let base = raiz;
  while (base.notas.length === 0 && base.filhas.size === 1) base = [...base.filhas.values()][0]!;
  const principais = emOrdem(base);
  const caule = curva({ x: 0, y: CHAO, z: 0 }, unitario({ x: 0.05, y: 1, z: 0.03 }), COPA - CHAO, 0.075, 0.03, 0.3);
  galhos.push({ pasta: base.caminho, nome: nomeDaPasta(base.caminho), nivel: 0, notas: base.total, pontos: caule });
  folhear(base.notas, caule, principais.length > 0 ? 0.6 : 0.45, 0.13);
  principais.forEach((pasta, i) => {
    const n = principais.length;
    // As pastas mais cheias saem mais de baixo e mais compridas; a última continua o caule.
    const t = n === 1 ? 0.9 : 0.5 + (0.5 * i) / (n - 1);
    const alto = 0.42 + 0.75 * (n === 1 ? 0.6 : i / (n - 1));
    const comprimento = 0.56 + 0.34 * Math.sqrt(pasta.total / Math.max(1, principais[0]!.total));
    crescer(pasta, 1, em(caule, t), direcao(i * AUREO + 0.5, alto), comprimento);
  });

  for (const id of caidas) {
    const h = hash32(`caida:${id}`);
    const volta = ((h & 0xffff) / 0x10000) * Math.PI * 2;
    const longe = 0.2 + 0.72 * Math.sqrt(((h >>> 16) & 0xffff) / 0x10000);
    folhas.set(id, { x: Math.cos(volta) * longe, y: CHAO + 0.02, z: Math.sin(volta) * longe });
  }

  const raizes = Array.from({ length: 7 }, (_, i) => {
    const volta = i * AUREO;
    return curva({ x: 0, y: CHAO + 0.07, z: 0, }, direcao(volta, -0.18), 0.26 + 0.14 * sorte(), 0.04, 0.003, -0.25);
  });

  const poeira: (Ponto3 & { alfa: number })[] = [];
  const casca = (pontos: Galho["pontos"], quantos: number) => {
    for (let i = 0; i < quantos; i++) {
      const p = em(pontos, sorte());
      const d = direcao(sorte() * Math.PI * 2, (sorte() - 0.5) * Math.PI);
      poeira.push({ ...soma(p, d, p.grossura), alfa: 0.35 + 0.65 * sorte() });
    }
  };
  casca(caule, 900);
  for (const r of raizes) casca(r, 90);
  const outros = galhos.slice(1);
  const cota = Math.min(260, Math.round(2600 / Math.max(1, outros.length)));
  for (const g of outros) casca(g.pontos, cota);
  // Folhagem de fundo: só perto de folhas de verdade, para a copa ter volume onde há notas.
  const presas = ramos.map((r) => folhas.get(r.id)!);
  for (let i = 0; presas.length > 0 && i < 2200; i++) {
    const f = presas[Math.floor(sorte() * presas.length)]!;
    const d = direcao(sorte() * Math.PI * 2, (sorte() - 0.5) * Math.PI);
    poeira.push({ ...soma(f, d, 0.09 * sorte()), alfa: 0.12 + 0.3 * sorte() });
  }
  return { galhos, folhas, ramos, raizes, poeira };
}

export function geometriaArvore(largura: number, altura: number): Geometria {
  return {
    cx: largura / 2,
    // Entre a busca, em cima, e o nome, embaixo.
    cy: altura * 0.475,
    raio: Math.min(largura * 0.44, altura * 0.37),
    inclinacao: 1,
  };
}
