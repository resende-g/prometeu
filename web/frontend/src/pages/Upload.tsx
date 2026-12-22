import { ListaEnvio } from "../components/ListaEnvio";
import type { FilaEnvio } from "../hooks/useFilaEnvio";
import { formatarBytes } from "./estado";

export function Upload({ fila }: { fila: FilaEnvio }) {
  return (
    <section className="chapa pagina" aria-labelledby="t-upload">
      <h1 id="t-upload">Enviar documentos</h1>
      <p>
        Aceita PDF, EPUB e DOCX, até {formatarBytes(fila.limiteBytes)} cada. Os arquivos ficam no
        seu computador.
      </p>
      <label>
        Escolher arquivos
        <input
          type="file"
          multiple
          accept=".pdf,.epub,.docx"
          onChange={(e) => {
            fila.adicionar(e.target.files ?? []);
            e.target.value = "";
          }}
        />
      </label>
      <ListaEnvio itens={fila.itens} />
    </section>
  );
}
