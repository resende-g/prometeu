import { Carregando, Erro } from "../components/Aviso";
import { Grafo } from "../components/Grafo";
import type { RespostaGrafo } from "../grafo/tipos";
import { navegar } from "../rotas";
import { mudarAjustes } from "../universo/estado";
import { Icone } from "../components/Icone";
import type { Estado } from "./estado";

export function Conhecimento({ estado }: { estado: Estado<RespostaGrafo> }) {
  return (
    <section className="pagina pagina-grafo" aria-labelledby="t-conhecimento">
      <h1 id="t-conhecimento" className="chapa titulo-flutuante">
        Conhecimento
      </h1>
      <button
        type="button"
        className="chapa pagina-grafo__arvore"
        onClick={() => {
          mudarAjustes({ vista: "arvore" });
          navegar("inicio");
        }}
      >
        <Icone nome="arvore" size={18} /> Ver como árvore
      </button>
      {estado.tipo === "carregando" && <Carregando />}
      {estado.tipo === "erro" && <Erro mensagem={estado.mensagem} />}
      {estado.tipo === "pronto" &&
        (estado.dados.nos.length === 0 ? (
          <p className="chapa aviso">O grafo está vazio: envie um documento para criar as primeiras notas.</p>
        ) : (
          <Grafo dados={estado.dados} />
        ))}
    </section>
  );
}
