import { useCallback, useEffect, useRef, useState } from "react";
import { acionar, requisitar } from "../../api/cliente";
import { mensagemDeErro } from "../../hooks/useApi";
import { Termos } from "../../pages/Termos";
import { Icone } from "../Icone";
import { SecaoAtualizacoes } from "./SecaoAtualizacoes";
import { Situacao, type Acao } from "./Situacao";

export interface InfoServidor {
  vault: string;
  versao: string;
}

interface Cliente {
  id: string;
  nome: string;
  encontrado: boolean;
  conectado: boolean;
  pode_conectar: boolean;
  detalhe: string;
}

interface Integracoes {
  clientes: Cliente[];
  skills: { disponiveis: string[]; agentes: { id: string; nome: string }[] };
}

/** Painel do botão Configurações: IAs em um clique, atualizações, aparência, sobre e termos. */
export function PainelConfiguracoes({
  servidor,
  reduzirTransparencia,
  aoAlternarTransparencia,
}: {
  servidor: InfoServidor | null;
  reduzirTransparencia: boolean;
  aoAlternarTransparencia: (valor: boolean) => void;
}) {
  const [integracoes, setIntegracoes] = useState<Integracoes | "carregando" | "erro">("carregando");
  const [acoes, setAcoes] = useState<Record<string, Acao>>({});
  const [skills, setSkills] = useState<Acao>({ tipo: "ocioso" });
  const termos = useRef<HTMLDialogElement>(null);

  const carregar = useCallback(() => {
    requisitar("/api/integracoes")
      .then((d) => setIntegracoes(d as Integracoes))
      .catch(() => setIntegracoes("erro"));
  }, []);
  useEffect(carregar, [carregar]);

  const conectar = (c: Cliente) => {
    setAcoes((a) => ({ ...a, [c.id]: { tipo: "trabalhando" } }));
    acionar(`/api/integracoes/${encodeURIComponent(c.id)}`)
      .then(() => {
        setAcoes((a) => ({ ...a, [c.id]: { tipo: "ok", texto: `${c.nome} conectado. Reabra-o para usar o Prometeu.` } }));
        carregar();
      })
      .catch((e: unknown) => setAcoes((a) => ({ ...a, [c.id]: { tipo: "erro", texto: mensagemDeErro(e) } })));
  };

  const instalarSkills = () => {
    setSkills({ tipo: "trabalhando" });
    acionar("/api/integracoes/skills")
      .then((d) => {
        const lista = (d as { instaladas: { estado: string }[] }).instaladas;
        const novas = lista.filter((i) => i.estado !== "mantida").length;
        setSkills({
          tipo: "ok",
          texto: lista.length === 0 ? "Nenhum agente com pasta de skills foi encontrado." : `${novas} skill(s) instalada(s) ou atualizada(s).`,
        });
      })
      .catch((e: unknown) => setSkills({ tipo: "erro", texto: mensagemDeErro(e) }));
  };

  const agentes = integracoes !== "carregando" && integracoes !== "erro" ? integracoes.skills.agentes : [];

  return (
    <div className="painel painel--config">
      <section aria-labelledby="cfg-ia">
        <h2 id="cfg-ia">
          <Icone nome="conectar-ia" size={18} /> Conectar com IA
        </h2>
        <p className="painel__dica">Um clique registra o Prometeu na IA. O arquivo de configuração dela ganha uma cópia de segurança antes.</p>
        {integracoes === "carregando" && <p role="status">Procurando as IAs deste computador…</p>}
        {integracoes === "erro" && (
          <p role="alert" className="aviso-erro">
            Não foi possível ver as IAs instaladas.
          </p>
        )}
        {integracoes !== "carregando" && integracoes !== "erro" && (
          <ul className="painel__clientes">
            {integracoes.clientes.map((c) => {
              const acao = acoes[c.id] ?? { tipo: "ocioso" };
              return (
                <li key={c.id}>
                  <span className="painel__cliente">
                    <strong>{c.nome}</strong>
                    <small>{c.conectado ? "Conectado" : c.encontrado ? "Encontrado" : "Não encontrado neste computador"}</small>
                  </span>
                  {c.pode_conectar && (
                    <button
                      type="button"
                      className="painel__acao"
                      disabled={acao.tipo === "trabalhando"}
                      onClick={() => conectar(c)}
                    >
                      {c.conectado ? (
                        <>
                          <Icone nome="atualizar" size={16} /> Reconectar
                        </>
                      ) : (
                        <>
                          <Icone nome="conectar-ia" size={16} /> Conectar
                        </>
                      )}
                    </button>
                  )}
                  <Situacao acao={acao} />
                </li>
              );
            })}
          </ul>
        )}
        {agentes.length > 0 && (
          <div className="painel__linha">
            <button type="button" className="painel__acao" onClick={instalarSkills} disabled={skills.tipo === "trabalhando"}>
              Instalar as skills em {agentes.map((a) => a.nome).join(", ")}
            </button>
            <Situacao acao={skills} />
          </div>
        )}
      </section>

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
