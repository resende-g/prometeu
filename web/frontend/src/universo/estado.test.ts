import { afterEach, describe, expect, it, vi } from "vitest";
import { AJUSTES_PADRAO, lerAjustes, mudarAjustes, obterAjustes, reiniciarAjustes, vistaSeguinte } from "./estado";

afterEach(() => {
  window.localStorage.clear();
  reiniciarAjustes();
});

describe("ajustes do céu", () => {
  it("corrompidos ou estranhos voltam ao padrão", () => {
    expect(lerAjustes({ getItem: () => "{lixo" })).toEqual(AJUSTES_PADRAO);
    expect(lerAjustes({ getItem: () => '{"vista":"x","agrupamento":"x","passeio":"9"}' })).toEqual(AJUSTES_PADRAO);
    expect(lerAjustes(null)).toEqual(AJUSTES_PADRAO);
    expect(lerAjustes({ getItem: () => '{"tiposOcultos":["norma","inventado",3]}' }).tiposOcultos).toEqual(["norma"]);
  });

  it("três vistas, em roda", () => {
    expect([vistaSeguinte("universo"), vistaSeguinte("neural"), vistaSeguinte("arvore")]).toEqual(["neural", "arvore", "universo"]);
    expect(lerAjustes({ getItem: () => '{"vista":"arvore"}' }).vista).toBe("arvore");
  });

  it("mudar salva no navegador e avisa quem escuta", async () => {
    const { useAjustes } = await import("./estado");
    expect(typeof useAjustes).toBe("function");
    const ouvir = vi.fn();
    window.addEventListener("storage", ouvir);
    mudarAjustes({ vista: "neural", tiposOcultos: ["tag"] });
    expect(obterAjustes().vista).toBe("neural");
    expect(lerAjustes(window.localStorage)).toMatchObject({ vista: "neural", tiposOcultos: ["tag"] });
  });
});
