// O traço à mão do canvas: cada forma vira linhas levemente tortas, sempre as mesmas para a mesma
// semente. Primeiro a geometria (pura), depois a pintura num canvas 2D.

import { ALTURA_LINHA, caixaDe, centro, familia, temPontos, tremido, type Elemento } from "./cena";

type P = readonly [number, number];
/** `M` começa, `L` risca reto, `Q` e `C` riscam em curva. */
export type Risco = ["M", number, number] | ["L", number, number] | ["Q", number, number, number, number] | ["C", number, number, number, number, number, number];

export interface Desenho {
  /** Contorno exato, para o preenchimento sólido. */
  contorno: readonly P[];
  tracos: readonly Risco[];
  hachura: readonly Risco[];
}

function linhaTorta(a: P, b: P, r: () => number, forca: number): Risco[] {
  const longe = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const f = forca * Math.min(2.2, 0.4 + longe / 120);
  const t = (k = 1) => (r() - 0.5) * 2 * f * k;
  const meio = 0.2 + r() * 0.2;
  const [barriga, lado] = [t(1.4), t(1.4)];
  const em = (k: number): P => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
  const [m1, m2] = [em(meio), em(1 - meio)];
  return [
    ["M", a[0] + t(0.6), a[1] + t(0.6)],
    ["C", m1[0] + barriga, m1[1] + lado, m2[0] + barriga, m2[1] + lado, b[0] + t(0.6), b[1] + t(0.6)],
  ];
}

function curvaPor(pontos: readonly P[], fechada = false): Risco[] {
  if (pontos.length < 3) return pontos.map((p, i) => [i === 0 ? "M" : "L", p[0], p[1]] as Risco);
  const meio = (a: P, b: P): P => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const n = pontos.length;
  if (fechada) {
    const inicio = meio(pontos[n - 1]!, pontos[0]!);
    return [
      ["M", ...inicio],
      ...pontos.map((p, i): Risco => ["Q", p[0], p[1], ...meio(p, pontos[(i + 1) % n]!)]),
    ];
  }
  const saida: Risco[] = [["M", ...pontos[0]!]];
  for (let i = 1; i < n - 1; i++) saida.push(["Q", ...pontos[i]!, ...(i === n - 2 ? pontos[n - 1]! : meio(pontos[i]!, pontos[i + 1]!))]);
  return saida;
}

function elipse(cx: number, cy: number, a: number, b: number, quantos = 24, r?: () => number, forca = 0): P[] {
  const gira = r ? r() * Math.PI * 2 : 0;
  return Array.from({ length: quantos }, (_, i) => {
    const t = gira + (i / quantos) * Math.PI * 2;
    const k = r ? (r() - 0.5) * 2 * forca : 0;
    return [cx + Math.cos(t) * (a + k), cy + Math.sin(t) * (b + k)] as const;
  });
}

function retanguloRedondo(w: number, h: number, raio: number): P[] {
  const cantos: [number, number, number][] = [
    [w - raio, raio, -Math.PI / 2],
    [w - raio, h - raio, 0],
    [raio, h - raio, Math.PI / 2],
    [raio, raio, Math.PI],
  ];
  return cantos.flatMap(([x, y, de]) =>
    Array.from({ length: 6 }, (_, i) => {
      const t = de + (i / 5) * (Math.PI / 2);
      return [x + Math.cos(t) * raio, y + Math.sin(t) * raio] as const;
    }),
  );
}

/** Riscos paralelos dentro de um polígono convexo. */
function hachurar(poligono: readonly P[], angulo: number, passo: number, r: () => number, forca: number): Risco[] {
  const [c, s] = [Math.cos(-angulo), Math.sin(-angulo)];
  const girados = poligono.map(([x, y]): P => [x * c - y * s, x * s + y * c]);
  const ys = girados.map((p) => p[1]);
  const saida: Risco[] = [];
  for (let y = Math.min(...ys) + passo / 2; y < Math.max(...ys) && saida.length < 4000; y += passo) {
    const cortes: number[] = [];
    girados.forEach((a, i) => {
      const b = girados[(i + 1) % girados.length]!;
      if (a[1] <= y !== b[1] <= y) cortes.push(a[0] + ((y - a[1]) / (b[1] - a[1])) * (b[0] - a[0]));
    });
    cortes.sort((a, b) => a - b);
    for (let i = 0; i + 1 < cortes.length; i += 2) {
      const volta = (x: number): P => [x * c + y * s, -x * s + y * c];
      saida.push(...linhaTorta(volta(cortes[i]!), volta(cortes[i + 1]!), r, forca * 0.5));
    }
  }
  return saida;
}

function ponta(de: P, ate: P, tipo: string, w: number, r: () => number, forca: number): Risco[] {
  const longe = Math.hypot(ate[0] - de[0], ate[1] - de[1]);
  if (longe < 1) return [];
  const tamanho = Math.min(longe / 2, 14 + w * 3);
  const rumo = Math.atan2(ate[1] - de[1], ate[0] - de[0]);
  const asa = (abre: number): P => [ate[0] - Math.cos(rumo + abre) * tamanho, ate[1] - Math.sin(rumo + abre) * tamanho];
  if (tipo === "bar") {
    const [dx, dy] = [Math.cos(rumo + Math.PI / 2) * tamanho * 0.5, Math.sin(rumo + Math.PI / 2) * tamanho * 0.5];
    return linhaTorta([ate[0] - dx, ate[1] - dy], [ate[0] + dx, ate[1] + dy], r, forca);
  }
  if (/circle|dot/u.test(tipo)) return curvaPor(elipse(ate[0], ate[1], tamanho * 0.3, tamanho * 0.3, 12), true);
  const [a, b] = [asa(0.42), asa(-0.42)];
  return [
    ...linhaTorta(ate, a, r, forca * 0.6),
    ...linhaTorta(ate, b, r, forca * 0.6),
    ...(/triangle/u.test(tipo) ? linhaTorta(a, b, r, forca * 0.6) : []),
  ];
}

const guardados = new WeakMap<Elemento, Desenho>();

/** Os riscos de um elemento, em coordenadas próprias (a origem é `x`, `y`). */
export function riscosDe(e: Elemento): Desenho {
  const antes = guardados.get(e);
  if (antes) return antes;
  const r = tremido(e);
  const forca = e.roughness;
  const [w, h] = [e.width, e.height];
  let contorno: P[] = [];
  let tracos: Risco[] = [];
  const vezes = e.strokeStyle === "solid" && forca > 0 ? 2 : 1;
  if (temPontos(e)) {
    const pontos = (e.points ?? []) as readonly P[];
    if (e.type === "freedraw") tracos = pontos.length === 1 ? [["M", 0, 0], ["L", 0.1, 0.1]] : curvaPor(pontos);
    else {
      for (let v = 0; v < vezes; v++) {
        if (e.roundness && pontos.length > 2) {
          tracos.push(...curvaPor(pontos.map(([x, y]): P => [x + (r() - 0.5) * forca * 1.5, y + (r() - 0.5) * forca * 1.5])));
        } else for (let i = 1; i < pontos.length; i++) tracos.push(...linhaTorta(pontos[i - 1]!, pontos[i]!, r, forca));
      }
      const n = pontos.length;
      if (n > 1 && e.endArrowhead) tracos.push(...ponta(pontos[n - 2]!, pontos[n - 1]!, e.endArrowhead, e.strokeWidth, r, forca));
      if (n > 1 && e.startArrowhead) tracos.push(...ponta(pontos[1]!, pontos[0]!, e.startArrowhead, e.strokeWidth, r, forca));
    }
    const [i, f] = [pontos[0]!, pontos.at(-1)!];
    if (e.type === "line" && pontos.length > 2 && Math.hypot(i[0] - f[0], i[1] - f[1]) < 4) contorno = [...pontos];
  } else if (e.type === "ellipse") {
    contorno = elipse(w / 2, h / 2, Math.abs(w / 2), Math.abs(h / 2), 40);
    for (let v = 0; v < vezes; v++) {
      tracos.push(...curvaPor(elipse(w / 2, h / 2, Math.abs(w / 2), Math.abs(h / 2), 24, r, Math.min(1.4, Math.abs(w) / 60) * forca), true));
    }
  } else if (e.type !== "text") {
    const cantos: P[] =
      e.type === "diamond"
        ? [
            [w / 2, 0],
            [w, h / 2],
            [w / 2, h],
            [0, h / 2],
          ]
        : [
            [0, 0],
            [w, 0],
            [w, h],
            [0, h],
          ];
    const raio = e.type === "rectangle" && e.roundness ? Math.min(32, Math.min(Math.abs(w), Math.abs(h)) * 0.25) : 0;
    contorno = raio > 1 && w > 0 && h > 0 ? retanguloRedondo(w, h, raio) : cantos;
    for (let v = 0; v < vezes; v++) {
      if (contorno === cantos) cantos.forEach((a, i) => tracos.push(...linhaTorta(a, cantos[(i + 1) % 4]!, r, forca)));
      else {
        // Lados retos tortos, cantos em arco: o começo de cada canto é o fim do lado anterior.
        for (let c = 0; c < 4; c++) {
          const arco = contorno.slice(c * 6, c * 6 + 6);
          tracos.push(...curvaPor(arco));
          tracos.push(...linhaTorta(arco[5]!, contorno[((c + 1) % 4) * 6]!, r, forca * 0.7));
        }
      }
    }
  }
  let hachura: Risco[] = [];
  if (contorno.length > 0 && e.backgroundColor !== "transparent" && (e.fillStyle === "hachure" || e.fillStyle === "cross-hatch")) {
    const passo = Math.max(5, e.strokeWidth * 4);
    hachura = hachurar(contorno, -0.72, passo, r, forca);
    if (e.fillStyle === "cross-hatch") hachura = [...hachura, ...hachurar(contorno, 0.85, passo, r, forca)];
  }
  const pronto = { contorno, tracos, hachura };
  guardados.set(e, pronto);
  return pronto;
}

function riscar(ctx: CanvasRenderingContext2D, riscos: readonly Risco[]): void {
  ctx.beginPath();
  for (const k of riscos) {
    if (k[0] === "M") ctx.moveTo(k[1], k[2]);
    else if (k[0] === "L") ctx.lineTo(k[1], k[2]);
    else if (k[0] === "Q") ctx.quadraticCurveTo(k[1], k[2], k[3], k[4]);
    else ctx.bezierCurveTo(k[1], k[2], k[3], k[4], k[5], k[6]);
  }
  ctx.stroke();
}

export function pintarElemento(ctx: CanvasRenderingContext2D, e: Elemento): void {
  ctx.save();
  ctx.globalAlpha = e.opacity / 100;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  if (e.angle) {
    const m = centro(caixaDe({ ...e, angle: 0 }));
    ctx.translate(m.x, m.y);
    ctx.rotate(e.angle);
    ctx.translate(-m.x, -m.y);
  }
  ctx.translate(e.x, e.y);
  if (e.type === "text") {
    const tamanho = e.fontSize ?? 20;
    const altura = tamanho * (e.lineHeight ?? ALTURA_LINHA);
    ctx.font = `${tamanho}px ${familia(e.fontFamily)}`;
    ctx.fillStyle = e.strokeColor;
    ctx.textBaseline = "middle";
    ctx.textAlign = e.textAlign ?? "left";
    const x = e.textAlign === "center" ? e.width / 2 : e.textAlign === "right" ? e.width : 0;
    (e.text ?? "").split("\n").forEach((linha, i) => ctx.fillText(linha, x, altura * (i + 0.5)));
    ctx.restore();
    return;
  }
  const { contorno, tracos, hachura } = riscosDe(e);
  if (contorno.length > 0 && e.backgroundColor !== "transparent") {
    if (hachura.length > 0) {
      ctx.strokeStyle = e.backgroundColor;
      ctx.lineWidth = Math.max(1, e.strokeWidth / 2);
      riscar(ctx, hachura);
    } else {
      ctx.fillStyle = e.backgroundColor;
      ctx.beginPath();
      contorno.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
      ctx.closePath();
      ctx.fill();
    }
  }
  ctx.strokeStyle = e.strokeColor;
  ctx.lineWidth = e.type === "freedraw" ? e.strokeWidth * 1.8 : e.strokeWidth;
  if (e.strokeStyle === "dashed") ctx.setLineDash([8, 8 + e.strokeWidth]);
  else if (e.strokeStyle === "dotted") ctx.setLineDash([0.1, 5 + e.strokeWidth]);
  const conhecido = temPontos(e) || ["rectangle", "diamond", "ellipse"].includes(e.type);
  // Imagem e moldura vindas de fora: guarda-se o lugar delas.
  if (!conhecido) ctx.setLineDash([4, 6]);
  riscar(ctx, tracos);
  ctx.restore();
}

export interface Janela {
  x: number;
  y: number;
  zoom: number;
}

/** Enquadra os elementos numa tela, sem passar de 100%. */
export function enquadrar(elementos: readonly Elemento[], largura: number, altura: number, margem = 48): Janela {
  const caixas = elementos.map(caixaDe);
  if (caixas.length === 0) return { x: -largura / 2, y: -altura / 2, zoom: 1 };
  const x0 = Math.min(...caixas.map((c) => c.x));
  const y0 = Math.min(...caixas.map((c) => c.y));
  const w = Math.max(1, Math.max(...caixas.map((c) => c.x + c.w)) - x0);
  const h = Math.max(1, Math.max(...caixas.map((c) => c.y + c.h)) - y0);
  const zoom = Math.max(0.1, Math.min(1, (largura - margem * 2) / w, (altura - margem * 2) / h));
  return { x: x0 + w / 2 - largura / 2 / zoom, y: y0 + h / 2 - altura / 2 / zoom, zoom };
}

export function pintarCena(
  ctx: CanvasRenderingContext2D,
  elementos: readonly Elemento[],
  janela: Janela,
  largura: number,
  altura: number,
): void {
  ctx.save();
  ctx.scale(janela.zoom, janela.zoom);
  ctx.translate(-janela.x, -janela.y);
  const [x1, y1] = [janela.x + largura / janela.zoom, janela.y + altura / janela.zoom];
  for (const e of elementos) {
    const c = caixaDe(e);
    if (c.x > x1 + 20 || c.y > y1 + 20 || c.x + c.w < janela.x - 20 || c.y + c.h < janela.y - 20) continue;
    pintarElemento(ctx, e);
    if (e.link) pintarElo(ctx, c.x + c.w, c.y, janela.zoom);
  }
  ctx.restore();
}

/** Selo de "tem ligação" no canto do elemento, sempre do mesmo tamanho na tela. */
function pintarElo(ctx: CanvasRenderingContext2D, x: number, y: number, zoom: number): void {
  const r = 8 / zoom;
  ctx.save();
  ctx.fillStyle = "#ec2024";
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = "#000000";
  ctx.lineWidth = 1.6 / zoom;
  ctx.beginPath();
  ctx.moveTo(x - r * 0.4, y + r * 0.4);
  ctx.lineTo(x + r * 0.4, y - r * 0.4);
  ctx.lineTo(x - r * 0.1, y - r * 0.4);
  ctx.moveTo(x + r * 0.4, y - r * 0.4);
  ctx.lineTo(x + r * 0.4, y + r * 0.1);
  ctx.stroke();
  ctx.restore();
}
