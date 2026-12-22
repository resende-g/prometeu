import { useEffect, useState, useSyncExternalStore } from "react";
import { assinarAtividade, obterAtividade } from "../api/cliente";
import { Icone } from "./Icone";

/** Pedido mais curto que isto não chega a mostrar nada; depois de aparecer, fica o bastante para ser visto. */
const ESPERA_MS = 250;
const MINIMO_MS = 500;

/**
 * Aviso único de "carregando" do app: aparece sempre que um pedido ao servidor demora ou um
 * documento está sendo lido, em qualquer tela e com qualquer painel aberto.
 */
export function IndicadorAtividade({ tarefa }: { tarefa: string | null }) {
  const pendentes = useSyncExternalStore(assinarAtividade, obterAtividade, obterAtividade);
  const ocupado = tarefa !== null || pendentes > 0;
  const [visivel, setVisivel] = useState(false);
  useEffect(() => {
    if (ocupado === visivel) return;
    const t = window.setTimeout(() => setVisivel(ocupado), ocupado ? ESPERA_MS : MINIMO_MS);
    return () => window.clearTimeout(t);
  }, [ocupado, visivel]);
  return (
    <div role="status" className="atividade" data-visivel={visivel}>
      {visivel && (
        <>
          <Icone nome="carregando" size={18} className="girar" />
          <span>{tarefa ?? "Carregando…"}</span>
        </>
      )}
    </div>
  );
}
