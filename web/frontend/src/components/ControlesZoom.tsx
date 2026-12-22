import { Icone } from "./Icone";

interface Props {
  zoom: number;
  noMaximo: boolean;
  noMinimo: boolean;
  /** Zoom ou posição diferentes do começo. */
  mudou: boolean;
  aoAproximar: () => void;
  aoAfastar: () => void;
  aoVoltar: () => void;
}

/** Botões + e − do cosmos e do canvas; o número no meio volta ao enquadramento inicial. */
export function ControlesZoom({ zoom, noMaximo, noMinimo, mudou, aoAproximar, aoAfastar, aoVoltar }: Props) {
  const porcento = `${Math.round(zoom * 100)}%`;
  return (
    <div className="zoom chapa" role="group" aria-label="Zoom">
      <button type="button" aria-label="Aproximar" title="Aproximar (+)" disabled={noMaximo} onClick={aoAproximar}>
        <Icone nome="mais" size={20} />
      </button>
      <button
        type="button"
        className="zoom__valor"
        aria-label={`Zoom em ${porcento}. Voltar ao tamanho inicial`}
        title="Voltar ao tamanho inicial (0)"
        disabled={!mudou}
        onClick={aoVoltar}
      >
        {porcento}
      </button>
      <button type="button" aria-label="Afastar" title="Afastar (−)" disabled={noMinimo} onClick={aoAfastar}>
        <Icone nome="menos" size={20} />
      </button>
    </div>
  );
}
