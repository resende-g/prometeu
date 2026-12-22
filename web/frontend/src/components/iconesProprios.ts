// Ícones que a folha do Gabriel não tem (as três vistas do cosmos e o editor), no mesmo traço de 1,5 px.
import type { FormaIcone } from "./iconesKit";

const TRACO = {
  stroke: "currentColor",
  strokeWidth: "1.5",
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;
const HEMISFERIO =
  "M12 5.6C12 4.1 10.9 3 9.5 3C8.1 3 7 4 6.9 5.4C5.3 5.7 4.2 7 4.2 8.6C4.2 9.2 4.3 9.7 4.6 10.2C3.6 10.9 3 12.1 3 13.4C3 15 3.9 16.4 5.3 17C5.4 19.2 7 21 9 21C10.7 21 12 19.7 12 18Z";
const SULCOS = "M7 9C8 9 8.9 9.6 9.2 10.6M6.4 14.6C7.5 14.7 8.5 14.2 9.1 13.3M8.6 18C8.7 17.2 9.2 16.6 9.9 16.3";
const ESPELHO = "matrix(-1 0 0 1 24 0)";

export const ICONES_PROPRIOS = {
  universo: {
    x: 0,
    y: 0,
    formas: [
      ["circle", { cx: "12", cy: "12", r: "3.2", ...TRACO }],
      ["ellipse", { cx: "12", cy: "12", rx: "10", ry: "4.2", transform: "rotate(-28 12 12)", ...TRACO }],
      ["circle", { cx: "19.9", cy: "5.6", r: "1.5", fill: "currentColor" }],
      ["circle", { cx: "5", cy: "5", r: "0.9", fill: "currentColor" }],
      ["circle", { cx: "18.6", cy: "19.4", r: "0.9", fill: "currentColor" }],
    ],
  },
  cerebro: {
    x: 0,
    y: 0,
    formas: [
      ["path", { d: HEMISFERIO, ...TRACO }],
      ["path", { d: HEMISFERIO, transform: ESPELHO, ...TRACO }],
      ["path", { d: SULCOS, ...TRACO }],
      ["path", { d: SULCOS, transform: ESPELHO, ...TRACO }],
    ],
  },
  arvore: {
    x: 0,
    y: 0,
    formas: [
      ["path", { d: "M12 21V9M12 15.5L7.5 12M12 13L16.5 9.5M9 21H15", ...TRACO }],
      ["path", { d: "M12 3C9.6 3 7.8 4.6 7.5 6.6C5.4 6.9 4 8.5 4 10.5C4 12.8 5.8 14.4 8 14.4H8.6M12 3C14.4 3 16.2 4.6 16.5 6.6C18.6 6.9 20 8.5 20 10.5C20 12.8 18.2 14.4 16 14.4H15.4", ...TRACO }],
    ],
  },
  pasta: {
    x: 0,
    y: 0,
    formas: [
      ["path", { d: "M3.5 18.5V6.5C3.5 5.7 4.2 5 5 5H9.2L11.5 7.5H19C19.8 7.5 20.5 8.2 20.5 9V18.5C20.5 19.3 19.8 20 19 20H5C4.2 20 3.5 19.3 3.5 18.5ZM3.5 11H20.5", ...TRACO }],
    ],
  },
  lapis: {
    x: 0,
    y: 0,
    formas: [
      ["path", { d: "M4 20L4.9 15.7L15.9 4.7C16.8 3.8 18.3 3.8 19.2 4.7C20.1 5.6 20.1 7.1 19.2 8L8.2 19L4 20Z", ...TRACO }],
      ["path", { d: "M14 6.6L17.3 9.9", ...TRACO }],
    ],
  },
  lixeira: {
    x: 0,
    y: 0,
    formas: [
      ["path", { d: "M4 6.5H20M9.5 6.5V4H14.5V6.5M6.2 6.5L7 20H17L17.8 6.5M10 10.5V16M14 10.5V16", ...TRACO }],
    ],
  },
  canvas: {
    x: 0,
    y: 0,
    formas: [
      ["rect", { x: "3.5", y: "4.5", width: "8", height: "6.5", rx: "1", ...TRACO }],
      ["circle", { cx: "17", cy: "16.5", r: "3.6", ...TRACO }],
      ["path", { d: "M7.5 11C7.5 14.5 9.5 16.5 13.2 16.5M11.2 14.6L13.3 16.5L11.2 18.4", ...TRACO }],
    ],
  },
  selecionar: {
    x: 0,
    y: 0,
    formas: [["path", { d: "M5.5 4L18.5 10.5L12.8 12.4L10.5 18L5.5 4Z", ...TRACO }]],
  },
  mao: {
    x: 0,
    y: 0,
    formas: [
      ["path", { d: "M8 12V6.3C8 5.5 8.6 5 9.3 5C10 5 10.6 5.5 10.6 6.3V11M10.6 10.5V4.8C10.6 4 11.2 3.5 11.9 3.5C12.6 3.5 13.2 4 13.2 4.8V10.5M13.2 11V5.8C13.2 5 13.8 4.5 14.5 4.5C15.2 4.5 15.8 5 15.8 5.8V12M15.8 11.5V8.6C15.8 7.8 16.4 7.3 17.1 7.3C17.8 7.3 18.4 7.8 18.4 8.6V14.5C18.4 18 16.2 20.5 13 20.5C10.3 20.5 8.9 19.2 7.7 17.2L5.4 13.4C5 12.7 5.2 12 5.8 11.7C6.4 11.4 7 11.6 7.4 12.2L8 13", ...TRACO }],
    ],
  },
  retangulo: { x: 0, y: 0, formas: [["rect", { x: "4", y: "6", width: "16", height: "12", rx: "1.5", ...TRACO }]] },
  losango: { x: 0, y: 0, formas: [["path", { d: "M12 3.8L20.2 12L12 20.2L3.8 12Z", ...TRACO }]] },
  elipse: { x: 0, y: 0, formas: [["ellipse", { cx: "12", cy: "12", rx: "8.5", ry: "6.5", ...TRACO }]] },
  flecha: { x: 0, y: 0, formas: [["path", { d: "M5 19L19 5M10.5 5H19V13.5", ...TRACO }]] },
  linha: { x: 0, y: 0, formas: [["path", { d: "M5 19L19 5", ...TRACO }]] },
  texto: { x: 0, y: 0, formas: [["path", { d: "M5.5 7.5V5H18.5V7.5M12 5V19M9.5 19H14.5", ...TRACO }]] },
  borracha: {
    x: 0,
    y: 0,
    formas: [
      ["path", { d: "M9.5 19.5L4.7 14.7C4 14 4 13 4.7 12.3L12.8 4.2C13.5 3.5 14.5 3.5 15.2 4.2L19.8 8.8C20.5 9.5 20.5 10.5 19.8 11.2L11.5 19.5H9.5ZM11.5 19.5H20M8.6 8.4L15.6 15.4", ...TRACO }],
    ],
  },
  desfazer: { x: 0, y: 0, formas: [["path", { d: "M8.5 5L4.5 9L8.5 13M4.5 9H14C17.3 9 19.5 11.2 19.5 14C19.5 16.8 17.3 19 14 19H9", ...TRACO }]] },
  refazer: { x: 0, y: 0, formas: [["path", { d: "M15.5 5L19.5 9L15.5 13M19.5 9H10C6.7 9 4.5 11.2 4.5 14C4.5 16.8 6.7 19 10 19H15", ...TRACO }]] },
  marcadores: { x: 0, y: 0, formas: [["path", { d: "M9 6.5H20M9 12H20M9 17.5H20M4.5 6.5H4.6M4.5 12H4.6M4.5 17.5H4.6", ...TRACO, strokeWidth: "1.8" }]] },
  numerada: { x: 0, y: 0, formas: [["path", { d: "M10 6.5H20M10 12H20M10 17.5H20M4 5L5.3 4.3V8.6M4 13.4C4.2 12.5 6.6 12.4 6.4 13.9C6.3 14.8 4.6 15.6 4 16.6H6.6", ...TRACO }]] },
  tarefas: { x: 0, y: 0, formas: [["path", { d: "M12 6.5H20M12 17H20M4 6.5L5.8 8.3L9 5M4.3 14.5H8.7V19.5H4.3Z", ...TRACO }]] },
  citacao: { x: 0, y: 0, formas: [["path", { d: "M5 5V19M9 8H19M9 12H19M9 16H15", ...TRACO }]] },
  tabela: { x: 0, y: 0, formas: [["path", { d: "M4 5H20V19H4ZM4 9.7H20M4 14.3H20M12 5V19", ...TRACO }]] },
  codigo: { x: 0, y: 0, formas: [["path", { d: "M8.5 7L3.8 12L8.5 17M15.5 7L20.2 12L15.5 17", ...TRACO }]] },
  painel: { x: 0, y: 0, formas: [["path", { d: "M4 5H20V19H4ZM14.5 5V19M16.8 9H17.8M16.8 12H17.8", ...TRACO }]] },
} satisfies Record<string, { x: number; y: number; formas: readonly FormaIcone[] }>;
