// Cena do canvas no formato aberto do Excalidraw: os elementos, a geometria e as mudanças.
//
// Tudo aqui é puro. Um elemento nunca é alterado no lugar: cada mudança cria outro objeto, o que
// dá o desfazer de graça e deixa o desenho guardado em cache por objeto. Campos e tipos que este
// editor não conhece (imagem, moldura) passam intactos.

import { aleatorio } from "../universo/cena";

export interface Ponto {
  x: number;
  y: number;
}

export type Forma = "rectangle" | "diamond" | "ellipse";
export type Preenchimento = "hachure" | "cross-hatch" | "solid";
export type Tracejado = "solid" | "dashed" | "dotted";

interface Ligacao {
  elementId: string;
  focus: number;
  gap: number;
}

export interface Elemento {
  id: string;
  type: string;
  x: number;
  y: number;
  width: number;
  height: number;
  angle: number;
  strokeColor: string;
  backgroundColor: string;
  fillStyle: Preenchimento;
  strokeWidth: number;
  strokeStyle: Tracejado;
  roughness: number;
  opacity: number;
  groupIds: readonly string[];
  roundness: { type: number } | null;
  seed: number;
  version: number;
  isDeleted: boolean;
  boundElements: readonly { id: string; type: string }[] | null;
  /** `[[nota]]`: a ligação do elemento com uma nota. */
  link: string | null;
  locked: boolean;
  // texto
  text?: string;
  originalText?: string;
  fontSize?: number;
  fontFamily?: number;
  textAlign?: "left" | "center" | "right";
  verticalAlign?: "top" | "middle" | "bottom";
  containerId?: string | null;
  lineHeight?: number;
  autoResize?: boolean;
  // linha, seta e mão livre
  points?: readonly (readonly [number, number])[];
  startBinding?: Ligacao | null;
  endBinding?: Ligacao | null;
  startArrowhead?: string | null;
  endArrowhead?: string | null;
}

export interface Estilo {
  strokeColor: string;
  backgroundColor: string;
  fillStyle: Preenchimento;
  strokeWidth: number;
  strokeStyle: Tracejado;
  opacity: number;
  fontSize: number;
  fontFamily: number;
}

export const ESTILO_INICIAL: Estilo = {
  strokeColor: "#ebd5b3",
  backgroundColor: "transparent",
  fillStyle: "hachure",
  strokeWidth: 2,
  strokeStyle: "solid",
  opacity: 100,
  fontSize: 20,
  fontFamily: 5,
};

export const ALTURA_LINHA = 1.25;
const FOLGA_TEXTO = 8;
const FOLGA_SETA = 6;

/** Letra à mão, comum e de código, com os números que o Excalidraw usa. */
export function familia(numero: number | undefined): string {
  if (numero === 3 || numero === 8) return 'ui-monospace, "Cascadia Mono", Menlo, Consolas, monospace';
  if (numero === 2 || numero === 6) return 'system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';
  return '"Segoe Print", "Bradley Hand", "Chalkboard SE", "Comic Neue", "Comic Sans MS", cursive';
}

const sorteio = (): number => Math.floor(Math.random() * 2 ** 31);
export const novoId = (): string => crypto.getRandomValues(new Uint32Array(4)).reduce((s, n) => s + n.toString(36), "");

export const ehForma = (e: Elemento): boolean => e.type === "rectangle" || e.type === "diamond" || e.type === "ellipse";
export const ehLinha = (e: Elemento): boolean => e.type === "arrow" || e.type === "line";
export const temPontos = (e: Elemento): boolean => ehLinha(e) || e.type === "freedraw";

export function criar(type: string, x: number, y: number, estilo: Estilo, extra: Partial<Elemento> = {}): Elemento {
  const base: Elemento & Record<string, unknown> = {
    id: novoId(),
    type,
    x,
    y,
    width: 0,
    height: 0,
    angle: 0,
    strokeColor: estilo.strokeColor,
    backgroundColor: type === "text" ? "transparent" : estilo.backgroundColor,
    fillStyle: estilo.fillStyle,
    strokeWidth: estilo.strokeWidth,
    strokeStyle: estilo.strokeStyle,
    roughness: 1,
    opacity: estilo.opacity,
    groupIds: [],
    frameId: null,
    roundness: type === "rectangle" ? { type: 3 } : type === "text" || type === "ellipse" || type === "freedraw" ? null : { type: 2 },
    seed: sorteio(),
    version: 1,
    versionNonce: sorteio(),
    isDeleted: false,
    boundElements: null,
    updated: 1,
    link: null,
    locked: false,
  };
  if (type === "text") {
    Object.assign(base, {
      text: "",
      originalText: "",
      fontSize: estilo.fontSize,
      fontFamily: estilo.fontFamily,
      textAlign: "left",
      verticalAlign: "top",
      containerId: null,
      lineHeight: ALTURA_LINHA,
      autoResize: true,
    });
  }
  if (type === "arrow" || type === "line" || type === "freedraw") {
    Object.assign(base, { points: [[0, 0]], lastCommittedPoint: null });
    if (type === "freedraw") Object.assign(base, { pressures: [], simulatePressure: true });
    else {
      Object.assign(base, {
        startBinding: null,
        endBinding: null,
        startArrowhead: null,
        endArrowhead: type === "arrow" ? "arrow" : null,
      });
    }
  }
  return { ...base, ...extra };
}

export const mudar = (e: Elemento, parte: Partial<Elemento>): Elemento => ({ ...e, ...parte, version: e.version + 1 });

// --- medida de texto -----------------------------------------------------------------------------

let medidor: CanvasRenderingContext2D | null | undefined;

export function larguraDoTexto(texto: string, tamanho: number, fonte: number | undefined): number {
  if (medidor === undefined) {
    try {
      medidor = document.createElement("canvas").getContext("2d");
    } catch {
      medidor = null;
    }
  }
  if (!medidor) return texto.length * tamanho * 0.55;
  medidor.font = `${tamanho}px ${familia(fonte)}`;
  return medidor.measureText(texto).width;
}

function quebrar(texto: string, largura: number, tamanho: number, fonte: number | undefined): string {
  return texto
    .split("\n")
    .flatMap((linha) => {
      const linhas: string[] = [];
      let atual = "";
      for (const palavra of linha.split(" ")) {
        const junto = atual === "" ? palavra : `${atual} ${palavra}`;
        if (atual !== "" && larguraDoTexto(junto, tamanho, fonte) > largura) {
          linhas.push(atual);
          atual = palavra;
        } else atual = junto;
      }
      return [...linhas, atual];
    })
    .join("\n");
}

function medir(texto: string, tamanho: number, fonte: number | undefined, altura = ALTURA_LINHA) {
  const linhas = texto.split("\n");
  return {
    width: Math.max(4, ...linhas.map((l) => larguraDoTexto(l, tamanho, fonte))),
    height: linhas.length * tamanho * altura,
  };
}

/** Largura que o texto pode ocupar dentro da forma. */
function espacoInterno(c: Elemento): number {
  const w = Math.abs(c.width) - FOLGA_TEXTO * 2;
  return Math.max(20, c.type === "ellipse" ? w * 0.72 : c.type === "diamond" ? w * 0.5 : w);
}

// --- geometria -----------------------------------------------------------------------------------

export interface Caixa {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Retângulo que contém o elemento, já girado. */
export function caixaDe(e: Elemento): Caixa {
  let [x0, y0, x1, y1] = [Math.min(0, e.width), Math.min(0, e.height), Math.max(0, e.width), Math.max(0, e.height)];
  if (temPontos(e) && e.points && e.points.length > 0) {
    x0 = Math.min(...e.points.map((p) => p[0]));
    x1 = Math.max(...e.points.map((p) => p[0]));
    y0 = Math.min(...e.points.map((p) => p[1]));
    y1 = Math.max(...e.points.map((p) => p[1]));
  }
  if (!e.angle) return { x: e.x + x0, y: e.y + y0, w: x1 - x0, h: y1 - y0 };
  const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2];
  const c = Math.abs(Math.cos(e.angle));
  const s = Math.abs(Math.sin(e.angle));
  const w = (x1 - x0) * c + (y1 - y0) * s;
  const h = (x1 - x0) * s + (y1 - y0) * c;
  return { x: e.x + cx - w / 2, y: e.y + cy - h / 2, w, h };
}

export function caixaDeTodos(elementos: readonly Elemento[]): Caixa | null {
  if (elementos.length === 0) return null;
  const caixas = elementos.map(caixaDe);
  const x = Math.min(...caixas.map((c) => c.x));
  const y = Math.min(...caixas.map((c) => c.y));
  return {
    x,
    y,
    w: Math.max(...caixas.map((c) => c.x + c.w)) - x,
    h: Math.max(...caixas.map((c) => c.y + c.h)) - y,
  };
}

export const centro = (c: Caixa): Ponto => ({ x: c.x + c.w / 2, y: c.y + c.h / 2 });

function distanciaAoSegmento(p: Ponto, a: Ponto, b: Ponto): number {
  const [dx, dy] = [b.x - a.x, b.y - a.y];
  const n = dx * dx + dy * dy;
  const t = n === 0 ? 0 : Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / n));
  return Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
}

/** Quanto `p` está para fora da forma (negativo por dentro), em unidades da cena. */
function foraDaForma(e: Elemento, p: Ponto): number {
  const c = caixaDe({ ...e, angle: 0 });
  const m = centro(c);
  const [dx, dy] = [p.x - m.x, p.y - m.y];
  const [a, b] = [Math.max(1, c.w / 2), Math.max(1, c.h / 2)];
  const longe = Math.hypot(dx, dy);
  if (e.type === "ellipse") return longe === 0 ? -Math.min(a, b) : longe * (1 - 1 / Math.hypot(dx / a, dy / b));
  if (e.type === "diamond") return (Math.abs(dx) / a + Math.abs(dy) / b - 1) * ((a * b) / Math.hypot(a, b));
  return Math.max(Math.abs(dx) - a, Math.abs(dy) - b);
}

/** O ponto toca o elemento? `folga` cresce quando a cena está longe. */
export function toca(e: Elemento, ponto: Ponto, folga: number): boolean {
  const m = centro(caixaDe({ ...e, angle: 0 }));
  const [c, s] = [Math.cos(-(e.angle || 0)), Math.sin(-(e.angle || 0))];
  const p = {
    x: m.x + (ponto.x - m.x) * c - (ponto.y - m.y) * s,
    y: m.y + (ponto.x - m.x) * s + (ponto.y - m.y) * c,
  };
  if (temPontos(e)) {
    const pts = (e.points ?? []).map(([x, y]) => ({ x: e.x + x, y: e.y + y }));
    if (pts.length === 1) return Math.hypot(p.x - pts[0]!.x, p.y - pts[0]!.y) <= folga;
    return pts.some((b, i) => i > 0 && distanciaAoSegmento(p, pts[i - 1]!, b) <= folga + e.strokeWidth / 2);
  }
  const fora = foraDaForma(e, p);
  if (!ehForma(e)) return fora <= folga / 2;
  const cheia = e.backgroundColor !== "transparent" || e.link !== null || (e.boundElements ?? []).some((b) => b.type === "text");
  return cheia ? fora <= folga : Math.abs(fora) <= folga;
}

export function noPonto(elementos: readonly Elemento[], p: Ponto, folga: number): Elemento | null {
  for (let i = elementos.length - 1; i >= 0; i--) if (!elementos[i]!.locked && toca(elementos[i]!, p, folga)) return elementos[i]!;
  return null;
}

/** Forma onde uma seta pode grudar: por dentro ou bem perto da borda. */
export function formaEm(elementos: readonly Elemento[], p: Ponto, folga: number): Elemento | null {
  for (let i = elementos.length - 1; i >= 0; i--) {
    const e = elementos[i]!;
    if ((ehForma(e) || (e.type === "text" && !e.containerId)) && foraDaForma(e, p) <= folga) return e;
  }
  return null;
}

/** Onde a reta que vem de `de` até o centro cruza a borda da forma, com uma folga. */
export function borda(e: Elemento, de: Ponto): Ponto {
  const c = caixaDe({ ...e, angle: 0 });
  const m = centro(c);
  const [dx, dy] = [de.x - m.x, de.y - m.y];
  const longe = Math.hypot(dx, dy);
  if (longe < 1) return { x: m.x, y: c.y - FOLGA_SETA };
  const [a, b] = [Math.max(1, c.w / 2), Math.max(1, c.h / 2)];
  const t =
    e.type === "ellipse"
      ? 1 / Math.hypot(dx / a, dy / b)
      : e.type === "diamond"
        ? 1 / (Math.abs(dx) / a + Math.abs(dy) / b)
        : 1 / Math.max(Math.abs(dx) / a, Math.abs(dy) / b);
  const k = t + FOLGA_SETA / longe;
  return { x: m.x + dx * k, y: m.y + dy * k };
}

// --- mudanças ------------------------------------------------------------------------------------

const arredondar = (n: number): number => Math.round(n * 100) / 100;

export function comPontos(e: Elemento, pontos: readonly Ponto[]): Elemento {
  const o = pontos[0]!;
  const relativos = pontos.map((p) => [arredondar(p.x - o.x), arredondar(p.y - o.y)] as const);
  const xs = relativos.map((p) => p[0]);
  const ys = relativos.map((p) => p[1]);
  return mudar(e, {
    x: arredondar(o.x),
    y: arredondar(o.y),
    points: relativos,
    width: Math.max(...xs) - Math.min(...xs),
    height: Math.max(...ys) - Math.min(...ys),
  });
}

export const pontosDe = (e: Elemento): Ponto[] => (e.points ?? []).map(([x, y]) => ({ x: e.x + x, y: e.y + y }));

/** Põe no lugar o que depende de outros: o texto dentro das formas e as pontas das setas. */
export function acomodar(elementos: readonly Elemento[]): Elemento[] {
  const vivos = new Map(elementos.map((e) => [e.id, e]));
  return elementos.map((e) => {
    if (e.type === "text") {
      const c = e.containerId ? vivos.get(e.containerId) : undefined;
      if (c === undefined) {
        if (!e.containerId) return e;
        return mudar(e, { containerId: null });
      }
      const texto = temPontos(c)
        ? (e.originalText ?? e.text ?? "")
        : quebrar(e.originalText ?? e.text ?? "", espacoInterno(c), e.fontSize ?? 20, e.fontFamily);
      const m = medir(texto, e.fontSize ?? 20, e.fontFamily, e.lineHeight);
      const meio = centro(caixaDe({ ...c, angle: 0 }));
      const [x, y] = [arredondar(meio.x - m.width / 2), arredondar(meio.y - m.height / 2)];
      if (e.x === x && e.y === y && e.text === texto) return e;
      return mudar(e, { text: texto, x, y, ...m });
    }
    if (!ehLinha(e) || (!e.startBinding && !e.endBinding)) return e;
    const a = e.startBinding ? vivos.get(e.startBinding.elementId) : undefined;
    const b = e.endBinding ? vivos.get(e.endBinding.elementId) : undefined;
    const pontos = pontosDe(e);
    if (pontos.length < 2) return e;
    const alvoDe = (f: Elemento | undefined, vizinho: Ponto) => (f ? centro(caixaDe(f)) : vizinho);
    const ultimo = pontos.length - 1;
    const dois = pontos.length === 2;
    const novos = [...pontos];
    if (a) novos[0] = borda(a, dois ? alvoDe(b, pontos[1]!) : pontos[1]!);
    if (b) novos[ultimo] = borda(b, dois ? alvoDe(a, pontos[0]!) : pontos[ultimo - 1]!);
    const solta = {
      startBinding: a ? e.startBinding : null,
      endBinding: b ? e.endBinding : null,
    };
    const parado = novos.every((p, i) => Math.hypot(p.x - pontos[i]!.x, p.y - pontos[i]!.y) < 0.02);
    if (parado && solta.startBinding === e.startBinding && solta.endBinding === e.endBinding) return e;
    return { ...comPontos(e, novos), ...solta };
  });
}

/** Os escolhidos e os textos presos neles. */
export function comPresos(elementos: readonly Elemento[], ids: ReadonlySet<string>): Set<string> {
  return new Set(elementos.filter((e) => ids.has(e.id) || (e.containerId && ids.has(e.containerId))).map((e) => e.id));
}

/** Quem faz parte de um grupo é escolhido junto; o texto preso escolhe a sua forma. */
export function completarSelecao(elementos: readonly Elemento[], ids: Iterable<string>): Set<string> {
  const escolhidos = new Set(ids);
  const grupos = new Set<string>();
  for (const e of elementos) {
    if (!escolhidos.has(e.id)) continue;
    if (e.containerId && elementos.some((c) => c.id === e.containerId)) {
      escolhidos.delete(e.id);
      escolhidos.add(e.containerId);
    }
    const fora = e.groupIds.at(-1);
    if (fora !== undefined) grupos.add(fora);
  }
  for (const e of elementos) if (!e.containerId && e.groupIds.some((g) => grupos.has(g))) escolhidos.add(e.id);
  return escolhidos;
}

export function deslocar(elementos: readonly Elemento[], ids: ReadonlySet<string>, dx: number, dy: number): Elemento[] {
  const todos = comPresos(elementos, ids);
  return acomodar(
    elementos.map((e) => {
      if (!todos.has(e.id)) return e;
      // Seta arrastada sozinha se solta das formas; junto com elas, continua presa.
      const solta = ehLinha(e)
        ? {
            startBinding: e.startBinding && ids.has(e.startBinding.elementId) ? e.startBinding : null,
            endBinding: e.endBinding && ids.has(e.endBinding.elementId) ? e.endBinding : null,
          }
        : {};
      return mudar(e, { x: arredondar(e.x + dx), y: arredondar(e.y + dy), ...solta });
    }),
  );
}

export function apagar(elementos: readonly Elemento[], ids: ReadonlySet<string>): Elemento[] {
  const todos = comPresos(elementos, ids);
  return acomodar(
    elementos
      .filter((e) => !todos.has(e.id))
      .map((e) =>
        e.boundElements?.some((b) => todos.has(b.id))
          ? mudar(e, { boundElements: e.boundElements.filter((b) => !todos.has(b.id)) })
          : e,
      ),
  );
}

/** Estica da caixa `de` para a caixa `para`; o texto solto muda de tamanho de letra. */
export function esticar(elementos: readonly Elemento[], ids: ReadonlySet<string>, de: Caixa, para: Caixa): Elemento[] {
  const kx = de.w === 0 ? 1 : para.w / de.w;
  const ky = de.h === 0 ? 1 : para.h / de.h;
  return acomodar(
    elementos.map((e) => {
      if (!ids.has(e.id)) return e;
      const x = arredondar(para.x + (e.x - de.x) * kx);
      const y = arredondar(para.y + (e.y - de.y) * ky);
      if (temPontos(e)) {
        return mudar(e, {
          x,
          y,
          points: (e.points ?? []).map(([px, py]) => [arredondar(px * kx), arredondar(py * ky)] as const),
          width: arredondar(e.width * kx),
          height: arredondar(e.height * ky),
        });
      }
      if (e.type === "text") {
        const fontSize = Math.max(6, arredondar((e.fontSize ?? 20) * Math.max(0.05, ky)));
        return mudar(e, { x, y, fontSize, ...medir(e.text ?? "", fontSize, e.fontFamily, e.lineHeight) });
      }
      return mudar(e, { x, y, width: arredondar(e.width * kx), height: arredondar(e.height * ky) });
    }),
  );
}

export function duplicar(
  elementos: readonly Elemento[],
  copiados: readonly Elemento[],
  dx: number,
  dy: number,
): { elementos: Elemento[]; novos: Set<string> } {
  const ids = new Map<string, string>();
  const trocar = (id: string) => {
    if (!ids.has(id)) ids.set(id, novoId());
    return ids.get(id)!;
  };
  const presentes = new Set(copiados.map((e) => e.id));
  const ligada = (l: Ligacao | null | undefined) =>
    l && presentes.has(l.elementId) ? { ...l, elementId: trocar(l.elementId) } : null;
  const copias = copiados.map((e) => ({
    ...e,
    id: trocar(e.id),
    x: e.x + dx,
    y: e.y + dy,
    seed: sorteio(),
    version: 1,
    groupIds: e.groupIds.map(trocar),
    boundElements: e.boundElements?.filter((b) => presentes.has(b.id)).map((b) => ({ ...b, id: trocar(b.id) })) ?? null,
    ...(e.type === "text" ? { containerId: e.containerId && presentes.has(e.containerId) ? trocar(e.containerId) : null } : {}),
    ...(ehLinha(e) ? { startBinding: ligada(e.startBinding), endBinding: ligada(e.endBinding) } : {}),
  }));
  const novos = new Set(copias.filter((e) => !e.containerId).map((e) => e.id));
  return { elementos: acomodar([...elementos, ...copias]), novos };
}

export type Ordem = "frente" | "tras";

export function ordenar(elementos: readonly Elemento[], ids: ReadonlySet<string>, ordem: Ordem): Elemento[] {
  const todos = comPresos(elementos, ids);
  const [dentro, fora] = [elementos.filter((e) => todos.has(e.id)), elementos.filter((e) => !todos.has(e.id))];
  return ordem === "frente" ? [...fora, ...dentro] : [...dentro, ...fora];
}

/** Escreve num elemento: o próprio texto, ou o texto preso no meio de uma forma. */
export function escrever(
  elementos: readonly Elemento[],
  alvo: Elemento,
  texto: string,
  estilo: Estilo,
): Elemento[] {
  const limpo = texto.replace(/\r\n?/gu, "\n").replace(/\s+$/u, "");
  if (alvo.type === "text") {
    if (limpo === "") return apagar(elementos, new Set([alvo.id]));
    const novo = mudar(alvo, { text: limpo, originalText: limpo, ...medir(limpo, alvo.fontSize ?? 20, alvo.fontFamily, alvo.lineHeight) });
    const existe = elementos.some((e) => e.id === alvo.id);
    return acomodar(existe ? elementos.map((e) => (e.id === alvo.id ? novo : e)) : [...elementos, novo]);
  }
  const preso = elementos.find((e) => e.containerId === alvo.id);
  if (preso) return escrever(elementos, preso, texto, estilo);
  if (limpo === "") return [...elementos];
  const novo = criar("text", 0, 0, { ...estilo, strokeColor: alvo.strokeColor }, {
    originalText: limpo,
    containerId: alvo.id,
    textAlign: "center",
    verticalAlign: "middle",
    groupIds: alvo.groupIds,
  });
  return acomodar(
    elementos.flatMap((e) =>
      e.id === alvo.id
        ? [mudar(e, { boundElements: [...(e.boundElements ?? []), { id: novo.id, type: "text" }] }), novo]
        : [e],
    ),
  );
}

/** Cartão de uma nota: um retângulo com o nome dela e a ligação. */
export function cartaoDeNota(elementos: readonly Elemento[], meio: Ponto, alvo: string, titulo: string, estilo: Estilo) {
  const largura = Math.max(140, Math.min(320, larguraDoTexto(titulo, 20, estilo.fontFamily) + 40));
  const cartao = criar(
    "rectangle",
    arredondar(meio.x - largura / 2),
    arredondar(meio.y - 36),
    { ...estilo, fillStyle: "solid", backgroundColor: "#2b2825", strokeWidth: 1 },
    { width: arredondar(largura), height: 72, link: `[[${alvo}]]` },
  );
  return { elementos: escrever([...elementos, cartao], cartao, titulo, { ...estilo, fontSize: 20 }), id: cartao.id };
}

const WIKI = /\[\[([^[\]|\n]{1,400})(?:\|[^[\]\n]{0,400})?\]\]/gu;

/** Notas a que o desenho liga: pelo campo de ligação e por `[[...]]` escrito num texto. */
export function ligacoesDaCena(elementos: readonly Elemento[]): { alvo: string; nome: string }[] {
  const achadas = new Map<string, { alvo: string; nome: string }>();
  for (const e of elementos) {
    if (e.isDeleted) continue;
    for (const m of `${e.link ?? ""} ${e.originalText ?? e.text ?? ""}`.matchAll(WIKI)) {
      const alvo = m[1]!.split("#")[0]!.trim();
      if (alvo !== "" && !achadas.has(alvo)) achadas.set(alvo, { alvo, nome: alvo.split("/").at(-1) ?? alvo });
    }
  }
  return [...achadas.values()];
}

/** Tremido reproduzível do traço à mão de um elemento. */
export const tremido = (e: Elemento): (() => number) => aleatorio(e.seed || 1);
