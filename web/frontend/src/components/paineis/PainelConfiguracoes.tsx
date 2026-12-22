import { useRef } from "react";
import type { EntradaAutomatica } from "../../hooks/useEntradaAutomatica";
import { Termos } from "../../pages/Termos";
import { Icone } from "../Icone";
import { SecaoAtualizacoes } from "./SecaoAtualizacoes";
import { SecaoEntrada } from "./SecaoEntrada";

export interface InfoServidor {
  vault: string;
  versao: string;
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
  const termos = useRef<HTMLDialogElement>(null);

  return (
    <div className="painel painel--config">
      {entrada && <SecaoEntrada entrada={entrada} />}

      <SecaoAtualizacoes />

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
