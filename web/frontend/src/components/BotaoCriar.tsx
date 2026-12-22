import { useEffect, useRef, useState } from "react";
import { Icone } from "./Icone";

export type TipoNovo = "texto" | "canvas";

/** Lápis embaixo do busto: escolhe entre escrever uma nota de texto e desenhar um canvas. */
export function BotaoCriar({ aoCriar }: { aoCriar: (tipo: TipoNovo) => void }) {
  const [aberto, setAberto] = useState(false);
  const caixa = useRef<HTMLDivElement>(null);
  const botao = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!aberto) return;
    caixa.current?.querySelector<HTMLButtonElement>("[role='menuitem']")?.focus();
    const fora = (e: PointerEvent) => {
      if (!caixa.current?.contains(e.target as Node)) setAberto(false);
    };
    const tecla = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopImmediatePropagation();
        setAberto(false);
        botao.current?.focus();
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const itens = [...(caixa.current?.querySelectorAll<HTMLButtonElement>("[role='menuitem']") ?? [])];
        const i = itens.indexOf(document.activeElement as HTMLButtonElement);
        itens[(i + (e.key === "ArrowDown" ? 1 : -1) + itens.length) % itens.length]?.focus();
      }
    };
    document.addEventListener("pointerdown", fora);
    window.addEventListener("keydown", tecla, true);
    return () => {
      document.removeEventListener("pointerdown", fora);
      window.removeEventListener("keydown", tecla, true);
    };
  }, [aberto]);

  const criar = (tipo: TipoNovo) => {
    setAberto(false);
    aoCriar(tipo);
  };

  return (
    <div className="criar" ref={caixa}>
      <button
        ref={botao}
        type="button"
        className="criar__botao chapa"
        aria-label="Criar nota"
        title="Criar nota"
        aria-haspopup="menu"
        aria-expanded={aberto}
        onClick={() => setAberto((a) => !a)}
      >
        <Icone nome="lapis" size={20} />
      </button>
      {aberto && (
        <div className="criar__menu chapa" role="menu" aria-label="O que criar">
          <button type="button" role="menuitem" onClick={() => criar("texto")}>
            <Icone nome="documento" size={22} />
            <span>
              Nota de texto
              <small>Escrever com formatação; o arquivo é Markdown</small>
            </span>
          </button>
          <button type="button" role="menuitem" onClick={() => criar("canvas")}>
            <Icone nome="canvas" size={22} />
            <span>
              Canvas
              <small>Desenhar com formas, setas e texto à mão livre</small>
            </span>
          </button>
        </div>
      )}
    </div>
  );
}
