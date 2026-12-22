import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { servidor } from "../test/servidor";
import { obterAjustes, reiniciarAjustes } from "../universo/estado";
import { useFilaEnvio, type Enviar, type ResultadoEnvio } from "../hooks/useFilaEnvio";
import { DESCRICAO_ENVIO, Navegacao as Cabecalho } from "./Navegacao";

afterEach(() => {
  window.localStorage.clear();
  reiniciarAjustes();
});

type PropsCabecalho = Omit<Parameters<typeof Cabecalho>[0], "fila"> & { enviar?: Enviar; limiteBytes?: number };

/** O cabeçalho com a fila de verdade, como no App. */
function Navegacao({ enviar = () => Promise.resolve({ tipo: "concluida" }), limiteBytes = 1024, ...resto }: PropsCabecalho) {
  return <Cabecalho {...resto} fila={useFilaEnvio(enviar, limiteBytes)} />;
}

const CLIENTES = {
  clientes: [
    { id: "claude-code", nome: "Claude Code", encontrado: true, conectado: false, pode_conectar: true, detalhe: "claude CLI" },
    { id: "claude-desktop", nome: "Claude Desktop", encontrado: false, conectado: false, pode_conectar: false, detalhe: "" },
    { id: "codex", nome: "Codex", encontrado: false, conectado: false, pode_conectar: false, detalhe: "" },
    { id: "hermes", nome: "Hermes Agent", encontrado: true, conectado: true, pode_conectar: true, detalhe: "" },
  ],
  skills: { disponiveis: ["prometeu"], agentes: [{ id: "claude-code", nome: "Claude Code" }] },
};

describe("Cabeçalho com painéis", () => {
  it("botões no lugar de links; envio é só um ícone com a descrição na dica", () => {
    render(<Navegacao atual="inicio" />);
    expect(screen.getByRole("button", { name: /Universo/ })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: /Grafo/ })).toBeInTheDocument();
    const envio = screen.getByRole("button", { name: "Enviar documentos" });
    expect(envio).toHaveTextContent("");
    expect(envio).toHaveAccessibleDescription(DESCRICAO_ENVIO);
    expect(screen.getByRole("tooltip")).toHaveTextContent("PDF, EPUB ou DOCX");
    expect(screen.queryByRole("link", { name: /Termos|Conectar/ })).toBeNull();
  });

  it("Universo abre um painel por cima e troca a vista para Neural; Esc fecha", async () => {
    const usuario = userEvent.setup();
    render(<Navegacao atual="inicio" />);
    const botao = screen.getByRole("button", { name: /Universo/ });
    await usuario.click(botao);
    expect(botao).toHaveAttribute("aria-expanded", "true");
    const painel = screen.getByRole("dialog", { name: "Universo" });
    await usuario.click(within(painel).getByRole("radio", { name: /Neural/ }));
    expect(obterAjustes().vista).toBe("neural");
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("um painel por vez; clicar fora fecha", async () => {
    const usuario = userEvent.setup();
    render(
      <>
        <Navegacao atual="inicio" />
        <p>fora</p>
      </>,
    );
    await usuario.click(screen.getByRole("button", { name: /Grafo/ }));
    await usuario.click(screen.getByRole("button", { name: /Universo/ }));
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(screen.getByRole("dialog", { name: "Universo" })).toBeInTheDocument();
    await usuario.click(screen.getByText("fora"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Grafo esconde tipos de nota no cosmos", async () => {
    const usuario = userEvent.setup();
    render(<Navegacao atual="inicio" />);
    await usuario.click(screen.getByRole("button", { name: /Grafo/ }));
    await usuario.click(screen.getByRole("checkbox", { name: "Norma" }));
    expect(obterAjustes().tiposOcultos).toEqual(["norma"]);
    await usuario.click(screen.getByRole("button", { name: "Mostrar todos os tipos" }));
    expect(obterAjustes().tiposOcultos).toEqual([]);
  });

  it("envia vários arquivos, um por vez, e uma falha não para a fila", async () => {
    const usuario = userEvent.setup();
    const fins: ((r: ResultadoEnvio) => void)[] = [];
    const enviar = vi.fn<Enviar>(() => new Promise((r) => fins.push(r)));
    render(<Navegacao atual="inicio" enviar={enviar} limiteBytes={1024} />);
    await usuario.click(screen.getByRole("button", { name: "Enviar documentos" }));
    await usuario.upload(screen.getByLabelText("Escolher arquivos para enviar"), [
      new File(["%PDF"], "lei.pdf"),
      new File([new Uint8Array(2048)], "grande.pdf"),
      new File(["PK"], "livro.epub"),
      new File(["PK"], "parecer.docx"),
    ]);
    const linha = (nome: string) => screen.getByText(nome).closest("li")!;
    expect(linha("grande.pdf")).toHaveTextContent("passa de");
    expect(linha("lei.pdf")).toHaveTextContent("Enviando");
    expect(linha("livro.epub")).toHaveTextContent("Na fila");
    expect(enviar).toHaveBeenCalledTimes(1);

    await act(async () => fins[0]!({ tipo: "erro", mensagem: "Não foi possível ler (PDF_ENCRYPTED)." }));
    expect(linha("lei.pdf")).toHaveTextContent("PDF_ENCRYPTED");
    expect(linha("livro.epub")).toHaveTextContent("Enviando");
    expect(enviar).toHaveBeenCalledTimes(2);

    // fechar o painel não perde a fila
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await act(async () => fins[1]!({ tipo: "concluida" }));
    await act(async () => fins[2]!({ tipo: "concluida" }));
    await usuario.click(screen.getByRole("button", { name: "Enviar documentos" }));
    expect(screen.getByRole("status")).toHaveTextContent("2 de 4 prontos, 2 com erro");
    expect(enviar.mock.calls.map(([f]) => f.name)).toEqual(["lei.pdf", "livro.epub", "parecer.docx"]);
  });

  it("lote novo substitui o que já terminou; soltar arquivos no painel também envia", async () => {
    const usuario = userEvent.setup();
    render(<Navegacao atual="inicio" />);
    await usuario.click(screen.getByRole("button", { name: "Enviar documentos" }));
    await usuario.upload(screen.getByLabelText("Escolher arquivos para enviar"), new File(["%PDF"], "um.pdf"));
    expect(await screen.findByText(/virou nota/)).toBeInTheDocument();
    const area = screen.getByText(/Solte aqui/).parentElement!;
    fireEvent.drop(area, { dataTransfer: { files: [new File(["a"], "dois.pdf"), new File(["b"], "tres.pdf")] } });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("2 de 2 prontos"));
    expect(screen.queryByText("um.pdf")).toBeNull();
  });

  it("Configurações: conectar IA com um clique, termos e procurar atualizações", async () => {
    const usuario = userEvent.setup();
    const conectadas: string[] = [];
    servidor.use(
      http.get("*/api/integracoes", () => HttpResponse.json(CLIENTES)),
      http.post("*/api/integracoes/:id", ({ params }) => {
        conectadas.push(String(params.id));
        return HttpResponse.json({ cliente: { ...CLIENTES.clientes[0], conectado: true } });
      }),
      http.post("*/api/atualizacoes", () =>
        HttpResponse.json({ atual: "0.3.1", ultima: "0.4.0", ha_nova: true, url: "https://github.com/resende-g/prometeu/releases/tag/v0.4.0" }),
      ),
    );
    render(<Navegacao atual="inicio" servidor={{ vault: "C:\\brain", versao: "0.3.1" }} />);
    await usuario.click(screen.getByRole("button", { name: /Configurações/ }));
    const painel = screen.getByRole("dialog", { name: "Configurações" });

    const linha = (await within(painel).findByText("Claude Code")).closest("li")!;
    await usuario.click(within(linha).getByRole("button", { name: /Conectar/ }));
    expect(conectadas).toEqual(["claude-code"]);
    expect(await within(linha).findByText(/conectado\. Reabra/)).toBeInTheDocument();
    expect(within(painel).getByText("Codex").closest("li")!.querySelector("button")).toBeNull();

    expect(within(painel).getByText(/nenhum dado seu é enviado/)).toBeInTheDocument();
    await usuario.click(within(painel).getByRole("button", { name: "Procurar atualizações" }));
    expect(await within(painel).findByText(/versão nova: 0\.4\.0/)).toBeInTheDocument();
    expect(within(painel).getByRole("link", { name: "Baixar a versão nova" })).toHaveAttribute("rel", "noopener noreferrer");

    expect(within(painel).getByRole("button", { name: /Termos e privacidade/ })).toBeInTheDocument();
    expect(within(painel).getByText("C:\\brain")).toBeInTheDocument();
  });

  it("falha ao conectar mostra a mensagem do servidor", async () => {
    const usuario = userEvent.setup();
    servidor.use(
      http.get("*/api/integracoes", () => HttpResponse.json(CLIENTES)),
      http.post("*/api/integracoes/:id", () =>
        HttpResponse.json({ codigo: "AI_CONNECT_REFUSED", mensagem: "Hermes não aceitou." }, { status: 409 }),
      ),
    );
    render(<Navegacao atual="inicio" />);
    await usuario.click(screen.getByRole("button", { name: /Configurações/ }));
    const linha = (await screen.findByText("Hermes Agent")).closest("li")!;
    await usuario.click(within(linha).getByRole("button", { name: /Reconectar/ }));
    await waitFor(() => expect(within(linha).getByRole("alert")).toHaveTextContent("Hermes não aceitou."));
  });
});
