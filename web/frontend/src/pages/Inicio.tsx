import retrato from "../assets/prometeu-retrato.jpg";
import { Carregando, Erro } from "../components/Aviso";
import { LinkSpa } from "../components/Navegacao";
import type { Estado } from "./estado";

export interface Resumo {
  nos_por_tipo: Record<string, number>;
  arestas_por_tipo: Record<string, number>;
  arquivos: number;
}

export function Inicio({ estado }: { estado: Estado<Resumo> }) {
  return (
    <section className="chapa pagina inicio" aria-labelledby="t-inicio">
      <img className="inicio__retrato" src={retrato} alt="" width={480} height={510} />
      <div>
        <h1 id="t-inicio">Início</h1>
        {estado.tipo === "carregando" && <Carregando />}
        {estado.tipo === "erro" && <Erro mensagem={estado.mensagem} />}
        {estado.tipo === "pronto" &&
          (estado.dados.arquivos === 0 ? (
            <p>
              Nenhum documento no vault ainda. <LinkSpa para="upload">Envie um documento</LinkSpa>{" "}
              para começar.
            </p>
          ) : (
            <>
              <p>
                {estado.dados.arquivos} arquivo(s) indexado(s).{" "}
                <LinkSpa para="conhecimento">Ver o grafo de conhecimento</LinkSpa>
              </p>
              <table>
                <caption>Nós por tipo</caption>
                <tbody>
                  {Object.entries(estado.dados.nos_por_tipo).map(([tipo, n]) => (
                    <tr key={tipo}>
                      <th scope="row">{tipo}</th>
                      <td>{n}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ))}
      </div>
    </section>
  );
}
