import { describe, expect, it } from "vitest";
import {
  ESTILO_INICIAL,
  acomodar,
  apagar,
  borda,
  cartaoDeNota,
  completarSelecao,
  comPontos,
  criar,
  deslocar,
  duplicar,
  escrever,
  esticar,
  ligacoesDaCena,
  noPonto,
  ordenar,
  type Elemento,
} from "./cena";
import { escreverCanvas, lerCanvas, lerCena } from "./formato";
import { enquadrar, riscosDe } from "./traco";

const E = ESTILO_INICIAL;
const caixa = (x: number, y: number, extra: Partial<Elemento> = {}) =>
  criar("rectangle", x, y, E, { width: 100, height: 60, ...extra });
const ids = (...e: Elemento[]) => new Set(e.map((x) => x.id));

function ligadas() {
  const a = caixa(0, 0);
  const b = caixa(300, 0);
  const seta = comPontos(
    criar("arrow", 0, 0, E, {
      startBinding: { elementId: a.id, focus: 0, gap: 4 },
      endBinding: { elementId: b.id, focus: 0, gap: 4 },
    }),
    [
      { x: 100, y: 30 },
      { x: 300, y: 30 },
    ],
  );
  return { a, b, seta, todos: acomodar([a, b, seta]) };
}

describe("cena do canvas", () => {
  it("a seta acompanha a forma em que está presa e se solta quando ela some", () => {
    const { a, b, seta, todos } = ligadas();
    const movidos = deslocar(todos, ids(b), 0, 300);
    const s = movidos.find((e) => e.id === seta.id)!;
    const fim = { x: s.x + s.points![1]![0], y: s.y + s.points![1]![1] };
    expect(fim.y).toBeGreaterThan(200);
    expect(fim.y).toBeLessThan(300);
    const semB = apagar(movidos, ids(b)).find((e) => e.id === seta.id)!;
    expect(semB.endBinding).toBeNull();
    expect(semB.startBinding?.elementId).toBe(a.id);
  });

  it("o texto fica no meio da forma, quebra na largura dela e some junto", () => {
    const a = caixa(0, 0);
    let es = escrever([a], a, "uma frase bem comprida para caber", E);
    const t = es.find((e) => e.type === "text")!;
    expect(t.containerId).toBe(a.id);
    expect(t.text!.split("\n").length).toBeGreaterThan(1);
    expect(t.originalText).toBe("uma frase bem comprida para caber");
    es = deslocar(es, ids(a), 50, 0);
    const [a2, t2] = [es.find((e) => e.id === a.id)!, es.find((e) => e.id === t.id)!];
    expect(t2.x + t2.width / 2).toBeCloseTo(a2.x + 50, 1);
    expect(completarSelecao(es, [t.id])).toEqual(ids(a));
    expect(apagar(es, ids(a))).toEqual([]);
  });

  it("estica com o lado oposto parado e aumenta a letra do texto solto", () => {
    const a = caixa(10, 10);
    const texto = escrever([], criar("text", 10, 80, E), "oi", E)[0]!;
    const de = { x: 10, y: 10, w: 100, h: 100 };
    const [x, t] = esticar([a, texto], ids(a, texto), de, { x: 10, y: 10, w: 200, h: 200 });
    expect(x).toMatchObject({ x: 10, y: 10, width: 200, height: 120 });
    expect(t!.fontSize).toBe(40);
  });

  it("duplica sem ligar a cópia ao original", () => {
    const { todos } = ligadas();
    const { elementos, novos } = duplicar(todos, todos, 20, 20);
    expect(elementos).toHaveLength(6);
    const seta = elementos.at(-1)!;
    expect(novos.has(seta.startBinding!.elementId)).toBe(true);
    expect(new Set(elementos.map((e) => e.id)).size).toBe(6);
  });

  it("acha o de cima, só na borda quando não tem fundo", () => {
    const a = caixa(0, 0);
    const cheio = caixa(20, 10, { backgroundColor: "#2b2825" });
    expect(noPonto([a], { x: 50, y: 30 }, 5)).toBeNull();
    expect(noPonto([a], { x: 1, y: 30 }, 5)).toBe(a);
    expect(noPonto([a, cheio], { x: 50, y: 30 }, 5)).toBe(cheio);
    expect(noPonto(ordenar([a, cheio], ids(cheio), "tras"), { x: 100, y: 30 }, 5)).toBe(a);
  });

  it("a borda fica do lado de quem aponta", () => {
    for (const tipo of ["rectangle", "ellipse", "diamond"] as const) {
      const p = borda(criar(tipo, 0, 0, E, { width: 100, height: 60 }), { x: 500, y: 30 });
      expect(p.x).toBeCloseTo(106);
      expect(p.y).toBeCloseTo(30);
    }
  });

  it("os riscos são sempre os mesmos para o mesmo elemento e nunca saem do lugar", () => {
    for (const tipo of ["rectangle", "ellipse", "diamond"] as const) {
      const e = criar(tipo, 0, 0, E, { width: 120, height: 80, backgroundColor: "#111111", seed: 7 });
      expect(riscosDe({ ...e })).toEqual(riscosDe(e));
      const { tracos, hachura } = riscosDe(e);
      expect(hachura.length).toBeGreaterThan(0);
      for (const k of [...tracos, ...hachura]) {
        for (const n of k.slice(1) as number[]) expect(Math.abs(n)).toBeLessThan(140);
      }
    }
  });
});

describe("canvas em Markdown", () => {
  const cena = () => {
    const { elementos } = cartaoDeNota([caixa(0, 0)], { x: 300, y: 0 }, "Direito/Contratos", "Contratos", E);
    return escrever(elementos, criar("text", 0, 200, E), "# não é título\n[x] **a** veja [[Outra nota]]\n\n```", E);
  };

  it("ida e volta sem perder elemento, com textos e ligações legíveis", () => {
    const elementos = cena();
    const md = escreverCanvas({ elementos, resto: {}, antes: "", depois: "" });
    expect(md.startsWith("```excalidraw\n{")).toBe(true);
    expect(md).toContain("- [[Direito/Contratos]]");
    expect(md).toContain("- [[Outra nota]]");
    expect(md).toContain("\\# não é título");
    expect(lerCanvas(md)!.elementos).toEqual(JSON.parse(JSON.stringify(elementos)));
    expect(ligacoesDaCena(elementos).map((l) => l.nome)).toEqual(["Contratos", "Outra nota"]);
    // Dentro do bloco não há linha em branco nem linha que o feche antes da hora.
    const bloco = md.slice(0, md.indexOf("\n```\n") + 4).split("\n");
    expect(bloco.filter((l) => l.trim() === "")).toEqual([]);
  });

  it("gravar de novo não repete a parte gerada e guarda o que a pessoa escreveu em volta", () => {
    const md = escreverCanvas({ elementos: cena(), resto: { extra: 1 }, antes: "Introdução.", depois: "## Minhas notas\n\ntexto" });
    const de_novo = escreverCanvas(lerCanvas(md)!);
    expect(de_novo).toBe(md);
    expect(de_novo).toContain("Introdução.");
    expect(de_novo).toContain("## Minhas notas\n\ntexto");
    expect(de_novo).toContain('"extra":1');
  });

  it("nota sem desenho abre vazia e desenho danificado não é aberto", () => {
    expect(lerCanvas("só texto")).toMatchObject({ elementos: [], antes: "só texto" });
    expect(lerCanvas("```excalidraw\n{quebrado\n```")).toBeNull();
    expect(lerCanvas('```excalidraw\n{"elements":[]}')).toBeNull();
  });

  it("aceita cena de fora, descarta lixo e guarda tipo que não conhece", () => {
    const json = JSON.stringify({
      type: "excalidraw",
      elements: [
        { id: "a", type: "image", x: 1, y: 2, width: 30, height: 40, fileId: "f" },
        { id: "b", type: "rectangle", isDeleted: true },
        { id: "c", type: "arrow", points: [] },
        { id: "d", type: "ellipse", strokeColor: "url(javascript:1)", x: "9" },
        null,
        7,
      ],
      files: { f: { dataURL: "x" } },
    });
    const lida = lerCena(json)!;
    expect(lida.elementos.map((e) => e.id)).toEqual(["a", "d"]);
    expect(lida.elementos[0]).toMatchObject({ fileId: "f" });
    expect(lida.elementos[1]).toMatchObject({ strokeColor: "#ebd5b3", x: 0 });
    expect(lida.resto.files).toEqual({ f: { dataURL: "x" } });
  });

  it("enquadra o desenho inteiro sem passar de 100%", () => {
    const j = enquadrar([caixa(0, 0), caixa(1900, 940)], 1000, 600, 0);
    expect(j).toMatchObject({ zoom: 0.5, x: 0 });
    expect(enquadrar([caixa(0, 0)], 1000, 600).zoom).toBe(1);
  });
});
