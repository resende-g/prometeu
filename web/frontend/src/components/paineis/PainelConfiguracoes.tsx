import { useCallback, useEffect, useRef, useState } from "react";
import { requisitar } from "../../api/cliente";
import { mensagemDeErro } from "../../hooks/useApi";
import type { EntradaAutomatica } from "../../hooks/useEntradaAutomatica";
import { Termos } from "../../pages/Termos";
import { Icone } from "../Icone";
import { SecaoEntrada } from "./SecaoEntrada";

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

interface Atualizacao {
  atual: string;
  ultima: string | null;
  ha_nova: boolean;
  url: string;
}

type Acao = { tipo: "ocioso" } | { tipo: "trabalhando" } | { tipo: "ok"; texto: string } | { tipo: "erro"; texto: string };

const POST = { metodo: "POST" as const, corpo: "", cabecalhos: { "Content-Type": "text/plain" } };

function Situacao({ acao }: { acao: Acao }) {
  if (acao.tipo === "trabalhando") return <span role="status">Um instante…</span>;
  if (acao.tipo === "ok") return <span role="status">{acao.texto}</span>;
  if (acao.tipo === "erro") {
    return (
      <span role="alert" className="aviso-erro">
        {acao.texto}
      </span>
    );
  }
  return null;
}

/** Painel do botão Configurações: IAs em um clique, atualizações, aparência, sobre e termos. */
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
  const [integracoes, setIntegracoes] = useState<Integracoes | "carregando" | "erro">("carregando");
  const [acoes, setAcoes] = useState<Record<string, Acao>>({});
  const [skills, setSkills] = useState<Acao>({ tipo: "ocioso" });
  const [atualizacao, setAtualizacao] = useState<Acao>({ tipo: "ocioso" });
  const [linkNova, setLinkNova] = useState<string | null>(null);
  const termos = useRef<HTMLDialogElement>(null);

  const carregar = useCallback(() => {
    requisitar("/api/integracoes")
      .then((d) => setIntegracoes(d as Integracoes))
      .catch(() => setIntegracoes("erro"));
  }, []);
  useEffect(carregar, [carregar]);

  const conectar = (c: Cliente) => {
    setAcoes((a) => ({ ...a, [c.id]: { tipo: "trabalhando" } }));
    requisitar(`/api/integracoes/${encodeURIComponent(c.id)}`, POST)
      .then(() => {
        setAcoes((a) => ({ ...a, [c.id]: { tipo: "ok", texto: `${c.nome} conectado. Reabra-o para usar o Prometeu.` } }));
        carregar();
      })
      .catch((e: unknown) => setAcoes((a) => ({ ...a, [c.id]: { tipo: "erro", texto: mensagemDeErro(e) } })));
  };

  const instalarSkills = () => {
    setSkills({ tipo: "trabalhando" });
    requisitar("/api/integracoes/skills", POST)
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

  const procurar = () => {
    setAtualizacao({ tipo: "trabalhando" });
    setLinkNova(null);
    requisitar("/api/atualizacoes", POST)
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
