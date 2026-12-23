import { Carregando, Erro } from "../components/Aviso";
import { LinkSpa } from "../components/Navegacao";
import type { TipoNovo } from "../components/BotaoCriar";
import type { NotaLida } from "../components/LeitorNota";
import { Universo } from "../components/Universo";
import type { MapaVault, RespostaGrafo } from "../grafo/tipos";
import type { Estado } from "./estado";

interface Props {
  estado: Estado<RespostaGrafo>;
  mapa?: MapaVault | null;
  aoVivo?: boolean;
  lerNota?: (id: string) => Promise<NotaLida>;
  aoCriar?: (tipo: TipoNovo) => void;
  aoEditar?: (caminho: string) => void;
  coberto?: boolean;
}

/** Tela inicial: o universo do conhecimento já adquirido, uma estrela por nota. */
export function Inicio({ estado, mapa = null, aoVivo = false, lerNota, aoCriar, aoEditar, coberto }: Props) {
  if (estado.tipo !== "pronto") {
    return (
      <section className="universo universo--aviso" aria-labelledby="t-inicio">
        <h1 id="t-inicio" className="visually-hidden">
          Universo
        </h1>
        {estado.tipo === "carregando" ? <Carregando /> : <Erro mensagem={estado.mensagem} />}
      </section>
    );
  }
  return (
    <>
      <Universo
        dados={estado.dados}
        mapa={mapa}
        aoVivo={aoVivo}
        lerNota={lerNota}
        aoCriar={aoCriar}
        aoEditar={aoEditar}
        coberto={coberto}
      />
      {estado.dados.nos.length === 0 && (
        <p className="universo__vazio chapa">
          Nenhum documento no vault ainda. <LinkSpa para="upload">Envie um documento</LinkSpa> ou escreva uma nota pelo
          lápis para acender a primeira estrela.
        </p>
      )}
    </>
  );
}
