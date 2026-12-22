import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { servidor } from "../test/servidor";
import { LeitorNota, type NotaLida } from "./LeitorNota";

const NOTAS: Record<string, NotaLida> = {
  a: {
    titulo: "Bases legais",
    texto: "# Bases legais\n\n## Início\n\nVeja [[Prazos#Recurso|o recurso]].\n\n## Fim\n\nVolte ao [[#Início]].",
    tipo: "documento",
    caminho: "Estudos/Bases legais.md",
    tags: ["privacidade"],
    propriedades: [{ nome: "Autor", valor: "Autora fictícia" }],
    links: [{ alvo: "Prazos", id: "b", titulo: "Prazos" }],
    cortada: false,
  },
  b: {
    titulo: "Prazos",
    texto: "## Contestação\n\nQuinze dias.\n\n## Recurso\n\nQuinze dias também.",
    tipo: "documento",
    caminho: "Prazos.md",
    tags: [],
    propriedades: [],
    links: [],
    cortada: true,
  },
};
const rolou = vi.fn();

function abrir(id = "a", lerNota = (n: string) => Promise.resolve(NOTAS[n]!)) {
  const aoTrocar = vi.fn();
  const aoFechar = vi.fn();
  render(
    <LeitorNota
      id={id}
      lerNota={lerNota}
      ligacoesDe={(n) => (n === "a" ? [{ id: "b", titulo: "Prazos", tipo: "Documento" }] : [])}
      aoTrocar={aoTrocar}
      aoFechar={aoFechar}
    />,
  );
  return { aoTrocar, aoFechar, usuario: userEvent.setup() };
}

beforeEach(() => {
  rolou.mockClear();
  Element.prototype.scrollIntoView = function (this: Element) {
    rolou(this.id);
  };
});

describe("LeitorNota", () => {
  it("mostra título, caminho, propriedades, tags, texto, sumário e ligações", async () => {
    abrir();
    const leitor = await screen.findByRole("dialog", { name: "Bases legais" });
    expect(within(leitor).getAllByRole("heading", { name: "Bases legais" })).toHaveLength(1);
    expect(within(leitor).getByText("Estudos")).toBeInTheDocument();
    expect(within(leitor).getByText("Autora fictícia")).toBeInTheDocument();
    expect(within(leitor).getByText("privacidade")).toBeInTheDocument();
    const sumario = within(leitor).getByRole("navigation", { name: "Nesta nota" });
    expect(within(sumario).getAllByRole("button").map((b) => b.textContent)).toEqual(["Início", "Fim"]);
    expect(within(leitor).getByText("1 ligação")).toBeInTheDocument();
  });

  it("link abre a outra nota na seção pedida, e dá para voltar e avançar", async () => {
    const { usuario, aoTrocar } = abrir();
    await usuario.click(await screen.findByRole("link", { name: "o recurso" }));
    expect(await screen.findByRole("dialog", { name: "Prazos" })).toBeInTheDocument();
    expect(aoTrocar).toHaveBeenLastCalledWith("b");
    expect(rolou).toHaveBeenLastCalledWith("secao-2");
    expect(screen.getByText(/muito longa/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Nota anterior" }));
    expect(await screen.findByRole("dialog", { name: "Bases legais" })).toBeInTheDocument();
    expect(aoTrocar).toHaveBeenLastCalledWith("a");
    await usuario.keyboard("{Alt>}{ArrowRight}{/Alt}");
    expect(await screen.findByRole("dialog", { name: "Prazos" })).toBeInTheDocument();
  });

  it("sumário e link da própria nota rolam até a seção, sem trocar o endereço", async () => {
    const { usuario } = abrir();
    await usuario.click(await screen.findByRole("button", { name: "Fim" }));
    expect(rolou).toHaveBeenLastCalledWith("secao-2");
    await usuario.click(screen.getByRole("link", { name: "Início" }));
    expect(rolou).toHaveBeenLastCalledWith("secao-1");
    expect(window.location.hash).toBe("");
  });

  it("Esc e o botão fecham; os atalhos de fora ficam parados", async () => {
    const { usuario, aoFechar } = abrir();
    const deFora = vi.fn();
    window.addEventListener("keydown", deFora);
    await screen.findByRole("dialog", { name: "Bases legais" });
    await usuario.keyboard("/{Escape}");
    window.removeEventListener("keydown", deFora);
    expect(aoFechar).toHaveBeenCalledTimes(1);
    expect(deFora).not.toHaveBeenCalled();
    await usuario.click(screen.getByRole("button", { name: "Fechar o leitor" }));
    expect(aoFechar).toHaveBeenCalledTimes(2);
  });

  it("o Tab não sai do leitor", async () => {
    const { usuario } = abrir();
    await screen.findByRole("dialog", { name: "Bases legais" });
    for (let i = 0; i < 20; i++) {
      await usuario.tab();
      expect(screen.getByRole("dialog")).toContainElement(document.activeElement as HTMLElement);
    }
  });

  it("nota sem texto próprio aponta para as ligações; falha diz o que fazer", async () => {
    abrir("a", () => Promise.resolve({ ...NOTAS.a!, texto: "" }));
    expect(await screen.findByText(/não tem texto próprio/)).toBeInTheDocument();
  });

  it("falha ao ler diz o que fazer", async () => {
    abrir("a", () => Promise.reject(new Error("x")));
    expect(await screen.findByRole("alert")).toHaveTextContent("índice está atualizado");
  });

  it("imagem do documento é pedida à API; se faltar, fica o texto dela", async () => {
    servidor.use(http.get("*/api/anexo/doc-1/figura.png", () => new HttpResponse(null, { status: 404 })));
    abrir("a", () => Promise.resolve({ ...NOTAS.a!, texto: "![[prometeu/anexos/doc-1/figura.png|Organograma]]" }));
    expect(await screen.findByText("Imagem não disponível: Organograma")).toBeInTheDocument();
  });
});
