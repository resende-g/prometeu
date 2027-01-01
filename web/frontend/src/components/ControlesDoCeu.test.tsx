import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { obterAjustes, reiniciarAjustes } from "../universo/estado";
import { ControlesDoCeu } from "./ControlesDoCeu";

afterEach(() => {
  window.localStorage.clear();
  reiniciarAjustes();
});

describe("Controles do céu", () => {
  it("troca entre universo, cérebro e árvore, e mostra qual está na tela", async () => {
    const usuario = userEvent.setup();
    render(<ControlesDoCeu />);
    expect(screen.getByRole("button", { pressed: true })).toHaveTextContent("Universo");
    await usuario.click(screen.getByRole("button", { name: "Cérebro" }));
    expect(obterAjustes().vista).toBe("neural");
    await usuario.click(screen.getByRole("button", { name: "Árvore" }));
    expect(obterAjustes().vista).toBe("arvore");
    expect(screen.getByRole("button", { pressed: true })).toHaveTextContent("Árvore");
  });

  it("um painel por vez; clicar fora ou Esc fecha, e o Esc devolve o foco", async () => {
    const usuario = userEvent.setup();
    render(
      <>
        <ControlesDoCeu />
        <p>fora</p>
      </>,
    );
    await usuario.click(screen.getByRole("button", { name: "Filtrar notas" }));
    const ajustes = screen.getByRole("button", { name: "Ajustes do céu" });
    await usuario.click(ajustes);
    expect(ajustes).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(screen.getByRole("dialog", { name: "Ajustes do céu" })).toBeInTheDocument();
    await usuario.click(screen.getByText("fora"));
    expect(screen.queryByRole("dialog")).toBeNull();
    await usuario.click(ajustes);
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(ajustes).toHaveFocus();
  });

  it("Filtrar esconde tipos de nota no cosmos e o botão avisa", async () => {
    const usuario = userEvent.setup();
    render(<ControlesDoCeu />);
    await usuario.click(screen.getByRole("button", { name: "Filtrar notas" }));
    await usuario.click(screen.getByRole("checkbox", { name: "Norma" }));
    expect(obterAjustes().tiposOcultos).toEqual(["norma"]);
    expect(screen.getByRole("button", { name: "Filtrar notas (1 tipo oculto)" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Mostrar todos os tipos" }));
    expect(obterAjustes().tiposOcultos).toEqual([]);
  });
});
