import { useRef, useState, type DragEvent } from "react";
import { formatarBytes } from "../../pages/estado";
import type { EstadoUpload } from "../../pages/Upload";
import { Icone } from "../Icone";

export type Enviar = (arquivo: File) => Promise<EstadoUpload>;

const ACEITOS = ".pdf,.epub,.docx";

/** Painel do botão de envio: soltar o arquivo aqui (ou escolher) e acompanhar a ingestão. */
export function PainelEnvio({ enviar, limiteBytes }: { enviar?: Enviar; limiteBytes: number }) {
  const [estado, setEstado] = useState<EstadoUpload>({ tipo: "ocioso" });
  const [sobre, setSobre] = useState(false);
  const campo = useRef<HTMLInputElement>(null);

  const mandar = (arquivo: File | undefined) => {
    if (arquivo === undefined || enviar === undefined) return;
    if (arquivo.size > limiteBytes) {
      setEstado({ tipo: "erro", mensagem: `O arquivo passa de ${formatarBytes(limiteBytes)}.` });
      return;
    }
    setEstado({ tipo: "enviando" });
    void enviar(arquivo).then(setEstado);
  };

  const soltar = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setSobre(false);
    mandar(e.dataTransfer.files[0]);
  };

  return (
    <div className="painel">
      <div
        className={`painel__soltar${sobre ? " painel__soltar--sobre" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setSobre(true);
        }}
        onDragLeave={() => setSobre(false)}
        onDrop={soltar}
      >
        <Icone nome="upload" size={32} />
        <p>Solte aqui um PDF, EPUB ou DOCX</p>
        <button type="button" className="painel__acao" onClick={() => campo.current?.click()}>
          Escolher arquivo
        </button>
        <input
          ref={campo}
          type="file"
          accept={ACEITOS}
          className="visually-hidden"
          aria-label="Escolher arquivo para enviar"
          onChange={(e) => mandar(e.target.files?.[0])}
        />
        <small>Até {formatarBytes(limiteBytes)}. PDF digitalizado (só imagem) não é lido.</small>
      </div>
      {estado.tipo === "enviando" && (
        <p role="status" className="painel__estado">
          <Icone nome="carregando" size={18} className="girar" /> Enviando e lendo o documento…
        </p>
      )}
      {estado.tipo === "concluida" && (
        <p role="status" className="painel__estado">
          <Icone nome="confirmar" size={18} /> Pronto: o documento virou nota e já está no cosmos.
        </p>
      )}
      {estado.tipo === "erro" && (
        <p role="alert" className="painel__estado aviso-erro">
          <Icone nome="erro" size={18} /> {estado.mensagem}
        </p>
      )}
    </div>
  );
}
