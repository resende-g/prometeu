import { ROTAS, navegar, type IdRota } from "../rotas";
import { nomeDaPasta, type ConfigServidor } from "../pages/estado";
import { Icone, type NomeIcone } from "./Icone";

interface Item {
  rota: IdRota;
  icone: NomeIcone;
  /** Depende do computador: não aparece no aplicativo de celular. */
  soComputador?: boolean;
}

const ITENS: readonly Item[] = [
  { rota: "inicio", icone: "universo" },
  { rota: "conhecimento", icone: "conhecimento" },
  { rota: "upload", icone: "upload", soComputador: true },
  { rota: "acetes", icone: "acetes", soComputador: true },
  { rota: "conectar-ia", icone: "conectar-ia", soComputador: true },
  { rota: "configuracoes", icone: "configuracoes" },
];

/**
 * Menu principal: cada seção com ícone e nome. No computador fica à esquerda, com a marca em cima
 * e a pasta de notas embaixo; em tela estreita vira uma barra no pé, ao alcance do polegar.
 */
export function Navegacao({ atual, servidor = null }: { atual: IdRota; servidor?: ConfigServidor | null }) {
  const movel = servidor?.movel ?? false;
  return (
    <header className="lateral">
      <p className="lateral__marca">
        <img src="./icone-192.png" alt="" width={44} height={44} />
        Prometeu
      </p>
      <nav aria-label="Principal">
        <ul>
          {ITENS.filter((i) => !(movel && i.soComputador)).map(({ rota, icone }) => (
            <li key={rota}>
              <button
                type="button"
                className="lateral__item"
                aria-current={atual === rota ? "page" : undefined}
                onClick={() => navegar(rota)}
              >
                <Icone nome={icone} size={20} />
                {ROTAS[rota].rotulo}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      {/* Só o nome da pasta: o caminho inteiro, que traz o nome da pessoa, fica em Configurações. */}
      {servidor !== null && <p className="lateral__pasta">Notas na pasta {nomeDaPasta(servidor.vault)}</p>}
    </header>
  );
}
