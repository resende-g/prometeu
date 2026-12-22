// Ícones que a folha do Gabriel não tem (as duas vistas do cosmos), no mesmo traço de 1,5 px.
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
} satisfies Record<string, { x: number; y: number; formas: readonly FormaIcone[] }>;
