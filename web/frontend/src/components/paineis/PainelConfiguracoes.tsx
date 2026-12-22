import { useRef, useState } from "react";
import { acionar } from "../../api/cliente";
import { mensagemDeErro } from "../../hooks/useApi";
import type { EntradaAutomatica } from "../../hooks/useEntradaAutomatica";
import { Termos } from "../../pages/Termos";
import { Icone } from "../Icone";
import { SecaoEntrada } from "./SecaoEntrada";
import { Situacao, type Acao } from "./Situacao";

export interface InfoServidor {
  vault: string;
  versao: string;
}

interface Atualizacao {
  atual: string;
  ultima: string | null;
  ha_nova: boolean;
  url: string;
}

/** Painel Configurações: pasta de entrada, atualizações, aparência, sobre e termos. */
export function PainelConfiguracoes({
  servidor,
  entrada = null,
  reduzirTransparencia,
  aoAlternarTransparencia,
}: {
  servidor: InfoServidor | null;
  entrada?: EntradaAutomatica | null;
  reduzirTransparencia: boolean;
  aoAlternarTransparencia: (valor: boolean) => void;
}) {
  const [atualizacao, setAtualizacao] = useState<Acao>({ tipo: "ocioso" });
  const [linkNova, setLinkNova] = useState<string | null>(null);
  const termos = useRef<HTMLDialogElement>(null);

  const procurar = () => {
    setAtualizacao({ tipo: "trabalhando" });
    setLinkNova(null);
    acionar("/api/atualizacoes")
      .then((d) => {
        const a = d as Atualizacao;
        if (a.ha_nova && a.ultima) {
          setLinkNova(a.url);
          setAtualizacao({ tipo: "ok", texto: `Há uma versão nova: ${a.ultima} (você tem a ${a.atual}).` });
        } else if (a.ultima === null) {
          setAtualizacao({ tipo: "ok", texto: "Ainda não há versão publicada para baixar." });
        } else {
          setAtualizacao({ tipo: "ok", texto: `Você está na versão mais nova (${a.atual}).` });
        }
      })
      .catch((e: unknown) => setAtualizacao({ tipo: "erro", texto: mensagemDeErro(e) }));
  };

  return (
    <div className="painel painel--config">
      {entrada && <SecaoEntrada entrada={entrada} />}

      <section aria-labelledby="cfg-atualizacoes">
        <h2 id="cfg-atualizacoes">
          <Icone nome="atualizar" size={18} /> Atualizações
        </h2>
        <p className="painel__dica">
          Procurar atualizações consulta a lista de versões no GitHub, pela internet. É a única vez que o Prometeu usa a rede, e
          nenhum dado seu é enviado.
        </p>
        <div className="painel__linha">
          <button type="button" className="painel__acao" onClick={procurar} disabled={atualizacao.tipo === "trabalhando"}>
            Procurar atualizações
          </button>
          <Situacao acao={atualizacao} />
        </div>
        {linkNova && (
          <a href={linkNova} target="_blank" rel="noopener noreferrer">
            Baixar a versão nova
          </a>
        )}
      </section>

      <section aria-labelledby="cfg-aparencia">
        <h2 id="cfg-aparencia">Aparência</h2>
        <label>
          <input
            type="checkbox"
            checked={reduzirTransparencia}
            onChange={(e) => aoAlternarTransparencia(e.target.checked)}
          />
          Reduzir transparência dos painéis
        </label>
      </section>

      <section aria-labelledby="cfg-sobre">
        <h2 id="cfg-sobre">Sobre</h2>
        {servidor && (
          <dl>
            <dt>Vault</dt>
            <dd>{servidor.vault}</dd>
            <dt>Versão</dt>
            <dd>{servidor.versao}</dd>
          </dl>
        )}
        <button type="button" className="painel__link" onClick={() => termos.current?.showModal?.()}>
          <Icone nome="termos" size={16} /> Termos e privacidade
        </button>
      </section>

      <dialog ref={termos} className="chapa painel__dialogo" aria-label="Termos e privacidade">
        <Termos />
        <form method="dialog">
          <button type="submit" className="painel__acao">
            Fechar
          </button>
        </form>
      </dialog>
    </div>
  );
}
