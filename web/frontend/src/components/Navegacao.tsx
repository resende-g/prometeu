import { useEffect, useId, useRef, useState, type MouseEvent, type ReactNode } from "react";
import logotipo from "../assets/prometeu-logotipo.png";
import type { EntradaAutomatica } from "../hooks/useEntradaAutomatica";
import type { FilaEnvio } from "../hooks/useFilaEnvio";
import { ROTAS, navegar, type IdRota } from "../rotas";
import { Icone } from "./Icone";
import { PainelConfiguracoes, type InfoServidor } from "./paineis/PainelConfiguracoes";
import { PainelEnvio } from "./paineis/PainelEnvio";
import { PainelGrafo } from "./paineis/PainelGrafo";
import { PainelUniverso } from "./paineis/PainelUniverso";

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

type Painel = "universo" | "grafo" | "envio" | "configuracoes";

export const DESCRICAO_ENVIO =
  "Enviar documentos: PDF, EPUB ou DOCX, um ou vários. Cada documento vira uma nota no seu vault, na pasta do assunto.";

interface Props {
  atual: IdRota;
  fila: FilaEnvio;
  servidor?: InfoServidor | null;
  entrada?: EntradaAutomatica | null;
  reduzirTransparencia?: boolean;
  aoAlternarTransparencia?: (valor: boolean) => void;
}

/**
 * Cabeçalho: o logotipo e os botões. Cada botão abre um painel por cima do cosmos, sem trocar de
 * tela (um painel por vez; fecha ao clicar fora ou com Esc). Só "Abrir o grafo detalhado", dentro
 * do painel Grafo, leva a outra tela.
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
  const cabecalho = useRef<HTMLElement>(null);
  const base = useId();
  const idPainel = (p: Painel) => `${base}-${p}`;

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
    // Os painéis do céu mexem no cosmos: fora da tela inicial, voltam a ele primeiro.
    if ((p === "universo" || p === "grafo") && atual !== "inicio") navegar("inicio");
    setAberto((a) => (a === p ? null : p));
  };

  const botao = (p: Painel, rotulo: string) => (
    <button
      type="button"
      className="aco cabecalho__botao"
      aria-expanded={aberto === p}
      aria-controls={idPainel(p)}
      aria-current={(p === "universo" && atual === "inicio") || (p === "grafo" && atual === "conhecimento") ? "page" : undefined}
      onClick={() => alternar(p)}
    >
      {rotulo}
      <Icone nome="chevron-baixo" size={16} />
    </button>
  );

  return (
    <header className="cabecalho" ref={cabecalho}>
      <LinkSpa para="inicio" className="cabecalho__marca">
        <img src={logotipo} alt="Prometeu" width={47} height={88} />
        <span className="cabecalho__assinatura">Conhecimento local</span>
      </LinkSpa>
      <nav className="navegacao" aria-label="Principal">
        <ul>
          <li>{botao("universo", "Universo")}</li>
          <li>{botao("grafo", "Grafo")}</li>
          <li className="cabecalho__envio-item">
            <button
              type="button"
              className="cabecalho__envio"
              aria-label="Enviar documentos"
              aria-describedby={`${base}-dica`}
              aria-expanded={aberto === "envio"}
              aria-controls={idPainel("envio")}
              onClick={() => alternar("envio")}
            >
              <Icone nome="upload" size={26} />
            </button>
            <span role="tooltip" id={`${base}-dica`} className="cabecalho__dica">
              {DESCRICAO_ENVIO}
            </span>
          </li>
          <li>
            <button
              type="button"
              className="aco cabecalho__botao"
              aria-expanded={aberto === "configuracoes"}
              aria-controls={idPainel("configuracoes")}
              onClick={() => alternar("configuracoes")}
            >
              <Icone nome="configuracoes" size={18} />
              Configurações
            </button>
          </li>
        </ul>
      </nav>

      {aberto === "universo" && (
        <div id={idPainel("universo")} role="dialog" aria-label="Universo" className="chapa cabecalho__painel">
          <PainelUniverso />
        </div>
      )}
      {aberto === "grafo" && (
        <div id={idPainel("grafo")} role="dialog" aria-label="Grafo" className="chapa cabecalho__painel">
          <PainelGrafo aoAbrirGrafo={() => setAberto(null)} />
        </div>
      )}
      {aberto === "envio" && (
        <div id={idPainel("envio")} role="dialog" aria-label="Enviar documentos" className="chapa cabecalho__painel">
          <PainelEnvio fila={fila} />
        </div>
      )}
      {aberto === "configuracoes" && (
        <div
          id={idPainel("configuracoes")}
          role="dialog"
          aria-label="Configurações"
          className="chapa cabecalho__painel cabecalho__painel--largo"
        >
          <PainelConfiguracoes
            servidor={servidor}
            entrada={entrada}
            reduzirTransparencia={reduzirTransparencia}
            aoAlternarTransparencia={aoAlternarTransparencia}
          />
        </div>
      )}
    </header>
  );
}
