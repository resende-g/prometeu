import { describe, expect, it, vi } from "vitest";
import { ROTAS, navegar, resolverRota } from "./rotas";

describe("rotas", () => {
  it("resolve cada caminho conhecido", () => {
    expect(resolverRota("/")).toBe("inicio");
    expect(resolverRota("/conhecimento")).toBe("conhecimento");
    expect(resolverRota("/upload")).toBe("upload");
    expect(resolverRota("/acetes")).toBe("acetes");
    expect(resolverRota("/conectar-ia")).toBe("conectar-ia");
    expect(resolverRota("/configuracoes")).toBe("configuracoes");
    expect(resolverRota("/termos")).toBe("termos");
    expect(resolverRota("/erro-auth")).toBe("erro-auth");
  });

  it("caminho desconhecido cai no início, sem quebrar", () => {
    expect(resolverRota("/qualquer/coisa")).toBe("inicio");
    expect(resolverRota("")).toBe("inicio");
  });

  it("toda rota tem caminho e rótulo", () => {
    for (const r of Object.values(ROTAS)) {
      expect(r.caminho.startsWith("/")).toBe(true);
      expect(r.rotulo.length).toBeGreaterThan(0);
    }
  });

  it("navegar usa history.pushState e avisa o roteador, sem recarregar", () => {
    const pushState = vi.fn();
    const dispatchEvent = vi.fn();
    const alvo = { history: { pushState }, dispatchEvent } as unknown as Window;
    navegar("upload", alvo);
    expect(pushState).toHaveBeenCalledWith({}, "", "/upload");
    expect(dispatchEvent).toHaveBeenCalledTimes(1);
  });
});
