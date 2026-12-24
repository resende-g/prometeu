import { Carregando, Erro } from "../components/Aviso";
import { Grafo } from "../components/Grafo";
import type { RespostaGrafo } from "../grafo/tipos";
import { obterAjustes } from "../universo/estado";
import type { Estado } from "./estado";

export function Conhecimento({ estado }: { estado: Estado<RespostaGrafo> }) {
  return (
    <section className="pagina pagina-grafo" aria-labelledby="t-conhecimento">
      <h1 id="t-conhecimento" className="chapa titulo-flutuante">
        Conhecimento
      </h1>
      {estado.tipo === "carregando" && <Carregando />}
      {estado.tipo === "erro" && <Erro mensagem={estado.mensagem} />}
      {estado.tipo === "pronto" &&
        (estado.dados.nos.length === 0 ? (
          <p className="chapa aviso">O grafo está vazio: envie um documento para criar as primeiras notas.</p>
        ) : (
          <Grafo dados={estado.dados} formaInicial={obterAjustes().vista === "arvore" ? "arvore" : "rede"} />
        ))}
    </section>
  );
}
