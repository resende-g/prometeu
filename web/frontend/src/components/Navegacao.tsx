import type { MouseEvent, ReactNode } from "react";
import { ROTAS, navegar, type IdRota } from "../rotas";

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

export function Navegacao({ atual }: { atual: IdRota }) {
  return (
    <nav className="glass navegacao" aria-label="Principal">
      <ul>
        {(Object.entries(ROTAS) as [IdRota, (typeof ROTAS)[IdRota]][])
          .filter(([, r]) => r.menu)
          .map(([id, r]) => (
            <li key={id}>
              <a
                href={r.caminho}
                aria-current={id === atual ? "page" : undefined}
                onClick={(e) => {
                  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                  e.preventDefault();
                  navegar(id);
                }}
              >
                {r.rotulo}
              </a>
            </li>
          ))}
      </ul>
    </nav>
  );
}
