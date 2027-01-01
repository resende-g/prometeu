import { Carregando, Erro } from "../components/Aviso";
import { Grafo } from "../components/Grafo";
import { Pagina } from "../components/Pagina";
import type { RespostaGrafo } from "../grafo/tipos";
import { ROTAS } from "../rotas";
import { obterAjustes } from "../universo/estado";
import type { Estado } from "./estado";

export function Conhecimento({ estado }: { estado: Estado<RespostaGrafo> }) {
  return (
    <Pagina
      className="pagina--grafo"
      titulo={ROTAS.conhecimento.rotulo}
      apoio="Todas as notas, trechos e ligações do vault, para investigar de perto."
    >
      {estado.tipo === "carregando" && <Carregando />}
      {estado.tipo === "erro" && <Erro mensagem={estado.mensagem} />}
      {estado.tipo === "pronto" &&
        (estado.dados.nos.length === 0 ? (
          <p>O grafo está vazio: envie um documento para criar as primeiras notas.</p>
        ) : (
          <Grafo dados={estado.dados} formaInicial={obterAjustes().vista === "arvore" ? "arvore" : "rede"} />
        ))}
    </Pagina>
  );
}
