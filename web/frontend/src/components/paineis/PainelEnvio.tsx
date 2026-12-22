import { useRef, useState, type DragEvent } from "react";
import type { FilaEnvio } from "../../hooks/useFilaEnvio";
import { formatarBytes } from "../../pages/estado";
import { Icone } from "../Icone";
import { ListaEnvio } from "../ListaEnvio";

const ACEITOS = ".pdf,.epub,.docx";

/** Painel do botão de envio: soltar os arquivos aqui (ou escolher) e acompanhar cada um. */
export function PainelEnvio({ fila }: { fila: FilaEnvio }) {
  const [sobre, setSobre] = useState(false);
  const campo = useRef<HTMLInputElement>(null);

  const soltar = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setSobre(false);
    fila.adicionar(e.dataTransfer.files);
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
        <p>Solte aqui seus PDF, EPUB ou DOCX</p>
        <button type="button" className="painel__acao" onClick={() => campo.current?.click()}>
          Escolher arquivos
        </button>
        <input
          ref={campo}
          type="file"
          multiple
          accept={ACEITOS}
          className="visually-hidden"
          aria-label="Escolher arquivos para enviar"
          onChange={(e) => {
            fila.adicionar(e.target.files ?? []);
            e.target.value = ""; // escolher o mesmo arquivo de novo volta a disparar
          }}
        />
        <small>
          Até {formatarBytes(fila.limiteBytes)} cada. PDF digitalizado (só imagem) não é lido.
        </small>
      </div>
      <ListaEnvio itens={fila.itens} />
    </div>
  );
}
