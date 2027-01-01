import { useId, type ReactNode } from "react";

interface Props {
  titulo: string;
  /** Uma frase: o que se faz nesta página. */
  apoio?: ReactNode;
  /** Botões que valem para a página toda. */
  acoes?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** O mesmo começo em toda página: título, uma frase que a explica e as ações dela. */
export function Pagina({ titulo, apoio, acoes, className, children }: Props) {
  const id = useId();
  return (
    <section className={`pagina${className ? ` ${className}` : ""}`} aria-labelledby={id}>
      <header className="pagina__topo">
        <div>
          <h1 id={id}>{titulo}</h1>
          {apoio && <p className="apoio">{apoio}</p>}
        </div>
        {acoes && <div className="acoes">{acoes}</div>}
      </header>
      {children}
    </section>
  );
}
