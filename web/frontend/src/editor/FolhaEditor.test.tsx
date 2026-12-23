import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { normalizarTag, tituloDoTexto } from "./dados";
import FolhaEditor, { type AlvoEditor } from "./FolhaEditor";

const NOTA = {
  caminho: "prometeu/notas/Aula.md",
  versao: "v1",
  titulo: "Aula",
  pasta: "",
  tags: ["prova"],
  propriedades: [{ nome: "autor", valor: "Ana" }],
  mantidas: ["fonte"],
  canvas: false,
  texto: "# Aula\n\nTexto com [[Outra]].\n",
};

type Pedido = Record<string, unknown> & { texto: string };
let pedidos: Pedido[];
let respostas: (() => Response)[];

const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status });

beforeEach(() => {
  // O ProseMirror mede o texto ao rolar até o cursor; o jsdom não mede nada.
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
  Range.prototype.getBoundingClientRect = () => new DOMRect();
  document.elementFromPoint = () => null;
  Element.prototype.setPointerCapture = () => undefined;
  pedidos = [];
  respostas = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((rota: string, init?: RequestInit) => {
      if (rota === "/api/editor/pastas") return Promise.resolve(json({ pastas: ["Ideias"] }));
      if (rota.startsWith("/api/editor/ligar")) {
        return Promise.resolve(json({ notas: [{ alvo: "Direito/Contratos", titulo: "Contratos", pasta: "Direito" }] }));
      }
      if (init?.method !== "POST") return Promise.resolve(json({ ...NOTA, canvas: rota.includes("Mapa") }));
      const p = JSON.parse(init.body as string) as Pedido;
      pedidos.push(p);
      const resposta = respostas.shift();
      if (resposta) return Promise.resolve(resposta());
      return Promise.resolve(
        json({ caminho: `prometeu/notas/${String(p.titulo)}.md`, versao: `v${pedidos.length + 1}`, titulo: p.titulo, pasta: p.pasta, links_atualizados: 0 }),
      );
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

function abrir(alvo: AlvoEditor) {
  const aoFechar = vi.fn();
  const aoSalvar = vi.fn();
  render(<FolhaEditor alvo={alvo} aoFechar={aoFechar} aoSalvar={aoSalvar} />);
  return { aoFechar, aoSalvar, usuario: userEvent.setup() };
}
const existente: AlvoEditor = { tipo: "existente", caminho: NOTA.caminho };
const salvar = () => screen.getByRole("button", { name: "Salvar" });
/** Abre os detalhes, que em tela estreita começam fechados. */
async function detalhes(usuario: ReturnType<typeof userEvent.setup>) {
  if (screen.queryByRole("complementary") === null) await usuario.click(screen.getByRole("button", { name: "Detalhes da nota" }));
  return within(screen.getByRole("complementary", { name: "Detalhes da nota" }));
}

describe("editor de notas", () => {
  it("abre a nota formatada, mostra os metadados e salva o Markdown com a versão aberta", async () => {
    const { usuario, aoSalvar } = abrir(existente);
    const texto = await screen.findByRole("textbox", { name: "Texto da nota" });
    expect(within(texto).getByRole("heading", { name: "Aula" })).toBeInTheDocument();
    const d = await detalhes(usuario);
    expect(d.getByText("Outra")).toBeInTheDocument();
    expect(d.getByText(/fonte/)).toBeInTheDocument();
    await usuario.type(d.getByLabelText("Tags"), "#direito civil{Enter}");
    await usuario.click(d.getByRole("button", { name: "Tirar a tag prova" }));
    await usuario.clear(d.getByLabelText("Valor de autor"));
    await usuario.type(d.getByLabelText("Valor de autor"), "Bia");
    await usuario.type(d.getByLabelText("Pasta"), " Ideias / Novas {Enter}");
    await usuario.click(salvar());
    await waitFor(() => expect(aoSalvar).toHaveBeenCalled());
    expect(pedidos.at(-1)).toMatchObject({
      caminho: NOTA.caminho,
      versao: "v1",
      tags: ["direito-civil"],
      propriedades: [{ nome: "autor", valor: "Bia" }],
      pasta: "Ideias/Novas",
      texto: NOTA.texto,
      canvas: false,
      forcar: false,
    });
    expect(screen.getByText("Salvo em Markdown")).toBeInTheDocument();
  });

  it("liga a outra nota pela busca", async () => {
    const { usuario } = abrir({ tipo: "nova", formato: "texto" });
    await usuario.type(screen.getByRole("textbox", { name: "Título da nota" }), "Nova");
    await screen.findByRole("textbox", { name: "Texto da nota" });
    await usuario.click(await screen.findByRole("button", { name: "Ligar nota" }));
    const janela = within(screen.getByRole("dialog", { name: "Ligar a uma nota" }));
    await janela.findByRole("option", { name: /Contratos/ });
    await usuario.keyboard("{Enter}");
    await usuario.click(salvar());
    // Sair do título já cria o arquivo; o texto vai para esse mesmo arquivo.
    await waitFor(() => expect(pedidos).toHaveLength(2));
    expect(pedidos[0]).toMatchObject({ caminho: null, titulo: "Nova" });
    expect(pedidos[1]).toMatchObject({ caminho: "prometeu/notas/Nova.md", versao: "v2", texto: "[[Direito/Contratos]]\n" });
  });

  it("arquivo mudado fora: nada é sobrescrito sem a pessoa mandar", async () => {
    respostas = [() => json({ codigo: "NOTE_CHANGED", mensagem: "mudou" }, 409)];
    const { usuario } = abrir(existente);
    await screen.findByRole("textbox", { name: "Texto da nota" });
    await usuario.click(salvar());
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent("mudou em outro programa");
    await usuario.click(within(aviso).getByRole("button", { name: "Salvar a minha versão" }));
    await waitFor(() => expect(pedidos).toHaveLength(2));
    expect(pedidos[1]).toMatchObject({ forcar: true, versao: "v1" });
  });

  it("arquivo apagado vira nota nova, em vez de perder o texto", async () => {
    respostas = [() => json({ codigo: "NOTE_UNAVAILABLE", mensagem: "sumiu" }, 404)];
    const { usuario } = abrir(existente);
    await screen.findByRole("textbox", { name: "Texto da nota" });
    await usuario.click(salvar());
    await usuario.click(await screen.findByRole("button", { name: "Salvar como nota nova" }));
    await waitFor(() => expect(pedidos).toHaveLength(2));
    expect(pedidos[1]).toMatchObject({ caminho: null, texto: NOTA.texto });
  });

  it("fechar salva o que falta; se não der, a folha continua aberta", async () => {
    respostas = [() => json({ codigo: "X", mensagem: "Disco cheio." }, 500)];
    const { usuario, aoFechar } = abrir(existente);
    await screen.findByRole("textbox", { name: "Texto da nota" });
    const d = await detalhes(usuario);
    await usuario.click(d.getByRole("button", { name: "Tirar a tag prova" }));
    await usuario.click(screen.getByRole("button", { name: "Fechar o editor" }));
    expect(await screen.findByText("Disco cheio.")).toBeInTheDocument();
    expect(aoFechar).not.toHaveBeenCalled();
    await usuario.click(screen.getByRole("button", { name: "Fechar o editor" }));
    await waitFor(() => expect(aoFechar).toHaveBeenCalled());
    expect(pedidos).toHaveLength(2);
  });

  it("folha em branco fecha sem criar arquivo", async () => {
    const { usuario, aoFechar } = abrir({ tipo: "nova", formato: "texto" });
    await screen.findByRole("textbox", { name: "Texto da nota" });
    await usuario.click(screen.getByRole("button", { name: "Fechar o editor" }));
    expect(aoFechar).toHaveBeenCalled();
    expect(pedidos).toEqual([]);
  });

  it("grava sozinho depois da última mudança, e a folha não some sem salvar", async () => {
    const { usuario } = abrir(existente);
    await screen.findByRole("textbox", { name: "Texto da nota" });
    const d = await detalhes(usuario);
    await usuario.click(d.getByRole("button", { name: "Tirar a tag prova" }));
    const sair = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(sair);
    expect(sair.defaultPrevented).toBe(true);
    await waitFor(() => expect(pedidos).toHaveLength(1), { timeout: 3000 });
  });
});

describe("canvas", () => {
  it("desenha, escreve dentro da forma, desfaz e salva como canvas", async () => {
    const { usuario } = abrir({ tipo: "nova", formato: "canvas" });
    const area = await screen.findByRole("application");
    await usuario.type(screen.getByRole("textbox", { name: "Título da nota" }), "Mapa");
    act(() => area.focus());
    await usuario.keyboard("r{Enter}"); // retângulo no meio, já escolhido
    expect(area).toHaveAccessibleName(/1 elemento\./);
    await usuario.keyboard("{Enter}");
    await usuario.type(await screen.findByRole("textbox", { name: "Texto da forma" }), "Tese{Escape}");
    fireEvent.pointerDown(area, { button: 0, clientX: 500, clientY: 500 });
    fireEvent.pointerUp(area, { button: 0, clientX: 500, clientY: 500 });
    await usuario.click(screen.getByRole("button", { name: "Elipse" }));
    act(() => area.focus());
    await usuario.keyboard("{Enter}");
    expect(area).toHaveAccessibleName(/3 elementos/);
    await usuario.keyboard("{Control>}z{/Control}");
    expect(area).toHaveAccessibleName(/2 elementos/);
    await usuario.click(salvar());
    await waitFor(() => expect(pedidos.length).toBeGreaterThan(0));
    const p = pedidos.at(-1)!;
    expect(p).toMatchObject({ canvas: true, titulo: "Mapa" });
    expect(p.texto).toContain("```excalidraw");
    expect(p.texto).toContain("## Textos do canvas\n\nTese");
    expect(p.texto).not.toContain('"ellipse"');
  });

  it("o cartão de uma nota vira ligação", async () => {
    const { usuario } = abrir({ tipo: "nova", formato: "canvas" });
    await screen.findByRole("application");
    await usuario.click(screen.getByRole("button", { name: "Ligar nota" }));
    await screen.findByRole("option", { name: /Contratos/ });
    await usuario.keyboard("{Enter}");
    await usuario.click(screen.getByRole("button", { name: "Fechar o editor" }));
    await waitFor(() => expect(pedidos).toHaveLength(1));
    expect(pedidos[0]!.titulo).toBe("Contratos");
    expect(pedidos[0]!.texto).toContain("- [[Direito/Contratos]]");
  });
});

describe("nomes", () => {
  it("tags e títulos aceitos pelo servidor", () => {
    expect(normalizarTag(" #direito civil ")).toBe("direito-civil");
    expect(normalizarTag("a/b_c-1")).toBe("a/b_c-1");
    expect(normalizarTag("2024")).toBeNull();
    expect(normalizarTag("a,b!")).toBeNull();
    expect(tituloDoTexto("Prazo: 15 dias? [[x]]")).toBe("Prazo 15 dias x");
    expect(tituloDoTexto("palavra ".repeat(20)).length).toBeLessThanOrEqual(60);
  });
});
