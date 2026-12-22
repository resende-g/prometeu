import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { requisitar } from "../api/cliente";
import { IndicadorAtividade } from "./IndicadorAtividade";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

function demorada() {
  let responder: (r: Response) => void = () => undefined;
  const buscar = () => new Promise<Response>((r) => (responder = r));
  return { buscar, responder: () => responder(new Response("{}", { status: 200 })) };
}
const passar = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

describe("aviso de carregando", () => {
  it("aparece quando um pedido demora e some quando ele termina", async () => {
    render(<IndicadorAtividade tarefa={null} />);
    const p = demorada();
    act(() => void requisitar("/api/grafo", { buscar: p.buscar }));
    await passar(100);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    await passar(300);
    expect(screen.getByRole("status")).toHaveTextContent("Carregando…");
    expect(screen.getByRole("status").querySelector("[data-icone='carregando']")).toHaveClass("girar");
    p.responder();
    await passar(600);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("consulta de fundo não acende o aviso; pedido que falha também o apaga", async () => {
    render(<IndicadorAtividade tarefa={null} />);
    act(() => void requisitar("/api/x", { buscar: demorada().buscar, silenciosa: true }));
    await passar(1000);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    act(() => void requisitar("/api/y", { buscar: () => Promise.reject(new Error("rede")) }).catch(() => undefined));
    await passar(1500);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("diz qual documento está sendo lido", async () => {
    render(<IndicadorAtividade tarefa="Lendo contrato.pdf…" />);
    await passar(300);
    expect(screen.getByRole("status")).toHaveTextContent("Lendo contrato.pdf…");
  });
});
