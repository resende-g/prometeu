import { describe, expect, it } from "vitest";
import { GRAFO_EXEMPLO } from "../grafo/exemplo";
import type { NoGrafo, RespostaGrafo } from "../grafo/tipos";
import {
  MAX_ORBITAS,
  buscarEstrelas,
  estrelaEm,
  gerarNebulosa,
  geometria,
  hash32,
  maisLigadas,
  montarCena,
  projetar,
} from "./cena";

function grafoComPastas(pastas: (string | null)[]): RespostaGrafo {
  const nos: NoGrafo[] = pastas.map((pasta, i) => ({
    id: `n${i}`,
    tipo: "documento",
    titulo: `Nota ${i}`,
    distancia: 0,
    grau: i,
    peso: i,
    pasta,
  }));
  return { ...GRAFO_EXEMPLO, nos, arestas: [], total_nos: nos.length, total_arestas: 0 };
}

describe("cena por tipo", () => {
  const cena = montarCena(GRAFO_EXEMPLO, "tipo");

  it("uma órbita por tipo presente, documentos no centro e raios crescentes", () => {
    expect(cena.orbitas.map((o) => o.nome)).toEqual([
      "Documentos",
      "Seções",
      "Normas",
      "Julgados",
      "Órgãos",
      "Obras",
      "Pessoas",
      "Tags",
      "Links",
    ]);
    const raios = cena.orbitas.map((o) => o.raio);
    expect([...raios].sort((a, b) => a - b)).toEqual(raios);
    expect(cena.orbitas.reduce((s, o) => s + o.estrelas, 0)).toBe(GRAFO_EXEMPLO.nos.length);
  });

  it("a mesma nota fica sempre no mesmo lugar (hash do id, sem aleatório)", () => {
    const outra = montarCena(GRAFO_EXEMPLO, "tipo");
    expect(outra.estrelas).toEqual(cena.estrelas);
    expect(hash32("d1")).toBe(hash32("d1"));
    expect(hash32("d1")).not.toBe(hash32("d2"));
  });

  it("vizinhos nos dois sentidos, sem repetição", () => {
    expect([...(cena.vizinhos.get("n1") ?? [])].sort()).toEqual(["d1", "d2", "s1"]);
    expect(cena.vizinhos.get("d1")).toContain("n1");
  });

  it("brilho proporcional à raiz do grau; a mais ligada brilha 1", () => {
    const [primeira] = maisLigadas(cena, 1);
    expect(primeira?.id).toBe("d1");
    expect(cena.porId.get("d1")?.brilho).toBe(1);
  });
});

describe("cena por pasta", () => {
  it("raiz, entidades sem nota e pastas pelo último nome", () => {
    const cena = montarCena(grafoComPastas(["prometeu/documentos", "", null, "prometeu/documentos"]), "pasta");
    expect(cena.orbitas.map((o) => [o.nome, o.estrelas])).toEqual([
      ["documentos", 2],
      ["Raiz do vault", 1],
      ["Entidades sem nota", 1],
    ]);
  });

  it(`acima de ${MAX_ORBITAS} pastas as menores viram "Outras pastas"`, () => {
    const pastas = Array.from({ length: 14 }, (_, i) => `p${String(i).padStart(2, "0")}`);
    const cena = montarCena(grafoComPastas(pastas), "pasta");
    expect(cena.orbitas).toHaveLength(MAX_ORBITAS);
    expect(cena.orbitas.at(-1)).toMatchObject({ nome: "Outras pastas", estrelas: 6 });
    expect(new Set(cena.estrelas.map((e) => e.orbita)).size).toBe(MAX_ORBITAS);
  });
});

describe("projeção, mouse e busca", () => {
  const cena = montarCena(GRAFO_EXEMPLO, "tipo");
  const g = geometria(1200, 800);

  it("projeção fica dentro do disco inclinado", () => {
    for (const e of cena.estrelas) {
      const p = projetar(e, 37, g);
      expect(Math.abs(p.x - g.cx)).toBeLessThanOrEqual(g.raio * 1.05);
      expect(Math.abs(p.y - g.cy)).toBeLessThanOrEqual(g.raio * g.inclinacao * 1.05);
      expect(p.z).toBeGreaterThanOrEqual(-1);
      expect(p.z).toBeLessThanOrEqual(1);
    }
  });

  it("estrelaEm acha a mais próxima dentro do alcance", () => {
    const pos = new Map([
      ["a", { x: 10, y: 10, z: 0 }],
      ["b", { x: 14, y: 10, z: 0 }],
    ]);
    expect(estrelaEm(pos, 13, 10)).toBe("b");
    expect(estrelaEm(pos, 100, 100)).toBeNull();
  });

  it("busca ignora acento e caixa, prefere o começo do título", () => {
    expect(buscarEstrelas(cena, "CONSTITU").map((e) => e.id)).toEqual(["n1", "t1", "d1"]);
    expect(buscarEstrelas(cena, "orgao")).toEqual([]);
    expect(buscarEstrelas(cena, "supremo").map((e) => e.id)).toEqual(["o1"]);
    expect(buscarEstrelas(cena, "  ")).toEqual([]);
  });

  it("nebulosa determinística", () => {
    expect(gerarNebulosa(7)).toEqual(gerarNebulosa(7));
    expect(gerarNebulosa(7)).not.toEqual(gerarNebulosa(8));
  });
});
