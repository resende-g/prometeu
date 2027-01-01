import { Pagina } from "../components/Pagina";
import { PainelEnvio } from "../components/paineis/PainelEnvio";
import type { FilaEnvio } from "../hooks/useFilaEnvio";
import { ROTAS } from "../rotas";

export function Upload({ fila }: { fila: FilaEnvio }) {
  return (
    <Pagina
      titulo={ROTAS.upload.rotulo}
      apoio="Um ou vários de uma vez. Cada documento vira uma nota na pasta do assunto; o Markdown entra como está, em prometeu/notas."
    >
      <PainelEnvio fila={fila} />
    </Pagina>
  );
}
