import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { servidor } from "../../test/servidor";
import { PainelIA } from "./PainelIA";

const CLIENTES = {
  clientes: [
    { id: "claude-code", nome: "Claude Code", encontrado: true, conectado: false, pode_conectar: true, detalhe: "claude CLI" },
    { id: "codex", nome: "Codex", encontrado: false, conectado: false, pode_conectar: false, detalhe: "" },
    { id: "hermes", nome: "Hermes Agent", encontrado: true, conectado: true, pode_conectar: true, detalhe: "" },
  ],
  skills: { disponiveis: ["prometeu"], agentes: [{ id: "claude-code", nome: "Claude Code" }] },
};

describe("Conectar com IA", () => {
  it("conecta com um clique; a IA ausente não tem botão", async () => {
    const usuario = userEvent.setup();
    const conectadas: string[] = [];
    servidor.use(
      http.get("*/api/integracoes", () => HttpResponse.json(CLIENTES)),
      http.post("*/api/integracoes/:id", ({ params }) => {
        conectadas.push(String(params.id));
        return HttpResponse.json({ cliente: { ...CLIENTES.clientes[0], conectado: true } });
      }),
    );
    render(<PainelIA />);
    const linha = (await screen.findByText("Claude Code")).closest("li")!;
    await usuario.click(within(linha).getByRole("button", { name: /Conectar/ }));
    expect(conectadas).toEqual(["claude-code"]);
    expect(await within(linha).findByText(/conectado\. Reabra/)).toBeInTheDocument();
    expect(screen.getByText("Codex").closest("li")!.querySelector("button")).toBeNull();
  });

  it("falha ao conectar mostra a mensagem do servidor", async () => {
    const usuario = userEvent.setup();
    servidor.use(
      http.get("*/api/integracoes", () => HttpResponse.json(CLIENTES)),
      http.post("*/api/integracoes/:id", () =>
        HttpResponse.json({ codigo: "AI_CONNECT_REFUSED", mensagem: "Hermes não aceitou." }, { status: 409 }),
      ),
    );
    render(<PainelIA />);
    const linha = (await screen.findByText("Hermes Agent")).closest("li")!;
    await usuario.click(within(linha).getByRole("button", { name: /Reconectar/ }));
    await waitFor(() => expect(within(linha).getByRole("alert")).toHaveTextContent("Hermes não aceitou."));
  });
});
