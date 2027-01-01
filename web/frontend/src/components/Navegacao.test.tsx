import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import type { ConfigServidor } from "../pages/estado";
import { Navegacao } from "./Navegacao";

afterEach(() => window.history.pushState({}, "", "/"));

const SERVIDOR: ConfigServidor = {
  vault: "C:\\Users\\ana\\Minhas notas",
  versao: "1",
  watch: true,
  limite_upload_bytes: 1024,
};
const nomes = () =>
  within(screen.getByRole("navigation", { name: "Principal" }))
    .getAllByRole("button")
    .map((b) => b.textContent);

describe("Menu lateral", () => {
  it("cada seção tem o nome escrito, e a atual fica marcada", () => {
    render(<Navegacao atual="acetes" servidor={SERVIDOR} />);
    expect(nomes()).toEqual([
      "Universo",
      "Grafo detalhado",
      "Enviar documentos",
      "Acetes",
      "Conectar com IA",
      "Configurações",
    ]);
    expect(screen.getByRole("button", { current: "page" })).toHaveTextContent("Acetes");
  });

  it("no celular ficam só as seções que funcionam no aparelho", () => {
    render(<Navegacao atual="inicio" servidor={{ ...SERVIDOR, movel: true }} />);
    expect(nomes()).toEqual(["Universo", "Grafo detalhado", "Configurações"]);
  });

  it.each([
    ["Grafo detalhado", "/conhecimento"],
    ["Acetes", "/acetes"],
    ["Universo", "/"],
  ])("%s leva a %s sem recarregar", async (nome, caminho) => {
    render(<Navegacao atual="configuracoes" />);
    await userEvent.click(screen.getByRole("button", { name: nome }));
    expect(window.location.pathname).toBe(caminho);
  });

  it("mostra a pasta de notas pelo nome, sem o caminho com o nome da pessoa", () => {
    render(<Navegacao atual="inicio" servidor={SERVIDOR} />);
    expect(screen.getByText("Notas na pasta Minhas notas")).toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain("ana");
  });
});
