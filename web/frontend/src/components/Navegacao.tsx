import { useEffect, useId, useRef, useState, type MouseEvent, type ReactNode } from "react";
import type { EntradaAutomatica } from "../hooks/useEntradaAutomatica";
import type { FilaEnvio } from "../hooks/useFilaEnvio";
import { ROTAS, navegar, type IdRota } from "../rotas";
import { mudarAjustes, useAjustes, vistaSeguinte, type Vista } from "../universo/estado";
import { Icone, type NomeIcone } from "./Icone";
import { PainelAjustes } from "./paineis/PainelAjustes";
import { PainelConfiguracoes, type InfoServidor } from "./paineis/PainelConfiguracoes";
import { PainelEnvio } from "./paineis/PainelEnvio";
import { PainelFiltro } from "./paineis/PainelFiltro";
import { PainelIA } from "./paineis/PainelIA";

interface LinkProps {
  para: IdRota;
  children: ReactNode;
  className?: string;
}

/** Link real (href) que navega por pushState, sem recarregar a página. */
export function LinkSpa({ para, children, className }: LinkProps) {
  const aoClicar = (e: MouseEvent<HTMLAnchorElement>) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navegar(para);
  };
  return (
    <a href={ROTAS[para].caminho} onClick={aoClicar} className={className}>
      {children}
    </a>
  );
}

type Painel = "ajustes" | "filtro" | "envio" | "ia" | "configuracoes";

const TITULO: Record<Painel, string> = {
  ajustes: "Ajustes do céu",
  filtro: "Filtrar notas",
  envio: "Enviar documentos",
  ia: "Conectar com IA",
  configuracoes: "Configurações",
};

const VISTA: Record<Vista, { nome: string; volta: string; icone: NomeIcone }> = {
  universo: { nome: "universo", volta: "ao universo", icone: "universo" },
  neural: { nome: "cérebro", volta: "ao cérebro", icone: "cerebro" },
  arvore: { nome: "árvore", volta: "à árvore", icone: "arvore" },
};

export const DESCRICAO_ENVIO =
  "PDF, EPUB ou DOCX, um ou vários. Cada documento vira uma nota no seu vault, na pasta do assunto.";

interface Props {
  atual: IdRota;
  fila: FilaEnvio;
  servidor?: InfoServidor | null;
  entrada?: EntradaAutomatica | null;
  reduzirTransparencia?: boolean;
  aoAlternarTransparencia?: (valor: boolean) => void;
}

/**
 * Dock: ícones soltos sobre o cosmos, sem barra; o nome de cada um aparece ao passar o
 * mouse ou com o foco do teclado. No computador a dock fica no topo; no celular, embaixo. O
 * primeiro ícone passa por Universo, Cérebro e Árvore; os outros abrem um painel de vidro (um por vez; fecha
 * ao clicar fora ou com Esc), menos o do grafo detalhado, que leva a outra tela.
 */
export function Navegacao({
  atual,
  fila,
  servidor = null,
  entrada = null,
  reduzirTransparencia = false,
  aoAlternarTransparencia = () => undefined,
}: Props) {
  const [aberto, setAberto] = useState<Painel | null>(null);
  const { vista, tiposOcultos } = useAjustes();
  const cabecalho = useRef<HTMLElement>(null);
  const base = useId();
  const movel = servidor?.movel ?? false;
  const idPainel = `${base}-painel`;

  useEffect(() => {
    if (aberto === null) return;
    const fora = (e: PointerEvent) => {
      if (!cabecalho.current?.contains(e.target as Node)) setAberto(null);
    };
    const tecla = (e: KeyboardEvent) => {
      if (e.key === "Escape") setAberto(null);
    };
    document.addEventListener("pointerdown", fora);
    document.addEventListener("keydown", tecla);
    return () => {
      document.removeEventListener("pointerdown", fora);
      document.removeEventListener("keydown", tecla);
    };
  }, [aberto]);

  const alternar = (p: Painel) => {
    // Ajustes e filtro mexem no cosmos: fora da tela inicial, voltam a ele primeiro.
    if ((p === "ajustes" || p === "filtro") && atual !== "inicio") navegar("inicio");
    setAberto((a) => (a === p ? null : p));
  };

  // No cosmos o ícone mostra a vista para onde ele leva; em outra tela, a vista a que ele volta.
  const noCosmos = atual === "inicio";
  const destino = noCosmos ? vistaSeguinte(vista) : vista;
  const rotuloVista = noCosmos ? `Ver como ${VISTA[destino].nome}` : `Voltar ${VISTA[destino].volta}`;
  const trocarVista = () => {
    setAberto(null);
    if (noCosmos) mudarAjustes({ vista: destino });
    else navegar("inicio");
  };

  const botao = (p: Painel, icone: NomeIcone, rotulo = TITULO[p]) => (
    <li>
      <button
        type="button"
        className={`dock__item${p === "envio" ? " dock__item--envio" : ""}`}
        aria-label={rotulo}
        aria-describedby={p === "envio" ? `${base}-dica` : undefined}
        aria-expanded={aberto === p}
        aria-controls={aberto === p ? idPainel : undefined}
        onClick={() => alternar(p)}
      >
        <Icone nome={icone} size={22} />
        {p === "filtro" && tiposOcultos.length > 0 && <span className="dock__marca" aria-hidden="true" />}
      </button>
      <span className="dock__dica" role={p === "envio" ? "tooltip" : undefined} aria-hidden={p !== "envio"}>
        {rotulo}
        {p === "envio" && <small id={`${base}-dica`}>{DESCRICAO_ENVIO}</small>}
      </span>
    </li>
  );

  return (
    <header className="cabecalho" ref={cabecalho}>
      <nav className="dock" aria-label="Principal">
        <ul>
          <li>
            <button type="button" className="dock__item" aria-label={rotuloVista} onClick={trocarVista}>
              <Icone key={rotuloVista} className="dock__vista" nome={VISTA[destino].icone} size={22} />
            </button>
            <span className="dock__dica" aria-hidden="true">
              {rotuloVista}
            </span>
          </li>
          {botao("ajustes", "ajustes")}
          {botao(
            "filtro",
            "filtrar",
            tiposOcultos.length > 0
              ? `Filtrar notas (${tiposOcultos.length} ${tiposOcultos.length === 1 ? "tipo oculto" : "tipos ocultos"})`
              : undefined,
          )}
          <li>
            <button
              type="button"
              className="dock__item"
              aria-label="Grafo detalhado"
              aria-current={atual === "conhecimento" ? "page" : undefined}
              onClick={() => {
                setAberto(null);
                navegar("conhecimento");
              }}
            >
              <Icone nome="conhecimento" size={22} />
            </button>
            <span className="dock__dica" aria-hidden="true">
              Grafo detalhado
            </span>
          </li>
          {!movel && botao("envio", "upload")}
          {!movel && botao("ia", "conectar-ia")}
          {botao("configuracoes", "configuracoes")}
        </ul>
      </nav>

      {aberto !== null && (
        <div id={idPainel} key={aberto} role="dialog" aria-label={TITULO[aberto]} className="chapa cabecalho__painel">
          {aberto === "ajustes" && <PainelAjustes />}
          {aberto === "filtro" && <PainelFiltro />}
          {aberto === "envio" && <PainelEnvio fila={fila} />}
          {aberto === "ia" && <PainelIA />}
          {aberto === "configuracoes" && (
            <PainelConfiguracoes
              servidor={servidor}
              entrada={entrada}
              reduzirTransparencia={reduzirTransparencia}
              aoAlternarTransparencia={aoAlternarTransparencia}
            />
          )}
        </div>
      )}
    </header>
  );
}
