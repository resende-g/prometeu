import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErroApi } from "../api/cliente";
import { GRAFO_EXEMPLO } from "../grafo/exemplo";
import { mudarAjustes, reiniciarAjustes } from "../universo/estado";
import type { NotaLida } from "./LeitorNota";
import { Universo } from "./Universo";

const nota = (titulo: string, texto: string, mais: Partial<NotaLida> = {}): NotaLida => ({
  titulo, texto, tipo: "documento", caminho: `Pasta/${titulo}.md`, tags: [], propriedades: [], links: [], cortada: false, ...mais,
});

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

  it("a lista do que a busca achou sai quando a nota é escolhida e volta ao buscar de novo", async () => {
    const usuario = userEvent.setup();
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    const busca = screen.getByRole("searchbox");
    await usuario.type(busca, "processo");
    const achadas = screen.getByRole("list", { name: "Notas encontradas" });
    await usuario.click(within(achadas).getAllByRole("button")[1]!);
    expect(screen.queryByRole("list", { name: "Notas encontradas" })).toBeNull();
    expect(screen.getByRole("complementary", { name: "Estrela selecionada" })).toBeInTheDocument();
    await usuario.type(busca, " c");
    expect(screen.getByRole("list", { name: "Notas encontradas" })).toBeInTheDocument();
  });

  it("Esc fecha o painel de ajustes sem limpar a busca nem a nota escolhida", async () => {
    const usuario = userEvent.setup();
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    await usuario.type(screen.getByRole("searchbox"), "processo{Enter}");
    await usuario.click(screen.getByRole("button", { name: "Ajustes do céu" }));
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("searchbox")).toHaveValue("processo");
    expect(screen.getByRole("complementary", { name: "Estrela selecionada" })).toBeInTheDocument();
  });

  it("dois dedos aproximam o cosmos, e soltar um deles não vale como toque", () => {
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    const ceu = screen.getByRole("img", { name: /12 estrelas/ });
    ceu.setPointerCapture = vi.fn(); // o jsdom só conhece o ponteiro do mouse
    const dedo = (pointerId: number, clientX: number) => ({ pointerId, clientX, clientY: 0, button: 0 });
    fireEvent.pointerDown(ceu, dedo(1, 100));
    fireEvent.pointerDown(ceu, dedo(2, 200));
    fireEvent.pointerMove(ceu, dedo(2, 300));
    expect(screen.getByRole("group", { name: /zoom/i })).toHaveTextContent("200%");
    fireEvent.pointerUp(ceu, dedo(2, 300));
    fireEvent.pointerUp(ceu, dedo(1, 100));
    expect(screen.queryByRole("complementary", { name: "Estrela selecionada" })).toBeNull();
  });

  it("busca sem resultado orienta", async () => {
    const usuario = userEvent.setup();
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    await usuario.type(screen.getByRole("searchbox"), "zzz");
    expect(screen.getByText(/Nenhuma nota com esse nome/)).toBeInTheDocument();
  });

  it("acha pelo texto: mostra a nota com o trecho, sem repetir a achada pelo título", async () => {
    const usuario = userEvent.setup();
    const peloTitulo = GRAFO_EXEMPLO.nos.find((n) => n.titulo === "Processo Civil")!;
    const buscarNoTexto = vi.fn().mockResolvedValue([
      { id: peloTitulo.id, titulo: "arquivo", trecho: "processo" },
      { id: "n2", titulo: "arquivo", trecho: "…o Procésso e o processamento de dados" },
    ]);
    const dados = { ...GRAFO_EXEMPLO, nos: GRAFO_EXEMPLO.nos.map((n) => (n.id === "n2" ? { ...n, titulo: "Código" } : n)) };
    render(<Universo dados={dados} aoVivo={false} buscarNoTexto={buscarNoTexto} />);
    await usuario.type(screen.getByRole("searchbox"), "processo");
    const lista = await screen.findByRole("list", { name: "No texto das notas" });
    expect(buscarNoTexto).toHaveBeenCalledExactlyOnceWith("processo"); // uma ida só, ao parar de digitar
    const botoes = within(lista).getAllByRole("button");
    expect(botoes).toHaveLength(1);
    expect(botoes[0]).toHaveTextContent("Código…o Procésso e o processamento de dados");
    expect([...lista.querySelectorAll("mark")].map((m) => m.textContent)).toEqual(["Procésso"]);
    await usuario.click(botoes[0]!);
    const painel = screen.getByRole("complementary", { name: "Estrela selecionada" });
    expect(within(painel).getByRole("heading", { level: 2, name: "Código" })).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "No texto das notas" })).toBeNull();
  });

  it("nota achada no texto que não está no céu abre no leitor, também com Enter", async () => {
    const usuario = userEvent.setup();
    const lerNota = vi.fn().mockResolvedValue(nota("Distante", "corpo"));
    const buscarNoTexto = vi.fn().mockResolvedValue([{ id: "doc-longe", titulo: "Distante", trecho: "zzz" }]);
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} lerNota={lerNota} buscarNoTexto={buscarNoTexto} />);
    await usuario.type(screen.getByRole("searchbox"), "zzz");
    await screen.findByRole("list", { name: "No texto das notas" });
    await usuario.keyboard("{Enter}");
    expect(await screen.findByRole("dialog", { name: "Distante" })).toBeInTheDocument();
    expect(lerNota).toHaveBeenCalledWith("doc-longe");
  });

  it("nada no título nem no texto, e falha da busca no texto, são ditos", async () => {
    const usuario = userEvent.setup();
    const buscarNoTexto = vi.fn().mockResolvedValueOnce([]).mockRejectedValueOnce(new ErroApi(400, "X", "Texto longo."));
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} buscarNoTexto={buscarNoTexto} />);
    await usuario.type(screen.getByRole("searchbox"), "zzz");
    expect(screen.getByText("Procurando no texto das notas…")).toBeInTheDocument();
    expect(await screen.findByText(/Nada no título nem no texto/)).toBeInTheDocument();
    await usuario.type(screen.getByRole("searchbox"), "z");
    expect(await screen.findByText("A busca no texto falhou. Texto longo.")).toBeInTheDocument();
  });

  it("Ler nota abre o leitor em tela cheia; Esc volta ao painel lateral", async () => {
    const usuario = userEvent.setup();
    const lerNota = vi.fn().mockResolvedValue(nota("Código", "# Código\n\nCorpo da nota."));
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} lerNota={lerNota} />);
    await usuario.type(screen.getByRole("searchbox"), "Processo Civil{Enter}");
    const painel = screen.getByRole("complementary", { name: "Estrela selecionada" });
    await usuario.click(within(painel).getByRole("button", { name: "Código de Processo Civil" }));
    expect(within(painel).getByRole("heading", { level: 2, name: "Código de Processo Civil" })).toBeInTheDocument();
    await usuario.click(within(painel).getByRole("button", { name: "Ler nota" }));
    expect(lerNota).toHaveBeenCalledWith("n2");
    const leitor = await screen.findByRole("dialog", { name: "Código" });
    expect(within(leitor).getByText("Corpo da nota.")).toBeInTheDocument();
    expect(within(painel).queryByText("Corpo da nota.")).toBeNull();
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("complementary", { name: "Estrela selecionada" })).toBeInTheDocument();
    expect(within(painel).getByRole("button", { name: "Ler nota" })).toHaveFocus();
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("complementary", { name: "Estrela selecionada" })).toBeNull();
  });

  it("abrir uma ligação dentro do leitor leva junto a estrela selecionada", async () => {
    const usuario = userEvent.setup();
    const lerNota = vi.fn((id: string) => Promise.resolve(nota(id, "corpo")));
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} lerNota={lerNota} />);
    await usuario.type(screen.getByRole("searchbox"), "Processo Civil{Enter}");
    await usuario.click(screen.getByRole("button", { name: "Ler nota" }));
    const ligacoes = await screen.findByRole("region", { name: "Ligações" });
    await usuario.click(within(ligacoes).getByRole("button", { name: /^Código de Processo Civil/ }));
    expect(await screen.findByRole("dialog", { name: "n2" })).toBeInTheDocument();
    const painel = screen.getByRole("complementary", { name: "Estrela selecionada" });
    expect(within(painel).getByRole("heading", { level: 2 })).toHaveTextContent("Código de Processo Civil");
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

  it("agrupar por pasta (pelo painel de ajustes) muda as órbitas", () => {
    mudarAjustes({ agrupamento: "pasta" });
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    const orbitas = screen.getByRole("list", { name: "Órbitas" });
    expect(within(orbitas).getByText(/Entidades sem nota/)).toBeInTheDocument();
  });

  it("resultado parcial é dito, não escondido", () => {
    render(<Universo dados={{ ...GRAFO_EXEMPLO, truncado: true, total_nos: 5000 }} aoVivo={false} />);
    expect(screen.getByText(/Mostrando as 12 notas mais ligadas de/)).toBeInTheDocument();
  });

  it("+ e − dão zoom nas três vistas, o número volta ao começo e trocar de vista também", async () => {
    const usuario = userEvent.setup();
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    const zoom = screen.getByRole("group", { name: "Zoom" });
    const valor = () => within(zoom).getByText(/%$/).textContent;
    await usuario.click(within(zoom).getByRole("button", { name: "Aproximar" }));
    expect(valor()).toBe("135%");
    await usuario.click(within(zoom).getByRole("button", { name: /Voltar ao tamanho inicial/ }));
    expect(valor()).toBe("100%");
    await usuario.click(within(zoom).getByRole("button", { name: "Afastar" }));
    expect(valor()).toBe("74%");
    act(() => mudarAjustes({ vista: "neural" }));
    expect(valor()).toBe("100%");
    await usuario.keyboard("++");
    expect(valor()).toBe("182%");
    await usuario.keyboard("0");
    expect(valor()).toBe("100%");
    for (let i = 0; i < 12; i++) await usuario.keyboard("-");
    expect(valor()).toBe("50%");
    expect(within(zoom).getByRole("button", { name: "Afastar" })).toBeDisabled();
    // Na busca, os sinais são texto.
    await usuario.type(screen.getByRole("searchbox"), "+");
    expect(valor()).toBe("50%");
  });

  it("na árvore, pastas são galhos e notas são folhas", () => {
    mudarAjustes({ vista: "arvore" });
    render(<Universo dados={GRAFO_EXEMPLO} aoVivo={false} />);
    expect(screen.getByRole("img", { name: /^Árvore de conhecimento: 12 folhas em \d+ galhos?/ })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Galhos" })).toBeInTheDocument();
    expect(screen.getByText("Cada pasta, um galho. Cada nota, uma folha.")).toBeInTheDocument();
  });

  it("Criar nota abre o editor pedido; Editar só aparece em nota escrita no Prometeu", async () => {
    const usuario = userEvent.setup();
    const aoCriar = vi.fn();
    const aoEditar = vi.fn();
    const [primeiro, ...resto] = GRAFO_EXEMPLO.nos;
    const dados = {
      ...GRAFO_EXEMPLO,
      nos: [{ ...primeiro!, tipo: "documento" as const, titulo: "Minha nota", pasta: "prometeu/notas/Ideias" }, ...resto],
    };
    render(<Universo dados={dados} aoVivo={false} aoCriar={aoCriar} aoEditar={aoEditar} />);
    await usuario.click(screen.getByRole("button", { name: "Criar nota" }));
    await usuario.click(screen.getByRole("menuitem", { name: /Canvas/ }));
    expect(aoCriar).toHaveBeenCalledWith("canvas");
    await usuario.type(screen.getByRole("searchbox"), "Minha nota{Enter}");
    await usuario.click(screen.getByRole("button", { name: "Editar" }));
    expect(aoEditar).toHaveBeenCalledWith("prometeu/notas/Ideias/Minha nota.md");
    await usuario.clear(screen.getByRole("searchbox"));
    await usuario.type(screen.getByRole("searchbox"), "Código de Processo Civil{Enter}");
    expect(screen.queryByRole("button", { name: "Editar" })).toBeNull();
  });
});
