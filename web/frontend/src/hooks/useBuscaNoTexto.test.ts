import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type AchadaNoTexto, buscarNoTexto, juntarPorNota, useBuscaNoTexto } from "./useBuscaNoTexto";

describe("juntarPorNota", () => {
  it("fica o primeiro trecho de cada nota, com o nome do arquivo", () => {
    expect(
      juntarPorNota([
        { id: "doc-1#p-0002", nota: "Direito/Locação.md", trecho: "melhor" },
        { id: "doc-1#p-0009", nota: "Direito/Locação.md", trecho: "pior" },
        { id: "nota-2#b-0001", nota: "Solta.md", trecho: "outra" },
        { id: "tag:x", nota: null, trecho: "" },
      ]),
    ).toEqual([
      { id: "doc-1", titulo: "Locação", trecho: "melhor" },
      { id: "nota-2", titulo: "Solta", trecho: "outra" },
    ]);
  });
});

it("pede só trechos, com o último termo como prefixo", async () => {
  const buscar = vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json({ itens: [] }));
  await buscarNoTexto("vício & prazo");
  expect(buscar.mock.calls[0]![0]).toBe("/api/buscar?q=v%C3%ADcio+%26+prazo&tipos=trecho&limite=50&prefixo=1");
  buscar.mockRestore();
});

describe("useBuscaNoTexto", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("uma letra não busca", async () => {
    const buscar = vi.fn();
    const { result } = renderHook(() => useBuscaNoTexto(" a ", buscar));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(buscar).not.toHaveBeenCalled();
    expect(result.current.tipo).toBe("parada");
  });

  it("resposta atrasada de um texto antigo não aparece", async () => {
    const saidas = new Map<string, (a: AchadaNoTexto[]) => void>();
    const buscar = vi.fn((t: string) => new Promise<AchadaNoTexto[]>((r) => saidas.set(t, r)));
    const { result, rerender } = renderHook(({ t }) => useBuscaNoTexto(t, buscar), { initialProps: { t: "velha" } });
    await act(() => vi.advanceTimersByTimeAsync(300));
    rerender({ t: "nova" });
    await act(() => vi.advanceTimersByTimeAsync(300));
    await act(async () => saidas.get("velha")!([{ id: "v", titulo: "v", trecho: "v" }]));
    expect(result.current.tipo).toBe("buscando");
    await act(async () => saidas.get("nova")!([]));
    expect(result.current).toEqual({ tipo: "pronta", achadas: [] });
  });
});
