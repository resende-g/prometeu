import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { useFilaEnvio, type Enviar, type ResultadoEnvio } from "../../hooks/useFilaEnvio";
import { PainelEnvio } from "./PainelEnvio";

/** A fila de verdade mora no App; `aberta` faz o papel de sair da página e voltar. */
function Envio({ enviar, aberta = true }: { enviar: Enviar; aberta?: boolean }) {
  const fila = useFilaEnvio(enviar, 1024);
  return aberta ? <PainelEnvio fila={fila} /> : null;
}

describe("Envio de documentos", () => {
  it("envia vários arquivos, um por vez, e uma falha não para a fila", async () => {
    const usuario = userEvent.setup();
    const fins: ((r: ResultadoEnvio) => void)[] = [];
    const enviar = vi.fn<Enviar>(() => new Promise((r) => fins.push(r)));
    const { rerender } = render(<Envio enviar={enviar} />);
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

    // sair da página não perde a fila
    rerender(<Envio enviar={enviar} aberta={false} />);
    await act(async () => fins[1]!({ tipo: "concluida" }));
    await act(async () => fins[2]!({ tipo: "concluida" }));
    rerender(<Envio enviar={enviar} />);
    expect(screen.getByRole("status")).toHaveTextContent("2 de 4 prontos, 2 com erro");
    expect(enviar.mock.calls.map(([f]) => f.name)).toEqual(["lei.pdf", "livro.epub", "parecer.docx"]);
  });

  it("aceita Markdown junto dos outros formatos", async () => {
    const usuario = userEvent.setup(); // respeita o accept do campo, como o seletor do sistema
    const enviar = vi.fn<Enviar>(() => Promise.resolve({ tipo: "concluida" }));
    render(<Envio enviar={enviar} />);
    expect(screen.getByText("Solte aqui seus PDF, EPUB, DOCX ou Markdown")).toBeInTheDocument();
    await usuario.upload(screen.getByLabelText("Escolher arquivos para enviar"), [
      new File(["# Ideia"], "ideia.md"),
      new File(["# Plano"], "plano.markdown"),
      new File(["x"], "foto.png"),
    ]);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("2 de 2 prontos"));
    expect(enviar.mock.calls.map(([f]) => f.name)).toEqual(["ideia.md", "plano.markdown"]);
  });

  it("lote novo substitui o que já terminou; soltar arquivos na área também envia", async () => {
    const usuario = userEvent.setup();
    render(<Envio enviar={() => Promise.resolve({ tipo: "concluida" })} />);
    await usuario.upload(screen.getByLabelText("Escolher arquivos para enviar"), new File(["%PDF"], "um.pdf"));
    expect(await screen.findByText(/virou nota/)).toBeInTheDocument();
    const area = screen.getByText(/Solte aqui/).parentElement!;
    fireEvent.drop(area, { dataTransfer: { files: [new File(["a"], "dois.pdf"), new File(["b"], "tres.pdf")] } });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("2 de 2 prontos"));
    expect(screen.queryByText("um.pdf")).toBeNull();
  });
});
