// @vitest-environment node
import { describe, expect, it } from "vitest";
import { PE, buscarNaArvore, comCaminho, construirArvore, dentroDe, focoNaArvore, idDoGalho } from "./arvore";
import { aplicarEstadoVisual, buscarNos, nosVisiveis } from "./modelo";
import { FILTROS_VAZIOS, type ArestaGrafo, type NoGrafo, type RespostaGrafo } from "./tipos";

const no = (id: string, pasta: string | null, tipo: NoGrafo["tipo"] = "documento"): NoGrafo =>
  ({ id, tipo, titulo: `Nota ${id}`, distancia: 0, grau: 1, peso: 1, pasta });
const aresta = (origem: string, destino: string, tipo: ArestaGrafo["tipo"] = "linka"): ArestaGrafo =>
  ({ origem, destino, tipo, ocorrencias: 1, intensidade: 0.5 });
const resposta = (nos: NoGrafo[], arestas: ArestaGrafo[] = []): RespostaGrafo => ({
  centro: null, nos, arestas, truncado: false, total_nos: nos.length, total_arestas: arestas.length, geracao: 1, limite_aplicado: 2000,
});

const VAULT = resposta(
  [
    no("solta", ""),
    no("d1", "Direito"),
    no("d2", "Direito/Civil"),
    no("d3", "Direito/Civil"),
    no("r1", "Receitas"),
    no("t1", null, "tag"),
    no("s1", null, "secao"),
    no("x1", null, "trecho"),
  ],
  [aresta("d2", "r1"), aresta("d2", "t1", "marcado_com"), aresta("s1", "x1", "contem"), aresta("d2", "s1", "contem")],
);

/** Sobe da folha ao pé e devolve só as pastas do caminho, sem as emendas da curva. */
const pastasDe = (id: string, pai: ReadonlyMap<string, string>) =>
  [...comCaminho([id], pai)].filter((g) => g.startsWith("galho:"));

describe("árvore do grafo detalhado", () => {
  const arvore = construirArvore(VAULT);

  it("cada nota fica no galho da sua pasta, e o galho, no da pasta de cima", () => {
    expect(arvore.galhos).toBe(3);
    expect(pastasDe("d2", arvore.pai)).toEqual(["galho:Direito/Civil", "galho:Direito", "galho:"]);
    expect(pastasDe("solta", arvore.pai)).toEqual(["galho:"]);
    expect(comCaminho(["d2"], arvore.pai).has(PE)).toBe(true);
  });

  it("seção e trecho ficam na pasta do documento; o que não tem nota fica no chão", () => {
    expect(pastasDe("s1", arvore.pai)[0]).toBe("galho:Direito/Civil");
    expect(pastasDe("x1", arvore.pai)[0]).toBe("galho:Direito/Civil");
    expect(arvore.pai.has("t1")).toBe(false);
    const y = (id: string) => arvore.grafo.getNodeAttribute(id, "y") as number;
    expect(y("t1")).toBeLessThan(y(PE));
    for (const n of ["solta", "d1", "d2", "d3", "r1"]) expect(y(n)).toBeGreaterThan(y(PE));
  });

  it("pasta única dentro de pasta única faz parte do caule", () => {
    const a = construirArvore(resposta([no("a", "Vault/Tudo/Um"), no("b", "Vault/Tudo/Dois")]));
    expect(a.galhos).toBe(2);
    expect(a.grafo.hasNode(idDoGalho("Vault"))).toBe(false);
    expect(a.grafo.getNodeAttribute(idDoGalho("Vault/Tudo"), "label")).toBe("Tudo");
  });

  it("vault sem nenhuma nota ainda monta a árvore", () => {
    const a = construirArvore(resposta([no("t", null, "tag")]));
    expect(a.grafo.hasNode("t")).toBe(true);
    a.grafo.forEachNode((_id, p) => expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true));
  });

  it("não perde nota nem põe uma folha em cima da outra", () => {
    const nos: NoGrafo[] = [];
    for (let i = 0; i < 1500; i++) nos.push(no(`n${i}`, i % 7 === 0 ? "" : `P${i % 40}${i % 3 === 0 ? `/S${i % 5}` : ""}`));
    for (let i = 0; i < 200; i++) nos.push(no(`t${i}`, null, "tag"));
    const a = construirArvore(resposta(nos));
    const folhas = nos.map((n) => a.grafo.getNodeAttributes(n.id) as { x: number; y: number; size: number });
    expect(folhas).toHaveLength(1700);
    let menor = Infinity;
    for (let i = 0; i < folhas.length; i++) {
      for (let j = i + 1; j < folhas.length; j++) {
        const [p, q] = [folhas[i]!, folhas[j]!];
        menor = Math.min(menor, Math.hypot(p.x - q.x, p.y - q.y) - p.size - q.size);
      }
    }
    expect(menor).toBeGreaterThan(0);
  });

  it("é sempre a mesma para o mesmo vault", () => {
    const nos = () => construirArvore(VAULT).grafo.export().nodes;
    expect(nos()).toEqual(nos());
  });
});

describe("foco, filtro e busca na árvore", () => {
  const arvore = construirArvore(VAULT);
  const { grafo, pai } = arvore;
  const nada = new Set<string>();
  const ocultas = (tipo: string) =>
    grafo.filterEdges((_e, a) => a.tipo === tipo && a.hidden === true).length;
  const todos = comCaminho(nosVisiveis(VAULT, FILTROS_VAZIOS), pai);

  it("sem foco só a madeira aparece; na nota em foco, as ligações dela", () => {
    aplicarEstadoVisual(grafo, { grafo, visiveis: todos, hover: null, busca: nada });
    expect(ocultas("galho")).toBe(0);
    expect(ocultas("ligacao")).toBe(4);
    aplicarEstadoVisual(grafo, { grafo, visiveis: todos, hover: "d2", busca: nada, vizinhosHover: focoNaArvore(arvore, "d2") });
    expect(ocultas("galho")).toBe(0);
    expect(ocultas("ligacao")).toBe(1);
  });

  it("a pasta em foco destaca o que há nela e o caminho até o pé", () => {
    const foco = focoNaArvore(arvore, idDoGalho("Direito"));
    for (const id of ["d1", "d2", "d3", "s1", "galho:Direito/Civil", "galho:", PE]) expect(foco.has(id)).toBe(true);
    for (const id of ["r1", "solta", "t1", "galho:Receitas"]) expect(foco.has(id)).toBe(false);
  });

  it("galho sem nenhuma nota visível some", () => {
    const visiveis = comCaminho(["d1"], pai);
    aplicarEstadoVisual(grafo, { grafo, visiveis, hover: null, busca: nada });
    expect(grafo.getNodeAttribute(idDoGalho("Receitas"), "hidden")).toBe(true);
    expect(grafo.getNodeAttribute(idDoGalho("Direito"), "hidden")).toBe(false);
  });

  it("a busca acha notas e pastas, sem ligar para acento", () => {
    const achar = (t: string) => buscarNaArvore(arvore, buscarNos(VAULT, t), t);
    expect(achar("receitás").has("r1")).toBe(true);
    expect(achar("receitas").has("d1")).toBe(false);
    expect(achar("nota d1").has(idDoGalho("Direito"))).toBe(true);
    expect(achar("  ").size).toBe(0);
    expect(achar("nada disso").size).toBe(0);
    expect(dentroDe(new Set(), pai).size).toBe(0);
  });
});
