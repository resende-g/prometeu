import type { MouseEvent, ReactNode } from "react";
import { ROTAS, navegar, type IdRota } from "../rotas";

interface Props {
  para: IdRota;
  children: ReactNode;
  className?: string;
}

/** Link real (href) que navega por pushState, sem recarregar a página. */
export function LinkSpa({ para, children, className }: Props) {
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
