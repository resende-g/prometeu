import { useCallback, useEffect, useState } from "react";
import { acionar, requisitar } from "../../api/cliente";
import { mensagemDeErro } from "../../hooks/useApi";
import { Icone } from "../Icone";
import { Situacao, type Acao } from "./Situacao";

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

/** Painel Conectar com IA: registra o Prometeu em cada IA com um clique e instala as skills. */
export function PainelIA() {
  const [integracoes, setIntegracoes] = useState<Integracoes | "carregando" | "erro">("carregando");
  const [acoes, setAcoes] = useState<Record<string, Acao>>({});
  const [skills, setSkills] = useState<Acao>({ tipo: "ocioso" });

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
    <div className="painel">
      <section aria-labelledby="ia-titulo">
        <h2 id="ia-titulo">
          <Icone nome="conectar-ia" size={18} /> Conectar com IA
        </h2>
        <p className="painel__dica">Um clique registra o Prometeu na IA. O arquivo de configuração dela ganha uma cópia de segurança antes.</p>
        {integracoes === "carregando" && (
          <p role="status" className="situacao">
            <Icone nome="carregando" size={18} className="girar" /> Procurando as IAs deste computador…
          </p>
        )}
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
    </div>
  );
}
