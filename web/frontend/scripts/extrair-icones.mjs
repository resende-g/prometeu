/* global URL, process, document, console */
// Extrai os ícones de docs/brand/fonte/icones.svg (folha fornecida pelo Gabriel em 2026-12-21)
// para src/components/iconesKit.ts. Cada forma é medida no navegador (getBBox) e vai para a
// célula 24 × 24 da grade da folha; a cor #717171 vira currentColor.
// Uso, em web/frontend: node scripts/extrair-icones.mjs   (Playwright de desenvolvimento)
import { chromium } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const aqui = (p) => fileURLToPath(new URL(p, import.meta.url));
const FONTE = aqui("../../../docs/brand/fonte/icones.svg");
const SAIDA = aqui("../src/components/iconesKit.ts");

// célula da folha (grupo-linha-coluna) → nome usado na interface
const NOMES = {
  "seta-1-2": "seta-baixo", "seta-1-3": "seta-cima", "seta-1-4": "seta-direita",
  "seta-1-5": "seta-esquerda", "seta-1-10": "chevron-cima", "seta-1-11": "chevron-baixo",
  "seta-1-12": "chevron-direita", "seta-1-13": "chevron-esquerda", "seta-1-15": "alternar",
  "seta-1-16": "atualizar", "seta-1-17": "expandir", "seta-2-0": "recolher",
  "ui-0-0": "menos", "ui-0-1": "mais", "ui-0-2": "confirmar", "ui-0-3": "fechar",
  "ui-0-4": "menu", "ui-0-5": "buscar", "ui-0-6": "documento", "ui-0-7": "arquivo",
  "ui-0-8": "arquivo-mais", "ui-0-10": "camadas", "ui-0-11": "cadeado",
  "ui-0-15": "copiar", "ui-0-16": "filtrar", "ui-1-0": "ajustes", "ui-1-1": "configuracoes",
  "ui-1-2": "enviar", "ui-1-6": "inicio", "ui-1-8": "info", "ui-1-10": "ok-caixa",
  "ui-1-11": "mais-opcoes", "ui-1-13": "grade", "ui-1-16": "entrar", "ui-1-17": "sair",
  "ui-2-0": "baixar", "ui-2-1": "upload", "ui-2-2": "mostrar", "ui-2-3": "ocultar",
  "ui-2-10": "compartilhar", "ui-2-11": "link", "ui-2-13": "carregando", "ui-2-14": "sino",
  "ui-2-15": "anexo", "ui-2-16": "erro",
};
const LINHAS = { seta: [280, 328, 376], ui: [696, 744, 792] };
const ATRIBUTOS = {
  d: "d", cx: "cx", cy: "cy", r: "r", rx: "rx", ry: "ry", x: "x", y: "y",
  width: "width", height: "height", fill: "fill", stroke: "stroke",
  "stroke-width": "strokeWidth", "stroke-linecap": "strokeLinecap",
  "stroke-linejoin": "strokeLinejoin", "fill-rule": "fillRule", "clip-rule": "clipRule",
};

const navegador = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
const pagina = await navegador.newPage();
await pagina.setContent(readFileSync(FONTE, "utf8"));
const formas = await pagina.evaluate(() =>
  Array.from(document.querySelector("svg").children).map((el) => {
    const c = el.getBBox();
    return {
      tag: el.tagName, cx: c.x + c.width / 2, cy: c.y + c.height / 2, w: c.width,
      attrs: Object.fromEntries(Array.from(el.attributes).map((a) => [a.name, a.value])),
    };
  }),
);
await navegador.close();

const icones = {};
for (const f of formas) {
  const cor = (f.attrs.stroke ?? "") + (f.attrs.fill ?? "");
  if (!cor.includes("717171") || f.w > 40) continue;
  for (const [grupo, ys] of Object.entries(LINHAS)) {
    ys.forEach((y, linha) => {
      if (Math.abs(f.cy - y) > 12.5) return;
      const coluna = Math.round((f.cx - 520) / 48);
      const nome = NOMES[`${grupo}-${linha}-${coluna}`];
      if (!nome) return;
      const props = {};
      for (const [k, v] of Object.entries(f.attrs)) {
        if (!(k in ATRIBUTOS)) continue;
        props[ATRIBUTOS[k]] = (k === "stroke" || k === "fill") && v !== "none" ? "currentColor" : v;
      }
      const icone = (icones[nome] ??= { x: 508 + 48 * coluna, y: y - 12, formas: [] });
      icone.formas.push([f.tag, props]);
    });
  }
}
const faltam = Object.values(NOMES).filter((n) => !icones[n]);
if (faltam.length) throw new Error(`ícones sem forma: ${faltam.join(", ")}`);
const ordenados = Object.fromEntries(Object.keys(icones).sort().map((k) => [k, icones[k]]));
writeFileSync(
  SAIDA,
  `// Gerado por scripts/extrair-icones.mjs a partir de docs/brand/fonte/icones.svg. Não edite.\n` +
    `// Cada ícone ocupa a célula 24 × 24 que começa em (x, y) na folha original.\n\n` +
    `export type FormaIcone = readonly [tag: "path" | "circle" | "rect" | "ellipse", props: Readonly<Record<string, string>>];\n\n` +
    `export const ICONES_KIT = ${JSON.stringify(ordenados, null, 2)} as const satisfies Record<string, { x: number; y: number; formas: readonly FormaIcone[] }>;\n\n` +
    `export type NomeIconeKit = keyof typeof ICONES_KIT;\n`,
);
console.log(`${Object.keys(icones).length} ícones em ${SAIDA}`);
