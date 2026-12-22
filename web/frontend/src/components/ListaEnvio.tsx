import type { EstadoEnvio, ItemEnvio } from "../hooks/useFilaEnvio";
import { Icone, type NomeIcone } from "./Icone";

const ICONE: Record<EstadoEnvio["tipo"], NomeIcone> = {
  "na-fila": "documento",
  enviando: "carregando",
  concluida: "confirmar",
  erro: "erro",
};

function textoDoEstado(estado: EstadoEnvio): string {
  switch (estado.tipo) {
    case "na-fila":
      return "Na fila";
    case "enviando":
      return "Enviando e lendo o documento…";
    case "concluida":
      return "Pronto: virou nota";
    case "erro":
      return estado.mensagem;
  }
}

function resumo(itens: readonly ItemEnvio[]): string {
  const prontos = itens.filter((i) => i.estado.tipo === "concluida").length;
  const falhas = itens.filter((i) => i.estado.tipo === "erro").length;
  const total = `${prontos} de ${itens.length} ${itens.length === 1 ? "pronto" : "prontos"}`;
  return falhas === 0 ? total : `${total}, ${falhas} com erro`;
}

/** Andamento de cada arquivo da fila; o resumo é o que o leitor de tela anuncia. */
export function ListaEnvio({ itens }: { itens: readonly ItemEnvio[] }) {
  if (itens.length === 0) return null;
  return (
    <div className="envio">
      <p role="status" className="envio__resumo">
        {resumo(itens)}
      </p>
      <ul className="envio__lista" aria-label="Arquivos enviados" tabIndex={0}>
        {itens.map(({ id, nome, estado }) => (
          <li key={id} className={`envio__item envio__item--${estado.tipo}`}>
            <Icone
              nome={ICONE[estado.tipo]}
              size={18}
              className={estado.tipo === "enviando" ? "girar" : undefined}
            />
            <span className="envio__nome" title={nome}>
              {nome}
            </span>
            <small role={estado.tipo === "erro" ? "alert" : undefined}>{textoDoEstado(estado)}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}
