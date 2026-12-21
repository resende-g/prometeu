import { Erro } from "../components/Aviso";
import { formatarBytes } from "./estado";

export type EstadoUpload =
  | { tipo: "ocioso" }
  | { tipo: "enviando" }
  | { tipo: "concluida" }
  | { tipo: "erro"; mensagem: string };

interface Props {
  limiteBytes: number;
  estado: EstadoUpload;
  aoEscolher: (arquivo: File) => void;
}

export function Upload({ limiteBytes, estado, aoEscolher }: Props) {
  return (
    <section className="chapa pagina" aria-labelledby="t-upload">
      <h1 id="t-upload">Enviar documento</h1>
      <p>
        Aceita PDF, EPUB e DOCX, até {formatarBytes(limiteBytes)}. O arquivo fica no seu
        computador.
      </p>
      <label>
        Escolher arquivo
        <input
          type="file"
          accept=".pdf,.epub,.docx"
          disabled={estado.tipo === "enviando"}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) aoEscolher(f);
          }}
        />
      </label>
      {estado.tipo === "enviando" && <p role="status">Enviando e processando…</p>}
      {estado.tipo === "concluida" && <p role="status">Ingestão concluída.</p>}
      {estado.tipo === "erro" && <Erro mensagem={estado.mensagem} />}
    </section>
  );
}
