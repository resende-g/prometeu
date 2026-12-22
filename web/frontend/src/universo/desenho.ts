// Desenho do Universo num canvas 2D. Só pinta: a geometria vem de cena.ts.

import { COR_TIPO } from "../grafo/modelo";
import {
  type Cena,
  type Geometria,
  type Projecao,
  gerarNebulosa,
  gerarPoeira,
  hash32,
  projetar,
  velocidade,
} from "./cena";
import { placasEm } from "./dyson";
import { type Ponto3, projetarNeural } from "./neural";

// Os mesmos valores de tokens.css (--bg, --bg-elevated, --ceu-*): o canvas não lê variáveis CSS.
// Paleta da arte-mestra: preto da moldura, carvão, fumaça, brasa, centelha e osso.
const NOITE = "#000000";
const FUMACA = [58, 20, 22] as const;
const GRAFITE = [18, 17, 16] as const;
const BRASA = [236, 32, 36] as const;
const CENTELHA = [232, 145, 90] as const;
const OSSO = [235, 213, 179] as const;

const rgba = (c: readonly [number, number, number], a: number) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

/** Fundo pintado uma vez por tamanho: noite, nebulosa de fumaça e brasa, poeira de estrelas. */
export function pintarFundo(ctx: CanvasRenderingContext2D, largura: number, altura: number): void {
  ctx.fillStyle = NOITE;
  ctx.fillRect(0, 0, largura, altura);
  const escala = Math.max(largura, altura);
  ctx.globalCompositeOperation = "lighter";
  for (const n of gerarNebulosa(0x9e3779b9)) {
    const x = n.x * largura;
    const y = n.y * altura;
    const r = n.r * escala;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    const cor = n.calor === 1 ? BRASA : FUMACA;
    g.addColorStop(0, rgba(cor, n.alfa * (n.calor === 1 ? 0.55 : 1)));
    g.addColorStop(0.55, rgba(n.calor === 1 ? FUMACA : GRAFITE, n.alfa * 0.4));
    g.addColorStop(1, rgba(GRAFITE, 0));
    ctx.fillStyle = g;
    ctx.fillRect(x - r, y - r, r * 2, r * 2);
  }
  ctx.globalCompositeOperation = "source-over";
  for (const p of gerarPoeira(0x85ebca6b)) {
    ctx.fillStyle = rgba(OSSO, p.alfa * 0.7);
    ctx.beginPath();
    ctx.arc(p.x * largura, p.y * altura, p.r, 0, Math.PI * 2);
    ctx.fill();
  }
}

export interface Quadro {
  cena: Cena;
  g: Geometria;
  tempo: number;
  /** Estrela em foco (mouse, passeio ou seleção): acende os feixes. */
  ativo: string | null;
  selecionado: string | null;
  /** Resultados da busca: o resto do céu esmaece. */
  destaque: ReadonlySet<string>;
  rotulos: ReadonlySet<string>;
  nomesOrbitas: boolean;
  /** Notas arrastadas (ou voltando na mola): deslocamento em pixels sobre a posição projetada. */
  deslocamentos?: ReadonlyMap<string, { dx: number; dy: number }>;
  /** Notas escondidas pelo painel Grafo (tipos ocultos). */
  ocultas?: ReadonlySet<string>;
}

// Poeira dos anéis: grãos decorativos (não são notas) que dão corpo de galáxia às órbitas.
const GRAOS_POR_ANEL = 260;
const POEIRA_ANEIS = Array.from({ length: GRAOS_POR_ANEL }, (_, i) => {
  const h = hash32(`grao-${i}`);
  return {
    angulo: ((h & 0xffff) / 0x10000) * Math.PI * 2,
    desvio: (((h >>> 16) & 0xff) / 0xff - 0.5) * 0.06,
    alfa: 0.08 + (((h >>> 24) & 0xff) / 0xff) * 0.32,
  };
});

function pintarOrbitas(ctx: CanvasRenderingContext2D, q: Quadro): void {
  const { g } = q;
  for (const o of q.cena.orbitas) {
    const giro = q.tempo * velocidade(o.raio);
    for (const grao of POEIRA_ANEIS) {
      const theta = grao.angulo + giro;
      const r = (o.raio + grao.desvio) * g.raio;
      const z = Math.sin(theta);
      ctx.fillStyle = rgba(OSSO, grao.alfa * (0.55 + 0.45 * ((z + 1) / 2)));
      ctx.fillRect(g.cx + r * Math.cos(theta), g.cy + z * r * g.inclinacao, 1, 1);
    }
  }
  ctx.lineWidth = 1;
  for (const o of q.cena.orbitas) {
    ctx.strokeStyle = rgba(OSSO, 0.06);
    ctx.beginPath();
    ctx.ellipse(g.cx, g.cy, o.raio * g.raio, o.raio * g.raio * g.inclinacao, 0, 0, Math.PI * 2);
    ctx.stroke();
    if (!q.nomesOrbitas) continue;
    // Nome no alto à esquerda do anel, onde quase nenhuma estrela fica na frente.
    const a = -Math.PI * 0.62;
    const x = g.cx + Math.cos(a) * o.raio * g.raio;
    const y = g.cy + Math.sin(a) * o.raio * g.raio * g.inclinacao;
    ctx.fillStyle = rgba(OSSO, 0.42);
    ctx.font = "italic 12px 'Iowan Old Style', 'Palatino Linotype', Palatino, Georgia, serif";
    ctx.textAlign = "right";
    ctx.fillText(o.nome, x - 6, y - 4);
  }
}

const RAIO_NUCLEO = 0.15;

const misturar = (a: readonly number[], b: readonly number[], t: number) =>
  a.map((v, i) => Math.round(v + ((b[i] ?? 0) - v) * t)).join(",");

/** Núcleo: a estrela dentro de uma esfera de Dyson de anéis (universo/dyson.ts). */
function pintarNucleo(ctx: CanvasRenderingContext2D, q: Quadro): void {
  const { g } = q;
  const r = g.raio * RAIO_NUCLEO;
  const disco = (raio: number, paradas: readonly [number, string][]) => {
    const luz = ctx.createRadialGradient(g.cx, g.cy, 0, g.cx, g.cy, raio);
    for (const [onde, cor] of paradas) luz.addColorStop(onde, cor);
    ctx.fillStyle = luz;
    ctx.beginPath();
    ctx.arc(g.cx, g.cy, raio, 0, Math.PI * 2);
    ctx.fill();
  };
  const placas = placasEm(q.tempo, g.inclinacao);
  const contorno = (cantos: (typeof placas)[number]["cantos"]) => {
    ctx.beginPath();
    for (const c of cantos) ctx.lineTo(g.cx + r * c.x, g.cy + r * c.y);
    ctx.closePath();
  };

  ctx.globalCompositeOperation = "lighter";
  disco(r * 1.7, [
    [0, rgba(CENTELHA, 0.2)],
    [0.5, rgba(BRASA, 0.09)],
    [1, rgba(BRASA, 0)],
  ]);
  ctx.globalCompositeOperation = "source-over";

  // Atrás da estrela vê-se a face de dentro, acesa; perto da borda da esfera a luz pega de raspão.
  for (const p of placas) {
    if (p.z >= 0) continue;
    contorno(p.cantos);
    const luz = -p.z;
    ctx.fillStyle = `rgba(${misturar(CENTELHA, OSSO, 0.45 + 0.5 * luz)},${(0.2 + 0.8 * luz) * (0.78 + 0.22 * p.tom)})`;
    ctx.fill();
  }

  ctx.globalCompositeOperation = "lighter";
  disco(r * 0.9, [
    [0, rgba(OSSO, 0.85)],
    [0.16, rgba(CENTELHA, 0.42)],
    [0.4, rgba(CENTELHA, 0.1)],
    [0.7, rgba(CENTELHA, 0.025)],
    [1, rgba(CENTELHA, 0)],
  ]);
  ctx.globalCompositeOperation = "source-over";
  disco(r * 0.17, [
    [0, "#ffffff"],
    [0.55, "#ffffff"],
    [1, rgba(OSSO, 0)],
  ]);

  // Na frente vê-se a face de fora: silhueta contra a luz, só com um resto de brilho na borda.
  for (const p of placas) {
    if (p.z < 0) continue;
    contorno(p.cantos);
    ctx.fillStyle = `rgb(${misturar(GRAFITE, CENTELHA, 0.02 + 0.05 * p.tom + 0.14 * (1 - p.z) ** 2)})`;
    ctx.fill();
  }
}

function pintarEstrela(
  ctx: CanvasRenderingContext2D,
  q: Quadro,
  id: string,
  p: Projecao,
): void {
  const e = q.cena.porId.get(id);
  if (e === undefined) return;
  const perto = 0.72 + 0.28 * ((p.z + 1) / 2);
  const emFoco = id === q.ativo || id === q.selecionado;
  const apagada = q.destaque.size > 0 && !q.destaque.has(id) && !emFoco;
  const raio = (0.8 + e.brilho * 2.4) * perto * (emFoco ? 1.6 : 1);
  const alfa = (apagada ? 0.18 : 0.55 + 0.45 * perto) * (q.ativo !== null && !emFoco ? 0.75 : 1);
  if ((e.brilho > 0.45 || emFoco) && !apagada) {
    const halo = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, raio * 5);
    halo.addColorStop(0, emFoco ? rgba(CENTELHA, 0.5) : rgba(OSSO, 0.22 * e.brilho));
    halo.addColorStop(1, rgba(OSSO, 0));
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(p.x, p.y, raio * 5, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.globalAlpha = alfa;
  ctx.fillStyle = COR_TIPO[e.tipo];
  ctx.beginPath();
  ctx.arc(p.x, p.y, raio, 0, Math.PI * 2);
  ctx.fill();
  ctx.globalAlpha = 1;
}

/** Feixes de fogo do nó ativo para cada vizinho: mais fortes perto da origem. */
function pintarFeixes(
  ctx: CanvasRenderingContext2D,
  q: Quadro,
  posicoes: ReadonlyMap<string, Projecao>,
): void {
  const origens = [q.ativo, q.selecionado].filter((x, i, l): x is string => x !== null && l.indexOf(x) === i);
  ctx.globalCompositeOperation = "lighter";
  for (const id of origens) {
    const de = posicoes.get(id);
    if (de === undefined) continue;
    for (const v of q.cena.vizinhos.get(id) ?? []) {
      const para = posicoes.get(v);
      if (para === undefined) continue;
      const g = ctx.createLinearGradient(de.x, de.y, para.x, para.y);
      g.addColorStop(0, rgba(CENTELHA, 0.85));
      g.addColorStop(0.35, rgba(BRASA, 0.5));
      g.addColorStop(1, rgba(BRASA, 0.08));
      ctx.strokeStyle = g;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(de.x, de.y);
      ctx.lineTo(para.x, para.y);
      ctx.stroke();
    }
  }
  ctx.globalCompositeOperation = "source-over";
}

const MAX_ROTULOS_VIZINHOS = 12;

function pintarRotulos(
  ctx: CanvasRenderingContext2D,
  q: Quadro,
  posicoes: ReadonlyMap<string, Projecao>,
): void {
  ctx.lineJoin = "round";
  ctx.font = "11px system-ui, -apple-system, 'Segoe UI', sans-serif";
  ctx.textAlign = "left";
  // Vizinhos do foco: só os mais ligados ganham nome, para o feixe não virar um borrão de texto.
  const vizinhosAtivos = new Set(
    [...(q.ativo === null ? [] : (q.cena.vizinhos.get(q.ativo) ?? []))]
      .sort((a, b) => (q.cena.porId.get(b)?.grau ?? 0) - (q.cena.porId.get(a)?.grau ?? 0))
      .slice(0, MAX_ROTULOS_VIZINHOS),
  );
  // Prioridade: busca, depois vizinhos do foco, depois os fixos; quem chega depois e
  // colide com um nome já escrito fica sem nome neste quadro.
  const candidatos = [...posicoes].filter(
    ([id]) =>
      id !== q.ativo && (q.destaque.has(id) || vizinhosAtivos.has(id) || q.rotulos.has(id)),
  );
  const peso = (id: string) => (q.destaque.has(id) ? 0 : vizinhosAtivos.has(id) ? 1 : 2);
  candidatos.sort((a, b) => peso(a[0]) - peso(b[0]) || b[1].z - a[1].z);
  const ocupados: { x: number; y: number; w: number; h: number }[] = [];
  for (const [id, p] of candidatos) {
    const e = q.cena.porId.get(id);
    if (e === undefined) continue;
    const texto = e.titulo.length > 42 ? `${e.titulo.slice(0, 41)}…` : e.titulo;
    const caixa = { x: p.x + 6, y: p.y - 7, w: ctx.measureText(texto).width + 4, h: 13 };
    const colide = ocupados.some(
      (o) => caixa.x < o.x + o.w && o.x < caixa.x + caixa.w && caixa.y < o.y + o.h && o.y < caixa.y + caixa.h,
    );
    if (colide) continue;
    ocupados.push(caixa);
    // Contorno escuro: o nome continua legível quando passa na frente dos anéis acesos.
    ctx.strokeStyle = rgba(GRAFITE, 0.8);
    ctx.lineWidth = 3;
    ctx.strokeText(texto, p.x + 7, p.y + 3.5);
    ctx.fillStyle = rgba(OSSO, q.destaque.has(id) ? 0.95 : 0.66);
    ctx.fillText(texto, p.x + 7, p.y + 3.5);
  }
}

/** Pinta um quadro e devolve onde cada estrela ficou (para o mouse encontrar). */
function deslocar(q: Quadro, id: string, p: Projecao): Projecao {
  const d = q.deslocamentos?.get(id);
  return d === undefined ? p : { x: p.x + d.dx, y: p.y + d.dy, z: p.z };
}

export function pintarQuadro(
  ctx: CanvasRenderingContext2D,
  fundo: CanvasImageSource | null,
  largura: number,
  altura: number,
  q: Quadro,
): Map<string, Projecao> {
  ctx.clearRect(0, 0, largura, altura);
  if (fundo !== null) ctx.drawImage(fundo, 0, 0, largura, altura);
  else pintarFundo(ctx, largura, altura);
  pintarOrbitas(ctx, q);
  const posicoes = new Map<string, Projecao>();
  for (const e of q.cena.estrelas) {
    if (q.ocultas?.has(e.id)) continue;
    posicoes.set(e.id, deslocar(q, e.id, projetar(e, q.tempo, q.g)));
  }
  // Um anel pode passar na frente de uma nota: a que estiver sobre a esfera é pintada por cima.
  const naFrente = (p: Projecao) =>
    p.z >= 0 || Math.hypot(p.x - q.g.cx, p.y - q.g.cy) < q.g.raio * RAIO_NUCLEO;
  const ordem = [...posicoes].sort((a, b) => a[1].z - b[1].z);
  for (const [id, p] of ordem) if (!naFrente(p)) pintarEstrela(ctx, q, id, p);
  pintarNucleo(ctx, q);
  for (const [id, p] of ordem) if (naFrente(p)) pintarEstrela(ctx, q, id, p);
  pintarFeixes(ctx, q, posicoes);
  pintarRotulos(ctx, q, posicoes);
  return posicoes;
}

// --- vista Neural -------------------------------------------------------------------------------

export interface QuadroNeural extends Quadro {
  poeira: readonly Ponto3[];
  neurais: ReadonlyMap<string, Ponto3>;
}

/** O cérebro de pontos: poeira em osso pela profundidade, notas por cima, feixes de brasa. */
export function pintarQuadroNeural(
  ctx: CanvasRenderingContext2D,
  largura: number,
  altura: number,
  q: QuadroNeural,
): Map<string, Projecao> {
  ctx.clearRect(0, 0, largura, altura);
  ctx.fillStyle = NOITE;
  ctx.fillRect(0, 0, largura, altura);
  const halo = ctx.createRadialGradient(q.g.cx, q.g.cy, 0, q.g.cx, q.g.cy, q.g.raio * 1.1);
  halo.addColorStop(0, rgba(FUMACA, 0.55));
  halo.addColorStop(1, rgba(FUMACA, 0));
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, largura, altura);
  for (const ponto of q.poeira) {
    const p = projetarNeural(ponto, q.tempo, q.g);
    const perto = (p.z + 1) / 2;
    ctx.fillStyle = rgba(OSSO, 0.18 + 0.72 * perto * perto);
    const lado = 0.9 + 1.2 * perto;
    ctx.fillRect(p.x - lado / 2, p.y - lado / 2, lado, lado);
  }
  const posicoes = new Map<string, Projecao>();
  for (const e of q.cena.estrelas) {
    const ponto = q.neurais.get(e.id);
    if (ponto === undefined || q.ocultas?.has(e.id)) continue;
    posicoes.set(e.id, deslocar(q, e.id, projetarNeural(ponto, q.tempo, q.g)));
  }
  for (const [id, p] of [...posicoes].sort((a, b) => a[1].z - b[1].z)) pintarEstrela(ctx, q, id, p);
  pintarFeixes(ctx, q, posicoes);
  pintarRotulos(ctx, q, posicoes);
  return posicoes;
}
