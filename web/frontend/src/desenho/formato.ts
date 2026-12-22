// O canvas dentro de um arquivo Markdown.
//
// O desenho é um bloco de código `excalidraw` com a cena no formato aberto do Excalidraw (dá para
// copiar o bloco e abrir em excalidraw.com). Depois dele, os textos e as ligações do desenho
// aparecem em Markdown comum, para a busca e o grafo acharem a nota. Essa parte é refeita a cada
// gravação; o que mais houver na nota fica como está.

import { ligacoesDaCena, type Elemento } from "./cena";

export const LINGUAGEM = "excalidraw";
export const FUNDO = "#121110";
const TEXTOS = "## Textos do canvas";
const LIGACOES = "## Ligações do canvas";
const ABRE = /^ {0,3}(`{3,}|~{3,})[ \t]*excalidraw[ \t]*$/u;
const MAX_ELEMENTOS = 20_000;

export interface Canvas {
  elementos: Elemento[];
  /** `appState`, `files` e o que mais vier no arquivo. */
  resto: Record<string, unknown>;
  antes: string;
  depois: string;
}

const numero = (v: unknown, padrao: number): number => (typeof v === "number" && Number.isFinite(v) ? v : padrao);
const texto = (v: unknown, padrao: string): string => (typeof v === "string" ? v : padrao);
const COR = /^(?:#[0-9a-f]{3,8}|transparent|[a-z]{3,20})$/iu;

/** Só entra elemento com a forma certa; campos desconhecidos passam junto. */
function lerElemento(v: unknown): Elemento | null {
  if (typeof v !== "object" || v === null) return null;
  const o = v as Record<string, unknown>;
  if (typeof o.id !== "string" || typeof o.type !== "string" || o.isDeleted === true) return null;
  const pontos = Array.isArray(o.points)
    ? (o.points as unknown[]).filter(
        (p): p is [number, number] => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]),
      )
    : undefined;
  if (["arrow", "line", "freedraw"].includes(o.type) && !pontos?.length) return null;
  const cor = (c: unknown, padrao: string) => (COR.test(texto(c, "")) ? (c as string) : padrao);
  return {
    ...o,
    id: o.id,
    type: o.type,
    x: numero(o.x, 0),
    y: numero(o.y, 0),
    width: numero(o.width, 0),
    height: numero(o.height, 0),
    angle: numero(o.angle, 0),
    strokeColor: cor(o.strokeColor, "#ebd5b3"),
    backgroundColor: cor(o.backgroundColor, "transparent"),
    fillStyle: texto(o.fillStyle, "solid") as Elemento["fillStyle"],
    strokeWidth: Math.max(0.5, Math.min(40, numero(o.strokeWidth, 2))),
    strokeStyle: texto(o.strokeStyle, "solid") as Elemento["strokeStyle"],
    roughness: Math.max(0, Math.min(3, numero(o.roughness, 1))),
    opacity: Math.max(0, Math.min(100, numero(o.opacity, 100))),
    groupIds: Array.isArray(o.groupIds) ? o.groupIds.filter((g) => typeof g === "string") : [],
    roundness: typeof o.roundness === "object" ? (o.roundness as Elemento["roundness"]) : null,
    seed: numero(o.seed, 1),
    version: numero(o.version, 1),
    isDeleted: false,
    boundElements: Array.isArray(o.boundElements) ? (o.boundElements as Elemento["boundElements"]) : null,
    link: typeof o.link === "string" && o.link !== "" ? o.link : null,
    locked: o.locked === true,
    ...(pontos ? { points: pontos } : {}),
    ...(o.type === "text"
      ? {
          text: texto(o.text, ""),
          originalText: texto(o.originalText, texto(o.text, "")),
          fontSize: Math.max(4, Math.min(600, numero(o.fontSize, 20))),
          fontFamily: numero(o.fontFamily, 5),
          lineHeight: numero(o.lineHeight, 1.25),
        }
      : {}),
  };
}

/** A cena de um bloco `excalidraw`; `null` se não for uma. */
export function lerCena(json: string): Pick<Canvas, "elementos" | "resto"> | null {
  try {
    const dados = JSON.parse(json) as Record<string, unknown>;
    if (typeof dados !== "object" || dados === null || !Array.isArray(dados.elements)) return null;
    const { elements, ...resto } = dados;
    const elementos = (elements as unknown[]).slice(0, MAX_ELEMENTOS).flatMap((e) => lerElemento(e) ?? []);
    return { elementos, resto };
  } catch {
    return null;
  }
}

function tirarGerado(depois: string): string {
  let gerado = false;
  return depois
    .split("\n")
    .filter((l) => {
      if (l === TEXTOS || l === LIGACOES) gerado = true;
      else if (/^#{1,2} /u.test(l)) gerado = false;
      return !gerado;
    })
    .join("\n")
    .trim();
}

/** Abre o canvas de uma nota; `null` quando há um bloco `excalidraw` que não dá para ler. */
export function lerCanvas(markdown: string): Canvas | null {
  const linhas = markdown.replace(/\r\n?/gu, "\n").split("\n");
  const de = linhas.findIndex((l) => ABRE.test(l));
  if (de < 0) return { elementos: [], resto: {}, antes: markdown.trim(), depois: "" };
  const marca = ABRE.exec(linhas[de]!)![1]!;
  const fecho = new RegExp(`^ {0,3}${marca[0]!}{${marca.length},}[ \\t]*$`, "u");
  const ate = linhas.findIndex((l, i) => i > de && fecho.test(l));
  if (ate < 0) return null;
  const cena = lerCena(linhas.slice(de + 1, ate).join("\n"));
  if (cena === null) return null;
  return {
    ...cena,
    antes: linhas.slice(0, de).join("\n").trim(),
    depois: tirarGerado(linhas.slice(ate + 1).join("\n")),
  };
}

const escapar = (linha: string): string =>
  linha
    .replace(/[\\`*_[\]<>#$~=%&|!^]/gu, "\\$&")
    .replace(/^([-+])(?=\s|$)/u, "\\$1")
    .replace(/^(\d{1,9})([.)])(?=\s|$)/u, "$1\\$2");

export function escreverCanvas(c: Canvas): string {
  const { appState, files, ...outros } = c.resto;
  const comum = (v: unknown) => (typeof v === "object" && v !== null ? v : {});
  const cabeca = JSON.stringify({ ...outros, type: "excalidraw", version: 2, source: "prometeu" }).slice(0, -1);
  // Um elemento por linha: a diferença entre duas versões do arquivo fica legível.
  const elementos = c.elementos.map((e) => JSON.stringify(e)).join(",\n");
  const estado = JSON.stringify({ gridSize: null, viewBackgroundColor: FUNDO, ...comum(appState) });
  const bloco = [
    `\`\`\`${LINGUAGEM}`,
    `${cabeca},"elements":[${elementos === "" ? "" : `\n${elementos}\n`}],"appState":${estado},"files":${JSON.stringify(comum(files))}}`,
    "```",
  ].join("\n");
  const textos = c.elementos
    .filter((e) => e.type === "text" && (e.originalText ?? e.text ?? "").trim() !== "")
    .map((e) =>
      (e.originalText ?? e.text ?? "")
        .split("\n")
        .map((l) => escapar(l.trim()))
        .filter((l) => l !== "")
        .join("  \n"),
    );
  const ligacoes = ligacoesDaCena(c.elementos).map((l) => `- [[${l.alvo}]]`);
  return `${[
    c.antes,
    bloco,
    textos.length > 0 ? `${TEXTOS}\n\n${textos.join("\n\n")}` : "",
    ligacoes.length > 0 ? `${LIGACOES}\n\n${ligacoes.join("\n")}` : "",
    c.depois,
  ]
    .filter((p) => p !== "")
    .join("\n\n")}\n`;
}
