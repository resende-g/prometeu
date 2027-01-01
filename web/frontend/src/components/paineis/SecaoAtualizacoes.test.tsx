import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { servidor } from "../../test/servidor";
import { SecaoAtualizacoes } from "./SecaoAtualizacoes";

const NOVA = {
  atual: "0.3.3",
  ultima: "0.4.0",
  ha_nova: true,
  url: "https://github.com/resende-g/prometeu/releases/tag/v0.4.0",
  pode_instalar: true,
};
const procurar = async (resposta: object) => {
  const usuario = userEvent.setup();
  servidor.use(http.post("*/api/atualizacoes", () => HttpResponse.json(resposta)));
  render(<SecaoAtualizacoes />);
  await usuario.click(screen.getByRole("button", { name: "Procurar atualizações" }));
  return usuario;
};

describe("Atualizações", () => {
  it("fora do aplicativo do Windows, só o link para baixar", async () => {
    await procurar({ ...NOVA, pode_instalar: false });
    const link = await screen.findByRole("link", { name: "Baixar a versão nova" });
    expect(link).toHaveAttribute("href", NOVA.url);
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText(/nenhum dado seu é enviado/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Atualizar agora" })).toBeNull();
  });

  it("nada é baixado sem o clique em Atualizar agora; depois mostra o andamento até fechar", async () => {
    let pedidos = 0;
    const estados = [
      { estado: "baixando", baixado: 21 * 1024 * 1024, total: 42 * 1024 * 1024 },
      { estado: "instalando", versao: "0.4.0" },
    ];
    servidor.use(
      http.post("*/api/atualizacoes/instalar", () => {
        pedidos += 1;
        return HttpResponse.json({ estado: "baixando", baixado: 0, total: null });
      }),
      http.get("*/api/atualizacoes/instalar", () => {
        const proximo = estados.shift();
        return proximo ? HttpResponse.json(proximo) : HttpResponse.error(); // o Prometeu fechou
      }),
    );
    const usuario = await procurar(NOVA);
    const botao = await screen.findByRole("button", { name: "Atualizar agora" });
    expect(pedidos).toBe(0);
    await usuario.click(botao);
    expect(await screen.findByText("Baixando: 21 de 42 MB", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("max", String(42 * 1024 * 1024));
    expect(await screen.findByText(/vai fechar e abrir de novo/, {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Atualizar agora" })).toBeNull();
    expect(pedidos).toBe(1);
  });

  it("falha mostra o motivo, deixa tentar de novo e oferece o download à mão", async () => {
    servidor.use(
      http.post("*/api/atualizacoes/instalar", () =>
        HttpResponse.json({ estado: "falhou", mensagem: "O arquivo baixado não confere." }),
      ),
    );
    const usuario = await procurar(NOVA);
    await usuario.click(await screen.findByRole("button", { name: "Atualizar agora" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("O arquivo baixado não confere.");
    expect(screen.getByRole("button", { name: "Tentar atualizar de novo" })).toBeEnabled();
    expect(screen.getByRole("link", { name: "Baixar a versão nova" })).toBeInTheDocument();
  });
});
