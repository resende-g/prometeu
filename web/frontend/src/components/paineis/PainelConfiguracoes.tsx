import { useRef } from "react";
import type { EntradaAutomatica } from "../../hooks/useEntradaAutomatica";
import { formatarBytes, type ConfigServidor } from "../../pages/estado";
import { Termos } from "../../pages/Termos";
import { Icone } from "../Icone";
import { MarcaResende } from "../MarcaResende";
import { SecaoAtualizacoes } from "./SecaoAtualizacoes";
import { SecaoEntrada } from "./SecaoEntrada";
import { SecaoVault } from "./SecaoVault";

const PORTFOLIO = "https://resende-g.github.io/";

/** Painel Configurações: vault, pasta de entrada, atualizações, aparência, sobre e portfólio. */
export function PainelConfiguracoes({
  servidor,
  entrada = null,
  reduzirTransparencia,
  aoAlternarTransparencia,
}: {
  servidor: ConfigServidor | null;
  entrada?: EntradaAutomatica | null;
  reduzirTransparencia: boolean;
  aoAlternarTransparencia: (valor: boolean) => void;
}) {
  const termos = useRef<HTMLDialogElement>(null);
  const movel = servidor?.movel ?? false;

  return (
    <div className="painel painel--config">
      {servidor && (
        <SecaoVault vault={servidor.vault} podeTrocar={servidor.pode_trocar_vault ?? false} movel={movel} />
      )}

      {!movel && entrada && <SecaoEntrada entrada={entrada} />}

      {!movel && <SecaoAtualizacoes />}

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
            <dt>Versão</dt>
            <dd>{servidor.versao}</dd>
            {!movel && (
              <>
                <dt>Mudanças no vault</dt>
                <dd>{servidor.watch ? "Aparecem sozinhas" : "Aparecem ao indexar de novo (sem --watch)"}</dd>
                <dt>Tamanho máximo de cada arquivo</dt>
                <dd>{formatarBytes(servidor.limite_upload_bytes)}</dd>
              </>
            )}
          </dl>
        )}
        <button type="button" className="painel__link" onClick={() => termos.current?.showModal?.()}>
          <Icone nome="termos" size={16} /> Termos e privacidade
        </button>
      </section>

      <a className="painel__portfolio" href={PORTFOLIO} target="_blank" rel="noopener noreferrer">
        <MarcaResende altura={20} />
        <span>
          Portfólio do Gabriel Resende
          <small>resende-g.github.io, abre no navegador</small>
        </span>
        <Icone nome="sair" size={18} />
      </a>

      <dialog ref={termos} className="chapa painel__dialogo" aria-label="Termos e privacidade">
        <Termos movel={movel} />
        <form method="dialog">
          <button type="submit" className="painel__acao">
            Fechar
          </button>
        </form>
      </dialog>
    </div>
  );
}
