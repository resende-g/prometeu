import { Carregando, Erro } from "../components/Aviso";
import { Pagina } from "../components/Pagina";
import { PainelConfiguracoes } from "../components/paineis/PainelConfiguracoes";
import type { EntradaAutomatica } from "../hooks/useEntradaAutomatica";
import { ROTAS } from "../rotas";
import type { ConfigServidor, Estado } from "./estado";

interface Props {
  estado: Estado<ConfigServidor>;
  entrada?: EntradaAutomatica | null;
  reduzirTransparencia: boolean;
  aoAlternar: (valor: boolean) => void;
}

export function Configuracoes({ estado, entrada = null, reduzirTransparencia, aoAlternar }: Props) {
  return (
    <Pagina titulo={ROTAS.configuracoes.rotulo} apoio="Onde ficam as suas notas e como o Prometeu trabalha com elas.">
      {estado.tipo === "carregando" && <Carregando />}
      {estado.tipo === "erro" && <Erro mensagem={estado.mensagem} />}
      <PainelConfiguracoes
        servidor={estado.tipo === "pronto" ? estado.dados : null}
        entrada={entrada}
        reduzirTransparencia={reduzirTransparencia}
        aoAlternarTransparencia={aoAlternar}
      />
    </Pagina>
  );
}
