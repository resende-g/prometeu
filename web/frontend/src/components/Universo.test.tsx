import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GRAFO_EXEMPLO } from "../grafo/exemplo";
import { mudarAjustes, reiniciarAjustes } from "../universo/estado";
import { Universo } from "./Universo";

afterEach(() => {
  window.localStorage.clear();
  reiniciarAjustes();
});

describe("Universo", () => {
  it("lista as órbitas, o estado do índice e o lema", () => {
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    const orbitas = screen.getByRole("list", { name: "Órbitas" });
    expect(within(orbitas).getByText(/Documentos/)).toBeInTheDocument();
    expect(screen.getByText(/Índice parado/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Prometeu" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /12 estrelas em 9 órbitas/ })).toBeInTheDocument();
  });

  it("ao vivo quando o índice é observado", () => {
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo />);
    expect(screen.getByText(/Ao vivo/)).toBeInTheDocument();
  });

  it("'/' leva à busca; Enter seleciona a primeira nota achada", async () => {
    const usuario = userEvent.setup();
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    await usuario.keyboard("/");
    const busca = screen.getByRole("searchbox", { name: "Buscar notas no céu" });
    expect(busca).toHaveFocus();
    await usuario.type(busca, "processo");
    const achadas = screen.getByRole("list", { name: "Notas encontradas" });
    expect(within(achadas).getAllByRole("button")).toHaveLength(3);
    await usuario.keyboard("{Enter}");
    const painel = screen.getByRole("complementary", { name: "Estrela selecionada" });
    expect(within(painel).getByRole("heading", { name: "Processo Civil" })).toBeInTheDocument();
    expect(within(painel).getByText("4 ligações")).toBeInTheDocument();
  });

  it("busca sem resultado orienta", async () => {
    const usuario = userEvent.setup();
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    await usuario.type(screen.getByRole("searchbox"), "zzz");
    expect(screen.getByText(/Nenhuma nota com esse nome/)).toBeInTheDocument();
  });

  it("navega pelas ligações e lê a nota pelo callback", async () => {
    const usuario = userEvent.setup();
    const lerNota = vi.fn().mockResolvedValue({ titulo: "Processo Civil", texto: "# Título\n\nCorpo da nota." });
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} lerNota={lerNota} />);
    await usuario.type(screen.getByRole("searchbox"), "Processo Civil{Enter}");
    const painel = screen.getByRole("complementary", { name: "Estrela selecionada" });
    await usuario.click(within(painel).getByRole("button", { name: "Código de Processo Civil" }));
    expect(within(painel).getByRole("heading", { level: 2, name: "Código de Processo Civil" })).toBeInTheDocument();
    await usuario.click(within(painel).getByRole("button", { name: "Ler nota" }));
    expect(lerNota).toHaveBeenCalledWith("n2");
    await waitFor(() => expect(screen.getByText("Corpo da nota.")).toBeInTheDocument());
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("complementary", { name: "Estrela selecionada" })).toBeNull();
  });

  it("falha ao ler a nota vira aviso com o que fazer", async () => {
    const usuario = userEvent.setup();
    const lerNota = vi.fn().mockRejectedValue(new Error("x"));
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} lerNota={lerNota} />);
    await usuario.type(screen.getByRole("searchbox"), "Ana{Enter}");
    await usuario.click(screen.getByRole("button", { name: "Ler nota" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("índice está atualizado");
  });

  it("a vista Neural troca o desenho para o cérebro", () => {
    mudarAjustes({ vista: "neural" });
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    expect(screen.getByRole("img", { name: /^Cérebro de conhecimento/ })).toBeInTheDocument();
  });

  it("agrupar por pasta (pelo painel do cabeçalho) muda as órbitas", () => {
    mudarAjustes({ agrupamento: "pasta" });
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    const orbitas = screen.getByRole("list", { name: "Órbitas" });
    expect(within(orbitas).getByText(/Entidades sem nota/)).toBeInTheDocument();
  });

  it("resultado parcial é dito, não escondido", () => {
    render(<Universo dados={{ ...GRAFO_EXEMPLO, truncado: true, total_nos: 5000 }} aoVivo={false} />);
    expect(screen.getByText(/Mostrando as 12 notas mais ligadas de/)).toBeInTheDocument();
  });
});
