import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { BotaoCriar } from "./BotaoCriar";

describe("Criar nota", () => {
  it("escolhe entre nota de texto e canvas, também pelo teclado", async () => {
    const usuario = userEvent.setup();
    const criar = vi.fn();
    render(<BotaoCriar aoCriar={criar} />);
    const botao = screen.getByRole("button", { name: "Criar nota" });
    await usuario.click(botao);
    await usuario.click(screen.getByRole("menuitem", { name: /Nota de texto/ }));
    expect(criar).toHaveBeenLastCalledWith("texto");
    expect(screen.queryByRole("menu")).toBeNull();
    await usuario.click(botao);
    await usuario.keyboard("{ArrowDown}{Enter}");
    expect(criar).toHaveBeenLastCalledWith("canvas");
    await usuario.click(botao);
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
    expect(botao).toHaveFocus();
    await usuario.click(botao);
    await usuario.click(document.body);
    expect(screen.queryByRole("menu")).toBeNull();
  });
});
