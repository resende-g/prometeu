import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PainelConfiguracoes } from "./PainelConfiguracoes";

afterEach(() => vi.unstubAllGlobals());

const painel = (podeTrocarVault: boolean) => (
  <PainelConfiguracoes
    servidor={{ vault: "D:/Notas", versao: "1.2.3", watch: true, limite_upload_bytes: 52428800, pode_trocar_vault: podeTrocarVault }}
    entrada={{ estado: null, erro: null, ligar: vi.fn() } as never}
    reduzirTransparencia={false}
    aoAlternarTransparencia={vi.fn()}
  />
);

describe("Configurações", () => {
  it("o último item leva ao portfólio, fora do app", () => {
    const { container } = render(painel(true));
    const link = screen.getByRole("link", { name: /Portfólio/ });
    expect(link).toHaveAttribute("href", "https://resende-g.github.io/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link.querySelector("[data-marca='resende']")).not.toBeNull();
    const visiveis = [...container.querySelector(".painel")!.children].filter((e) => e.tagName !== "DIALOG");
    expect(visiveis.at(-1)).toBe(link);
  });

  it("muda de vault e conta o que aconteceu", async () => {
    const usuario = userEvent.setup();
    let responder: (r: Response) => void = () => undefined;
    const buscar = vi.fn(() => new Promise<Response>((r) => (responder = r)));
    vi.stubGlobal("fetch", buscar);
    render(painel(true));
    expect(screen.getByText("D:/Notas")).toBeInTheDocument();
    const botao = screen.getByRole("button", { name: "Mudar de vault" });
    await usuario.click(botao);
    expect(buscar).toHaveBeenCalledWith("/api/vault/trocar", expect.objectContaining({ method: "POST" }));
    expect(botao).toBeDisabled();
    expect(screen.getByText(/Escolha a pasta na janela/)).toBeInTheDocument();
    responder(new Response('{"trocou":false}', { status: 200 }));
    expect(await screen.findByText("O vault continua o mesmo.")).toBeInTheDocument();
    await usuario.click(botao);
    responder(new Response('{"codigo":"WEB_BUSY","mensagem":"Há um documento sendo lido."}', { status: 429 }));
    expect(await screen.findByText("Há um documento sendo lido.")).toBeInTheDocument();
  });

  it("no celular mostra só o nome da pasta e esconde atualizações e pasta de entrada", () => {
    render(
      <PainelConfiguracoes
        servidor={{
          vault: "/private/var/mobile/Containers/X/Minhas notas",
          versao: "1",
          watch: true,
          limite_upload_bytes: 52428800,
          pode_trocar_vault: true,
          movel: true,
        }}
        entrada={{ estado: null, erro: null, ligar: vi.fn() } as never}
        reduzirTransparencia={false}
        aoAlternarTransparencia={vi.fn()}
      />,
    );
    expect(screen.getByText("Minhas notas")).toBeInTheDocument();
    expect(screen.queryByText(/Containers/)).toBeNull();
    expect(screen.getByRole("button", { name: "Mudar de vault" })).toBeInTheDocument();
    expect(screen.queryByText("Atualizações")).toBeNull();
    expect(screen.queryByText(/Pasta de entrada/i)).toBeNull();
    expect(screen.getByText(/O aplicativo não usa a internet/)).toBeInTheDocument();
    expect(screen.queryByText(/GitHub/)).toBeNull();
  });

  it("no navegador, explica como abrir outro vault", () => {
    render(painel(false));
    expect(screen.queryByRole("button", { name: "Mudar de vault" })).toBeNull();
    expect(screen.getByText(/graph serve --vault/)).toBeInTheDocument();
  });
});
