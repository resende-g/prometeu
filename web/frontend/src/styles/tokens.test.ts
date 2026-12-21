import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const aqui = dirname(fileURLToPath(import.meta.url));
const ler = (nome: string): string => readFileSync(join(aqui, nome), "utf8");

type Rgba = [number, number, number, number];

/** Primeiro bloco `:root { ... }` do arquivo (valores base, sem @media). */
function tokensBase(css: string): Map<string, string> {
  const m = /:root\s*{([^}]*)}/.exec(css);
  if (!m) throw new Error("bloco :root ausente");
  const mapa = new Map<string, string>();
  for (const [, nome, valor] of m[1].matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) {
    mapa.set(nome, valor.trim());
  }
  return mapa;
}

function cor(valor: string): Rgba {
  const hex = /^#([0-9a-f]{6})$/i.exec(valor);
  if (hex) {
    const n = parseInt(hex[1], 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255, 1];
  }
  const rgba = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)$/.exec(valor);
  if (rgba) return [+rgba[1], +rgba[2], +rgba[3], rgba[4] === undefined ? 1 : +rgba[4]];
  throw new Error(`cor não suportada: ${valor}`);
}

/** Compõe `frente` (com alfa) sobre `fundo` opaco. */
function compor(frente: Rgba, fundo: Rgba): Rgba {
  const a = frente[3];
  return [0, 1, 2].map((i) => frente[i] * a + fundo[i] * (1 - a)).concat(1) as Rgba;
}

function luminancia([r, g, b]: Rgba): number {
  const lin = (c: number): number => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

function contraste(a: Rgba, b: Rgba): number {
  const [x, y] = [luminancia(a), luminancia(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

const tokens = tokensBase(ler("tokens.css"));
const t = (nome: string): Rgba => {
  const v = tokens.get(nome);
  if (v === undefined) throw new Error(`token ausente: ${nome}`);
  return cor(v);
};

const OBRIGATORIOS = [
  "--bg", "--bg-elevated", "--bg-gradient-from", "--bg-gradient-to",
  "--glass-bg", "--glass-border", "--glass-shadow",
  "--text", "--text-muted", "--accent", "--accent-hover", "--accent-on",
  "--primary", "--primary-on", "--focus-ring",
  "--danger", "--warning", "--success", "--info",
  "--node-doc", "--node-norma", "--node-secao", "--node-trecho", "--node-julgado",
  "--node-orgao", "--node-obra", "--node-pessoa", "--node-tag", "--node-url",
];

describe("tokens obrigatórios", () => {
  it.each(OBRIGATORIOS)("%s existe", (nome) => {
    expect(tokens.has(nome)).toBe(true);
  });

  it("--glass-blur existe", () => {
    expect(tokens.get("--glass-blur")).toMatch(/^blur\(\d+px\)$/);
  });

  it("usa o preto da marca no fundo", () => {
    expect(tokens.get("--bg")?.toLowerCase()).toBe("#090a0c");
  });
});

describe("contraste WCAG AA — texto ≥ 4,5:1", () => {
  const bg = t("--bg");
  const elevado = t("--bg-elevated");
  const de = t("--bg-gradient-from");
  const ate = t("--bg-gradient-to");
  // vidro é translúcido: testa sobre os extremos do degradê de fundo.
  const vidros = [bg, elevado, de, ate].map((f) => compor(t("--glass-bg"), f));
  const fundosTexto: [string, Rgba][] = [
    ["bg", bg], ["bg-elevated", elevado], ["gradiente-de", de], ["gradiente-ate", ate],
    ...vidros.map((v, i): [string, Rgba] => [`vidro#${i}`, v]),
  ];

  it.each(["--text", "--text-muted", "--accent", "--accent-hover", "--danger", "--warning", "--success", "--info"])(
    "%s sobre todos os fundos",
    (nome) => {
      for (const [rotulo, fundo] of fundosTexto) {
        expect(contraste(t(nome), fundo), `${nome} sobre ${rotulo}`).toBeGreaterThanOrEqual(4.5);
      }
    },
  );

  it("texto do botão primário (--primary-on sobre --primary)", () => {
    expect(contraste(t("--primary-on"), t("--primary"))).toBeGreaterThanOrEqual(4.5);
  });

  it("texto do botão de destaque (--accent-on sobre --accent e --accent-hover)", () => {
    expect(contraste(t("--accent-on"), t("--accent"))).toBeGreaterThanOrEqual(4.5);
    expect(contraste(t("--accent-on"), t("--accent-hover"))).toBeGreaterThanOrEqual(4.5);
  });
});

describe("contraste WCAG AA — componentes ≥ 3:1", () => {
  const fundos = ["--bg", "--bg-elevated", "--bg-gradient-from", "--bg-gradient-to"].map((n) => t(n));

  it("anel de foco sobre os fundos", () => {
    for (const f of fundos) expect(contraste(t("--focus-ring"), f)).toBeGreaterThanOrEqual(3);
  });

  it("borda do botão de destaque sobre os fundos", () => {
    for (const f of fundos) expect(contraste(t("--accent"), f)).toBeGreaterThanOrEqual(3);
  });

  it.each(OBRIGATORIOS.filter((n) => n.startsWith("--node-")))("%s sobre os fundos", (nome) => {
    for (const f of fundos) expect(contraste(t(nome), f), nome).toBeGreaterThanOrEqual(3);
  });
});

describe("glassmorphism", () => {
  const glass = ler("glass.css");

  it("vidro é grafite translúcido", () => {
    const [r, g, b, a] = t("--glass-bg");
    expect([r, g, b]).toEqual([36, 39, 43]);
    expect(a).toBeGreaterThan(0.3);
    expect(a).toBeLessThan(1);
  });

  it(".glass usa fundo, desfoque, borda e sombra dos tokens", () => {
    expect(glass).toMatch(/\.glass\s*{[^}]*background:\s*var\(--glass-bg\)/);
    expect(glass).toMatch(/\.glass\s*{[^}]*backdrop-filter:\s*var\(--glass-blur\)/);
    expect(glass).toMatch(/\.glass\s*{[^}]*border:[^;]*var\(--glass-border\)/);
    expect(glass).toMatch(/\.glass\s*{[^}]*box-shadow:\s*var\(--glass-shadow\)/);
  });

  it("prefers-reduced-transparency → painéis sólidos", () => {
    const bloco = /@media\s*\(prefers-reduced-transparency:\s*reduce\)\s*{([\s\S]*?)}\s*}/.exec(glass);
    expect(bloco).not.toBeNull();
    expect(bloco?.[1]).toMatch(/background:\s*var\(--bg-elevated\)/);
    expect(bloco?.[1]).toMatch(/backdrop-filter:\s*none/);
  });

  it("prefers-reduced-motion → sem animação", () => {
    expect(ler("reset.css")).toMatch(/@media\s*\(prefers-reduced-motion:\s*reduce\)/);
  });
});

describe("sem rede em tempo de execução", () => {
  it.each(["tokens.css", "glass.css", "reset.css"])("%s sem url externa nem @import", (arq) => {
    const css = ler(arq);
    expect(css).not.toMatch(/https?:\/\//);
    expect(css).not.toMatch(/@import/);
  });
});
