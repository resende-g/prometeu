import { useCallback, useId, useRef, useState, type ReactNode } from "react";
import { mudarAjustes, useAjustes, type Vista } from "../universo/estado";
import { useSuspenso } from "../hooks/useSuspenso";
import { Icone, type NomeIcone } from "./Icone";
import { PainelAjustes } from "./paineis/PainelAjustes";
import { PainelFiltro } from "./paineis/PainelFiltro";

const VISTAS: readonly [Vista, string, NomeIcone][] = [
  ["universo", "Universo", "universo"],
  ["neural", "Cérebro", "cerebro"],
  ["arvore", "Árvore", "arvore"],
];

interface SuspensoProps {
  icone: NomeIcone;
  /** O texto do botão; o nome inteiro, `titulo`, começa por ele. */
  rotulo: string;
  titulo: string;
  /** Vai junto do nome do botão e acende a marca (ex.: "2 tipos ocultos"). */
  aviso?: string;
  children: ReactNode;
}

/** Botão que abre um painel de vidro logo abaixo dele. */
function Suspenso({ icone, rotulo, titulo, aviso, children }: SuspensoProps) {
  const [aberto, setAberto] = useState(false);
  const caixa = useRef<HTMLDivElement>(null);
  const botao = useRef<HTMLButtonElement>(null);
  const id = useId();
  useSuspenso(aberto, useCallback(() => setAberto(false), []), caixa, botao);
  return (
    <div className="suspenso" ref={caixa}>
      <button
        ref={botao}
        type="button"
        className="ferramenta chapa"
        aria-label={aviso ? `${titulo} (${aviso})` : titulo}
        title={titulo}
        aria-expanded={aberto}
        aria-controls={aberto ? id : undefined}
        onClick={() => setAberto((a) => !a)}
      >
        <Icone nome={icone} size={18} />
        <span className="ferramenta__texto">{rotulo}</span>
        {aviso && <span className="ferramenta__marca" aria-hidden="true" />}
      </button>
      {aberto && (
        <div id={id} role="dialog" aria-label={titulo} className="chapa suspenso__painel">
          {children}
        </div>
      )}
    </div>
  );
}

/** Como ver o cosmos: a vista, os ajustes do desenho e os tipos de nota que aparecem. */
export function ControlesDoCeu() {
  const { vista, tiposOcultos } = useAjustes();
  const ocultos = tiposOcultos.length;
  return (
    <div className="ceu">
      <div className="ceu__vistas chapa" role="group" aria-label="Ver como">
        {VISTAS.map(([valor, nome, icone]) => (
          <button key={valor} type="button" aria-pressed={vista === valor} onClick={() => mudarAjustes({ vista: valor })}>
            <Icone nome={icone} size={18} />
            {nome}
          </button>
        ))}
      </div>
      <Suspenso icone="ajustes" rotulo="Ajustes" titulo="Ajustes do céu">
        <PainelAjustes />
      </Suspenso>
      <Suspenso
        icone="filtrar"
        rotulo="Filtrar"
        titulo="Filtrar notas"
        aviso={ocultos > 0 ? `${ocultos} ${ocultos === 1 ? "tipo oculto" : "tipos ocultos"}` : undefined}
      >
        <PainelFiltro />
      </Suspenso>
    </div>
  );
}
