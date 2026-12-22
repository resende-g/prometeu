export type Acao = { tipo: "ocioso" } | { tipo: "trabalhando" } | { tipo: "ok"; texto: string } | { tipo: "erro"; texto: string };

/** O que uma ação de um clique está fazendo ou como terminou. */
export function Situacao({ acao }: { acao: Acao }) {
  if (acao.tipo === "trabalhando") return <span role="status">Um instante…</span>;
  if (acao.tipo === "ok") return <span role="status">{acao.texto}</span>;
  if (acao.tipo === "erro") {
    return (
      <span role="alert" className="aviso-erro">
        {acao.texto}
      </span>
    );
  }
  return null;
}
