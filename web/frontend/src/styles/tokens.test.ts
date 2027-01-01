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
  "--bg", "--bg-elevated",
  "--aco-claro", "--aco", "--aco-escuro",
  "--chapa-bg", "--chapa-borda", "--chapa-sombra", "--vidro-fio", "--vidro-brilho",
  "--text", "--text-muted", "--tinta", "--accent", "--accent-hover", "--accent-on",
  "--primary", "--primary-on", "--brasa", "--focus-ring",
  "--danger", "--warning", "--success", "--info",
  "--node-doc", "--node-norma", "--node-secao", "--node-trecho", "--node-julgado",
  "--node-orgao", "--node-obra", "--node-pessoa", "--node-tag", "--node-url",
];

describe("tokens obrigatórios", () => {
  it.each(OBRIGATORIOS)("%s existe", (nome) => {
    expect(tokens.has(nome)).toBe(true);
  });

  it("--chapa-blur existe", () => {
    expect(tokens.get("--chapa-blur")).toMatch(/^blur\(\d+px\) saturate\(\d+%\) brightness\(0?\.\d+\)$/);
  });

  it("usa as cores medidas na arte-mestra (DESIGN_TOKENS.md §1)", () => {
    expect(tokens.get("--bg")?.toLowerCase()).toBe("#000000");
    expect(tokens.get("--primary")?.toLowerCase()).toBe("#ebd5b3");
    expect(tokens.get("--brasa")?.toLowerCase()).toBe("#ec2024");
    expect(tokens.get("--aco")?.toLowerCase()).toBe("#8a837b");
  });
});

describe("contraste WCAG AA — texto ≥ 4,5:1", () => {
  const bg = t("--bg");
  const elevado = t("--bg-elevated");
  // a chapa é translúcida: testa sobre os dois fundos opacos.
  const chapas = [bg, elevado].map((f) => compor(t("--chapa-bg"), f));
  const fundosTexto: [string, Rgba][] = [
    ["bg", bg], ["bg-elevated", elevado],
    ...chapas.map((v, i): [string, Rgba] => [`chapa#${i}`, v]),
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

  it("texto do botão de destaque (--accent-on sobre --accent, --accent-hover e --brasa)", () => {
    expect(contraste(t("--accent-on"), t("--accent"))).toBeGreaterThanOrEqual(4.5);
    expect(contraste(t("--accent-on"), t("--accent-hover"))).toBeGreaterThanOrEqual(4.5);
    expect(contraste(t("--accent-on"), t("--brasa"))).toBeGreaterThanOrEqual(4.5);
  });

  it("tinta sobre o aço, do tom claro ao médio", () => {
    expect(contraste(t("--tinta"), t("--aco-claro"))).toBeGreaterThanOrEqual(4.5);
    expect(contraste(t("--tinta"), t("--aco"))).toBeGreaterThanOrEqual(4.5);
  });
});

describe("contraste WCAG AA — componentes ≥ 3:1", () => {
  const fundos = ["--bg", "--bg-elevated"].map((n) => t(n));

  it("anel de foco sobre os fundos", () => {
    for (const f of fundos) expect(contraste(t("--focus-ring"), f)).toBeGreaterThanOrEqual(3);
  });

  it("brasa (sinal gráfico) sobre os fundos", () => {
    for (const f of fundos) expect(contraste(t("--brasa"), f)).toBeGreaterThanOrEqual(3);
  });

  it.each(OBRIGATORIOS.filter((n) => n.startsWith("--node-")))("%s sobre os fundos", (nome) => {
    for (const f of fundos) expect(contraste(t(nome), f), nome).toBeGreaterThanOrEqual(3);
  });
});

describe("cores do grafo em sincronia com os tokens", () => {
  const ts = ler("../grafo/modelo.ts");
  const pares: [string, string][] = [
    ["documento", "--node-doc"], ["secao", "--node-secao"], ["trecho", "--node-trecho"],
    ["norma", "--node-norma"], ["julgado", "--node-julgado"], ["orgao", "--node-orgao"],
    ["obra", "--node-obra"], ["pessoa", "--node-pessoa"], ["tag", "--node-tag"], ["url", "--node-url"],
  ];
  it.each(pares)("COR_TIPO.%s = %s", (tipo, token) => {
    const m = new RegExp(`\\b${tipo}: "(#[0-9A-Fa-f]{6})"`).exec(ts);
    expect(m?.[1].toLowerCase()).toBe(tokens.get(token)?.toLowerCase());
  });
});

describe("vidro", () => {
  const chapa = ler("chapa.css");

  it("é carvão translúcido", () => {
    const [r, g, b, a] = t("--chapa-bg");
    expect(Math.max(r, g, b)).toBeLessThan(32);
    expect(a).toBeGreaterThan(0.3);
    expect(a).toBeLessThan(0.6);
  });

  it(".chapa usa fundo, desfoque, borda e sombra dos tokens", () => {
    expect(chapa).toMatch(/\.chapa\s*{[^}]*background:[^;]*var\(--chapa-bg\)/);
    expect(chapa).toMatch(/\.chapa\s*{[^}]*backdrop-filter:\s*var\(--chapa-blur\)/);
    expect(chapa).toMatch(/\.chapa\s*{[^}]*border:[^;]*var\(--vidro-fio\)/);
    expect(chapa).toMatch(/\.chapa\s*{[^}]*box-shadow:\s*var\(--chapa-sombra\)/);
  });

  it("o texto continua legível sobre o núcleo aceso, o ponto mais claro atrás do vidro", () => {
    const escurecer = Number(/brightness\(([\d.]+)\)/.exec(tokens.get("--chapa-blur") ?? "")?.[1]);
    const [r, g, b] = t("--ceu-centelha");
    const atras: Rgba = [r * escurecer, g * escurecer, b * escurecer, 1];
    const vidro = compor(t("--chapa-bg"), atras);
    for (const nome of ["--text", "--text-muted"]) {
      expect(contraste(t(nome), vidro), nome).toBeGreaterThanOrEqual(4.5);
    }
  });

  // O minificador junta as duas e fica só com a última: com a -webkit- por último, o Chrome e o
  // WebView2 ficam sem desfoque nenhum.
  it.each(["chapa.css", "navegacao.css", "universo.css"])("%s: backdrop-filter vem depois da versão -webkit-", (arq) => {
    expect(ler(arq)).not.toMatch(/[^-]backdrop-filter:[^;]*;\s*-webkit-backdrop-filter/);
  });

  it("prefers-reduced-transparency → painéis sólidos", () => {
    const bloco = /@media\s*\(prefers-reduced-transparency:\s*reduce\)\s*{([\s\S]*?)}\s*}/.exec(chapa);
    expect(bloco).not.toBeNull();
    expect(bloco?.[1]).toMatch(/background:\s*var\(--bg-elevated\)/);
    expect(bloco?.[1]).toMatch(/backdrop-filter:\s*none/);
  });

  it("prefers-reduced-motion → sem animação", () => {
    expect(ler("reset.css")).toMatch(/@media\s*\(prefers-reduced-motion:\s*reduce\)/);
  });
});

describe("sem rede em tempo de execução", () => {
  it.each(["tokens.css", "chapa.css", "reset.css", "paginas.css", "grafo.css", "universo.css", "navegacao.css", "fontes.css"])("%s sem url externa nem @import", (arq) => {
    const css = ler(arq);
    expect(css).not.toMatch(/https?:\/\//);
    expect(css).not.toMatch(/@import/);
  });
});
