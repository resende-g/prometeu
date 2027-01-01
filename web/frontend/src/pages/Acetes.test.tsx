import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useAcetes, type Coleta, type EstadoAcetes } from "../hooks/useAcetes";
import { servidor } from "../test/servidor";
import { EVENTO_ATUALIZAR } from "../universo/estado";
import { Acetes } from "./Acetes";

const LIMITE = 1024;
const DESCONECTADO: EstadoAcetes = {
  conectado: false, problema: null, versao: null, coletas: [], recebendo: null, ultimo: null,
};
const COLETA: Coleta = {
  id: 7, rota: "leis-municipais", fonte: "Câmara", criada_em: "2026-12-01T10:00:00Z",
  registros: 40, por_baixar: 0, coletando: false, recebida: null,
};
const CONECTADO: EstadoAcetes = { ...DESCONECTADO, conectado: true, versao: "0.0.11", coletas: [COLETA] };
const NUMEROS = { lidos: 40, criadas: 38, existentes: 2, completadas: 0, invalidos: 0, falhas: 0 };
const ULTIMO = {
  ...NUMEROS, nome: "leis-municipais", pasta: "prometeu/notas/Acetes",
  problema: null, interrompido: false, ha_mais: false,
};

function Tela() {
  return <Acetes ponte={useAcetes()} limiteBytes={LIMITE} />;
}

/** Servidor de mentira: `GET` devolve o estado atual; cada `POST` é anotado e pode mudá-lo. */
function servir(inicial: EstadoAcetes, aoAgir: (acao: string) => EstadoAcetes | Response) {
  const acoes: string[] = [];
  let estado = inicial;
  servidor.use(
    http.get("*/api/acetes", () => HttpResponse.json(estado)),
    http.post("*/api/acetes/*", ({ request }) => {
      const acao = new URL(request.url).pathname.replace("/api/acetes/", "");
      acoes.push(acao);
      const resposta = aoAgir(acao);
      if (resposta instanceof Response) return resposta;
      estado = resposta;
      return HttpResponse.json(estado);
    }),
  );
  return { acoes, mudar: (novo: EstadoAcetes) => (estado = novo) };
}

afterEach(() => vi.restoreAllMocks());

describe("Acetes", () => {
  it("um botão conecta e a lista de coletas aparece", async () => {
    const usuario = userEvent.setup();
    const { acoes } = servir(DESCONECTADO, () => CONECTADO);
    render(<Tela />);
    await usuario.click(await screen.findByRole("button", { name: "Conectar ao Acetes" }));
    const linha = (await screen.findByRole("heading", { name: "leis-municipais" })).closest("li")!;
    expect(linha).toHaveTextContent(/Câmara, 40 registros, coleta de 01\/12\/2026/);
    expect(acoes).toEqual(["conectar"]);
    expect(screen.queryByRole("button", { name: "Conectar ao Acetes" })).toBeNull();
  });

  it("com o Acetes fechado, diz o que fazer e deixa tentar de novo", async () => {
    const usuario = userEvent.setup();
    servir(DESCONECTADO, () =>
      HttpResponse.json({ codigo: "ACETES_CLOSED", mensagem: "Abra o Acetes e tente de novo." }, { status: 409 }),
    );
    render(<Tela />);
    await usuario.click(await screen.findByRole("button", { name: "Conectar ao Acetes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Abra o Acetes e tente de novo.");
    expect(screen.getByRole("button", { name: "Conectar ao Acetes" })).toBeEnabled();
  });

  it("recebe uma coleta, mostra o andamento e avisa o cosmos só no fim", async () => {
    const usuario = userEvent.setup();
    const avisos = vi.fn();
    window.addEventListener(EVENTO_ATUALIZAR, avisos);
    const recebendo = { ...NUMEROS, lidos: 10, criadas: 9, nome: "leis-municipais", total: 40, vez: 1, vezes: 1 };
    // Durante o recebimento o servidor responde sem a lista.
    const { acoes, mudar } = servir(CONECTADO, () => ({ ...CONECTADO, coletas: [], recebendo }));
    render(<Tela />);
    await usuario.click(await screen.findByRole("button", { name: /^Receber: leis-municipais/ }));
    expect(acoes).toEqual(["receber/7"]);
    const andamento = await screen.findByRole("region", { name: "Recebimento em andamento" });
    expect(andamento).toHaveTextContent("10 de 40 registros lidos, 9 notas criadas");
    expect(within(andamento).getByRole("progressbar")).toHaveAttribute("value", "10");
    expect(screen.getByRole("heading", { name: "leis-municipais" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Receber todas" })).toBeDisabled();
    expect(avisos).not.toHaveBeenCalled();

    const recebida = { em: "2026-12-02T10:00:00Z", registros: 30 };
    mudar({ ...CONECTADO, coletas: [{ ...COLETA, recebida }], ultimo: ULTIMO });
    const fim = await screen.findByRole("region", { name: "Último recebimento" }, { timeout: 3000 });
    expect(fim).toHaveTextContent("Coleta leis-municipais recebida");
    expect(within(fim).getByText("Notas criadas").nextElementSibling).toHaveTextContent("38");
    expect(avisos).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/10 registros novos desde então/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Receber de novo: leis-municipais/ })).toBeEnabled();
    window.removeEventListener(EVENTO_ATUALIZAR, avisos);
  });

  it("Parar e Desconectar chegam ao servidor", async () => {
    const usuario = userEvent.setup();
    const recebendo = { ...NUMEROS, lidos: 0, criadas: 0, nome: "leis-municipais", total: 40, vez: 1, vezes: 2 };
    const { acoes } = servir({ ...CONECTADO, recebendo }, (acao) =>
      acao === "parar" ? { ...CONECTADO, ultimo: { ...ULTIMO, interrompido: true } } : DESCONECTADO,
    );
    render(<Tela />);
    expect(await screen.findByText(/O Acetes está preparando os registros/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /coleta 1 de 2/ })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Parar" }));
    expect(await screen.findByText("Você parou o recebimento")).toBeInTheDocument();
    expect(screen.getByText(/o que já virou nota não se repete/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Desconectar" }));
    expect(await screen.findByRole("button", { name: "Conectar ao Acetes" })).toBeInTheDocument();
    expect(acoes).toEqual(["parar", "desconectar"]);
  });

  it("conectado e com o Acetes fechado, a lista vazia tem explicação", async () => {
    servir({ ...CONECTADO, coletas: [], problema: "Abra o Acetes e tente de novo." }, () => CONECTADO);
    render(<Tela />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Abra o Acetes");
    expect(screen.queryByText(/Nenhuma coleta ainda/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Receber todas" })).toBeNull();
    expect(screen.getByRole("button", { name: "Atualizar a lista" })).toBeEnabled();
  });

  it("recebe um arquivo .jsonl sem conectar e recusa o grande demais aqui mesmo", async () => {
    const usuario = userEvent.setup();
    // O fetch do Node não lê o File do jsdom: aqui ele é trocado por um que só anota o pedido.
    const enviados: { arquivo: unknown; nome: string | undefined }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((_, opcoes) => {
      if (opcoes?.method !== "POST") return Promise.resolve(Response.json(DESCONECTADO));
      enviados.push({ arquivo: opcoes.body, nome: (opcoes.headers as Record<string, string>)["X-Prometeu-Nome"] });
      return Promise.resolve(Response.json({ ...DESCONECTADO, ultimo: { ...ULTIMO, nome: "coleta-7", falhas: 1 } }));
    });
    render(<Tela />);
    const campo = await screen.findByLabelText("Arquivo JSON Lines do Acetes");
    await usuario.upload(campo, new File([new Uint8Array(LIMITE + 1)], "grande.jsonl"));
    expect(screen.getByRole("alert")).toHaveTextContent("grande.jsonl passa de");
    expect(enviados).toEqual([]);
    const arquivo = new File(["{}\n"], "coleta 7.jsonl");
    await usuario.upload(campo, arquivo);
    expect(await screen.findByText("Coleta coleta-7 recebida")).toBeInTheDocument();
    expect(enviados).toEqual([{ arquivo, nome: "coleta%207.jsonl" }]);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Não couberam numa nota")).toBeInTheDocument();
  });
});
