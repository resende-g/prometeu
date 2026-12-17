import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { Grafo } from "./Grafo";
import { GRAFO_EXEMPLO } from "../grafo/exemplo";
import { calcularLayout } from "../grafo/layout";
import {
  buscarNos,
  construirGrafo,
  estadoVisual,
  nosVisiveis,
  tagsDisponiveis,
  vizinhosDe,
} from "../grafo/modelo";
import { FILTROS_VAZIOS, type Filtros } from "../grafo/tipos";
import { iniciarLayout, type TrabalhadorLayout } from "../hooks/useGrafo";

const fonte = (caminho: string): string =>
  readFileSync(new URL(caminho, import.meta.url), "utf-8");

describe("ForceAtlas2 em worker", () => {
  it("o layout move os nós e devolve uma posição finita por nó", () => {
    const grafo = construirGrafo(GRAFO_EXEMPLO);
    const entrada = {
      nos: grafo.mapNodes((id, a) => ({ id, x: a.x as number, y: a.y as number })),
      arestas: grafo.mapEdges((_e, _a, o, d) => [o, d] as [string, string]),
    };
    const saida = calcularLayout(entrada, 50);
    expect(Object.keys(saida).sort()).toEqual(entrada.nos.map((n) => n.id).sort());
    const mudou = entrada.nos.some((n) => saida[n.id]!.x !== n.x || saida[n.id]!.y !== n.y);
    expect(mudou).toBe(true);
    for (const p of Object.values(saida)) {
      expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true);
    }
  });

  it("iniciarLayout manda o grafo ao worker e aplica as posições recebidas", () => {
    const grafo = construirGrafo(GRAFO_EXEMPLO);
    let aoReceber: (e: { data: unknown }) => void = () => undefined;
    const enviadas: unknown[] = [];
    const worker: TrabalhadorLayout = {
      postMessage: (m) => enviadas.push(m),
      terminate: vi.fn(),
      set onmessage(f: (e: { data: unknown }) => void) {
        aoReceber = f;
      },
    };
    const aplicado = vi.fn();
    const parar = iniciarLayout(grafo, () => worker, aplicado);
    expect(enviadas).toHaveLength(1);
    aoReceber({ data: { posicoes: { d1: { x: 42, y: -7 } } } });
    expect(grafo.getNodeAttribute("d1", "x")).toBe(42);
    expect(grafo.getNodeAttribute("d1", "y")).toBe(-7);
    expect(aplicado).toHaveBeenCalledTimes(1);
    parar();
    expect(worker.terminate).toHaveBeenCalled();
  });

  it("a main thread não importa ForceAtlas2 e o worker não toca a rede", () => {
    for (const f of ["./Grafo.tsx", "../hooks/useGrafo.ts"]) {
      expect(fonte(f)).not.toMatch(/from\s+["'][^"']*(forceatlas2|grafo\/layout)/i);
    }
    const worker = fonte("../workers/forceatlas2.worker.ts");
    expect(worker).toMatch(/calcularLayout/);
    expect(worker).not.toMatch(/fetch\(|XMLHttpRequest|WebSocket|EventSource|importScripts|https?:\/\//);
  });
});

describe("hover destaca vizinhos", () => {
  const grafo = construirGrafo(GRAFO_EXEMPLO);
  const visiveis = nosVisiveis(GRAFO_EXEMPLO, FILTROS_VAZIOS);

  it("vizinhos de d1 incluem os ligados nos dois sentidos", () => {
    const v = vizinhosDe(grafo, "d1");
    expect(v.has("n1")).toBe(true);
    expect(v.has("p1")).toBe(true);
    expect(v.has("n2")).toBe(false);
  });

  it("com hover: o nó e os vizinhos destacam, os demais esmaecem", () => {
    const ctx = { grafo, visiveis, hover: "d1", busca: new Set<string>() };
    expect(estadoVisual("d1", ctx)).toMatchObject({ hidden: false, destaque: true, esmaecido: false });
    expect(estadoVisual("n1", ctx)).toMatchObject({ destaque: true, esmaecido: false });
    expect(estadoVisual("n2", ctx)).toMatchObject({ destaque: false, esmaecido: true });
  });

  it("sem hover nada esmaece", () => {
    const ctx = { grafo, visiveis, hover: null, busca: new Set<string>() };
    expect(estadoVisual("n2", ctx)).toMatchObject({ destaque: false, esmaecido: false });
  });
});

describe("filtros por tipo e tag", () => {
  it("ocultar um tipo tira esses nós", () => {
    const f: Filtros = { ...FILTROS_VAZIOS, tiposOcultos: new Set(["norma"]) };
    const v = nosVisiveis(GRAFO_EXEMPLO, f);
    expect(v.has("n1")).toBe(false);
    expect(v.has("d1")).toBe(true);
  });

  it("filtrar por tag mantém os nós com a tag e o nó da própria tag", () => {
    const v = nosVisiveis(GRAFO_EXEMPLO, { ...FILTROS_VAZIOS, tag: "processo" });
    expect([...v].sort()).toEqual(["d2", "t2"]);
  });

  it("tag e tipo combinam", () => {
    const v = nosVisiveis(GRAFO_EXEMPLO, {
      ...FILTROS_VAZIOS,
      tag: "constitucional",
      tiposOcultos: new Set(["tag"]),
    });
    expect([...v].sort()).toEqual(["d1", "s1"]);
  });

  it("tagsDisponiveis lista as tags únicas em ordem", () => {
    expect(tagsDisponiveis(GRAFO_EXEMPLO)).toEqual(["constitucional", "processo"]);
  });

  it("nó oculto fica hidden no estado visual", () => {
    const grafo = construirGrafo(GRAFO_EXEMPLO);
    const visiveis = nosVisiveis(GRAFO_EXEMPLO, { ...FILTROS_VAZIOS, tiposOcultos: new Set(["url"]) });
    const ctx = { grafo, visiveis, hover: null, busca: new Set<string>() };
    expect(estadoVisual("u1", ctx).hidden).toBe(true);
  });
});

describe("busca integrada", () => {
  it("ignora caixa e acentos", () => {
    expect([...buscarNos(GRAFO_EXEMPLO, "constituicao")]).toEqual(["n1"]);
    expect([...buscarNos(GRAFO_EXEMPLO, "SUPREMO")]).toEqual(["o1"]);
  });

  it("texto vazio não encontra nada", () => {
    expect(buscarNos(GRAFO_EXEMPLO, "  ").size).toBe(0);
  });

  it("com busca ativa só os achados destacam e os demais esmaecem", () => {
    const grafo = construirGrafo(GRAFO_EXEMPLO);
    const visiveis = nosVisiveis(GRAFO_EXEMPLO, FILTROS_VAZIOS);
    const ctx = { grafo, visiveis, hover: null, busca: buscarNos(GRAFO_EXEMPLO, "processo") };
    expect(estadoVisual("d2", ctx).destaque).toBe(true);
    expect(estadoVisual("n1", ctx).esmaecido).toBe(true);
  });
});

describe("componente", () => {
  it("renderiza busca, filtros por tipo, tag e o contêiner do grafo", () => {
    const html = renderToStaticMarkup(<Grafo dados={GRAFO_EXEMPLO} />);
    expect(html).toContain('role="search"');
    expect(html).toContain('type="search"');
    expect(html).toContain('data-testid="grafo-canvas"');
    expect(html).toContain("constitucional");
    expect(html).toContain("Norma");
    expect(html).not.toMatch(/(href|src)="https?:/);
  });

  it("sem nós mostra estado vazio", () => {
    const html = renderToStaticMarkup(
      <Grafo dados={{ ...GRAFO_EXEMPLO, nos: [], arestas: [], total_nos: 0, total_arestas: 0 }} />,
    );
    expect(html).toContain("Nenhum nó");
  });

  it("avisa quando a resposta foi truncada", () => {
    const html = renderToStaticMarkup(<Grafo dados={{ ...GRAFO_EXEMPLO, truncado: true }} />);
    expect(html).toContain("parcial");
  });
});
