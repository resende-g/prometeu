import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { servidor } from "../../test/servidor";
import { SecaoAtualizacoes } from "./SecaoAtualizacoes";
import { SecaoVault } from "./SecaoVault";

const ARQUIVO = "prometeu_0.4.1_amd64.deb";
const NOVA = {
  atual: "0.4.0",
  ultima: "0.4.1",
  ha_nova: true,
  url: "https://github.com/resende-g/prometeu/releases/tag/v0.4.1",
  pode_instalar: false,
  pacote: { arquivo: ARQUIVO, comando: `sudo apt install ./${ARQUIVO}` },
};

describe("Atualizações no pacote do Linux", () => {
  it("mostra a versão, o link da release e o comando, sem Atualizar agora", async () => {
    servidor.use(http.post("*/api/atualizacoes", () => HttpResponse.json(NOVA)));
    render(<SecaoAtualizacoes />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Procurar atualizações" }));
    expect(await screen.findByText(/Há uma versão nova: 0\.4\.1/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Baixar a versão nova" })).toHaveAttribute("href", NOVA.url);
    expect(screen.getByText(ARQUIVO)).toBeInTheDocument();
    expect(screen.getByText(NOVA.pacote.comando)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /atualizar agora/i })).toBeNull();
  });

  it("a dica do vault no navegador não fala só no Windows", () => {
    render(<SecaoVault vault="/notas" podeTrocar={false} />);
    expect(screen.getByText(/o botão de mudar fica aqui/)).not.toHaveTextContent("Windows");
  });
});
