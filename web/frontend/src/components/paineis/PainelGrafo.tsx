import { COR_TIPO, ROTULO_TIPO, TIPOS_NO } from "../../grafo/modelo";
import type { TipoNo } from "../../grafo/tipos";
import { navegar } from "../../rotas";
import { mudarAjustes, useAjustes } from "../../universo/estado";
import { Icone } from "../Icone";

// Trechos e seções são partes de um documento: no cosmos só fazem sentido no grafo detalhado.
const TIPOS_DO_COSMOS = TIPOS_NO.filter((t) => t !== "trecho" && t !== "secao");

/** Painel do botão Grafo: quais tipos de nota aparecem no cosmos e o grafo detalhado. */
export function PainelGrafo({ aoAbrirGrafo }: { aoAbrirGrafo?: () => void }) {
  const ajustes = useAjustes();
  const ocultos = new Set(ajustes.tiposOcultos);
  const alternar = (tipo: TipoNo) => {
    const novo = new Set(ocultos);
    if (novo.has(tipo)) novo.delete(tipo);
    else novo.add(tipo);
    mudarAjustes({ tiposOcultos: [...novo] });
  };
  return (
    <div className="painel">
      <fieldset className="painel__tipos">
        <legend>Tipos de nota no cosmos</legend>
        {TIPOS_DO_COSMOS.map((tipo) => (
          <label key={tipo}>
            <input type="checkbox" checked={!ocultos.has(tipo)} onChange={() => alternar(tipo)} />
            <span className="painel__amostra" style={{ background: COR_TIPO[tipo] }} aria-hidden="true" />
            {ROTULO_TIPO[tipo]}
          </label>
        ))}
      </fieldset>
      {ocultos.size > 0 && (
        <button type="button" className="painel__link" onClick={() => mudarAjustes({ tiposOcultos: [] })}>
          Mostrar todos os tipos
        </button>
      )}
      <button
        type="button"
        className="painel__acao"
        onClick={() => {
          aoAbrirGrafo?.();
          navegar("conhecimento");
        }}
      >
        <Icone nome="conhecimento" size={18} /> Abrir o grafo detalhado
      </button>
    </div>
  );
}
