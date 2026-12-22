import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SecaoEntrada } from "../components/paineis/SecaoEntrada";
import { servidor } from "../test/servidor";
import { EVENTO_ATUALIZAR } from "../universo/estado";
import { useEntradaAutomatica, type EstadoEntrada } from "./useEntradaAutomatica";

const ROTA = "/api/entrada-automatica";
const DESLIGADA: EstadoEntrada = {
  ligada: false,
  processando: null,
  convertidas: 0,
  recentes: [],
  falhas: [],
  total_falhas: 0,
};

function Secao() {
  return <SecaoEntrada entrada={useEntradaAutomatica()} />;
}

const caixa = () => screen.getByRole("checkbox", { name: "Ler automaticamente a pasta de entrada" });

afterEach(() => vi.useRealTimers());

describe("Pasta de entrada", () => {
  it("vem desligada, liga no clique e desliga no outro", async () => {
    const acoes: string[] = [];
    servidor.use(
      http.get(ROTA, () => HttpResponse.json(DESLIGADA)),
      http.post(`${ROTA}/:acao`, ({ params }) => {
        acoes.push(String(params.acao));
        return HttpResponse.json({ ...DESLIGADA, ligada: params.acao === "ligar" });
      }),
    );
    const usuario = userEvent.setup();
    render(<Secao />);
    await waitFor(() => expect(caixa()).toBeEnabled());
    expect(caixa()).not.toBeChecked();
    await usuario.click(caixa());
    expect(await screen.findByText("Esperando arquivos novos.")).toBeInTheDocument();
    expect(caixa()).toBeChecked();
    await waitFor(() => expect(caixa()).toBeEnabled());
    await usuario.click(caixa());
    await waitFor(() => expect(caixa()).not.toBeChecked());
    expect(acoes).toEqual(["ligar", "desligar"]);
  });

  it("mostra o que virou nota, o motivo da falha e tenta de novo", async () => {
    const comFalha: EstadoEntrada = {
      ...DESLIGADA,
      ligada: true,
      processando: "c.pdf",
      recentes: [{ nome: "a.pdf", nota: "prometeu/documentos/a.md" }],
      falhas: [{ nome: "b.pdf", codigo: "PDF_ENCRYPTED" }],
      total_falhas: 1,
    };
    servidor.use(
      http.get(ROTA, () => HttpResponse.json(comFalha)),
      http.post(`${ROTA}/tentar`, () => HttpResponse.json({ ...comFalha, falhas: [], total_falhas: 0 })),
    );
    render(<Secao />);
    expect(await screen.findByText("Lendo c.pdf…")).toBeInTheDocument();
    expect(screen.getByText("Virou nota: prometeu/documentos/a.md")).toBeInTheDocument();
    expect(screen.getByText("O PDF está protegido por senha.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Tentar de novo" }));
    await waitFor(() => expect(screen.queryByText("b.pdf")).toBeNull());
    expect(screen.queryByRole("button", { name: "Tentar de novo" })).toBeNull();
  });

  it("falha ao ligar aparece e a opção continua desligada", async () => {
    servidor.use(
      http.get(ROTA, () => HttpResponse.json(DESLIGADA)),
      http.post(`${ROTA}/ligar`, () =>
        HttpResponse.json({ codigo: "FILESYSTEM_ERROR", mensagem: "Não foi possível gravar." }, { status: 503 }),
      ),
    );
    render(<Secao />);
    await waitFor(() => expect(caixa()).toBeEnabled());
    await userEvent.click(caixa());
    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível gravar.");
    expect(caixa()).not.toBeChecked();
  });

  it("nota nova atualiza o cosmos na hora e outra vez depois do índice", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
    let convertidas = 3; // de antes de a página abrir: não conta como nova
    servidor.use(http.get(ROTA, () => HttpResponse.json({ ...DESLIGADA, ligada: true, convertidas })));
    const aviso = vi.fn();
    window.addEventListener(EVENTO_ATUALIZAR, aviso);
    try {
      render(<Secao />);
      await vi.waitFor(() => expect(caixa()).toBeChecked());
      expect(aviso).not.toHaveBeenCalled();
      convertidas = 4;
      await act(() => vi.advanceTimersByTimeAsync(5000));
      await vi.waitFor(() => expect(aviso).toHaveBeenCalledTimes(1));
      await act(() => vi.advanceTimersByTimeAsync(6000));
      expect(aviso).toHaveBeenCalledTimes(2);
    } finally {
      window.removeEventListener(EVENTO_ATUALIZAR, aviso);
    }
  });
});
