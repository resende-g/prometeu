import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { requisitar } from "../api/cliente";
import { servidor } from "./servidor";

function Contador() {
  const [n, setN] = useState(0);
  return (
    <button type="button" onClick={() => setN(n + 1)}>
      cliques: {n}
    </button>
  );
}

describe("infraestrutura de testes (I12)", () => {
  it("Testing Library renderiza em jsdom e jest-dom está ativo", async () => {
    render(<Contador />);
    const botao = screen.getByRole("button");
    expect(botao).toBeInTheDocument();
    await userEvent.click(botao);
    expect(botao).toHaveTextContent("cliques: 1");
  });

  it("MSW responde a API local", async () => {
    servidor.use(
      http.get("http://127.0.0.1/api/config", () => HttpResponse.json({ limite: 5 })),
    );
    const dados = await requisitar("http://127.0.0.1/api/config", { token: "t" });
    expect(dados).toEqual({ limite: 5 });
  });

  it("requisição sem handler (por exemplo externa) é barrada pelo MSW", async () => {
    const erro = await fetch("https://exemplo.invalid/x").catch((e: unknown) => e);
    expect(erro).toBeInstanceOf(TypeError);
    expect(String((erro as Error).cause)).toContain("[MSW]");
    await expect(requisitar("https://exemplo.invalid/x", { token: null })).rejects.toMatchObject({
      codigo: "WEB_UNREACHABLE",
    });
  });
});
