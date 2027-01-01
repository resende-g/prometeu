import { useEffect, useState } from "react";
import { acionar, requisitar } from "../../api/cliente";
import { mensagemDeErro } from "../../hooks/useApi";
import { Icone } from "../Icone";
import { Situacao, type Acao } from "./Situacao";

interface Versoes {
  atual: string;
  ultima: string | null;
  ha_nova: boolean;
  url: string;
  /** Só no aplicativo instalado no Windows, e se a release traz o instalador. */
  pode_instalar?: boolean;
  /** Só no pacote do Linux: o arquivo da release e o comando com que a pessoa o instala. */
  pacote?: { arquivo: string; comando: string } | null;
}

type Andamento =
  | { estado: "parado" | "esperando" | "instalando" }
  | { estado: "baixando"; baixado: number; total: number | null }
  | { estado: "falhou"; mensagem: string };

const INTERVALO_MS = 500;
const emAndamento = (a: Andamento) => a.estado !== "parado" && a.estado !== "falhou";

function texto(a: Andamento): string {
  if (a.estado === "esperando") return "Baixado. Esperando terminar a leitura de um documento…";
  if (a.estado === "instalando") return "Instalando. O Prometeu vai fechar e abrir de novo sozinho.";
  if (a.estado === "baixando" && a.baixado > 0) {
    const mb = (n: number) => Math.round(n / 1024 / 1024);
    return a.total ? `Baixando: ${mb(a.baixado)} de ${mb(a.total)} MB` : `Baixando: ${mb(a.baixado)} MB`;
  }
  return "Preparando o download…";
}

/** Atualizações: procurar versão nova; no Windows, instalar com um clique; no Linux, dizer como. */
export function SecaoAtualizacoes() {
  const [procura, setProcura] = useState<Acao>({ tipo: "ocioso" });
  const [nova, setNova] = useState<Versoes | null>(null);
  const [andamento, setAndamento] = useState<Andamento>({ estado: "parado" });
  const atualizando = emAndamento(andamento);

  useEffect(() => {
    if (!atualizando) return;
    const id = window.setInterval(() => {
      requisitar("/api/atualizacoes/instalar", { silenciosa: true })
        .then((d) => setAndamento(d as Andamento))
        // O servidor some quando o Prometeu fecha para instalar: a última mensagem continua valendo.
        .catch(() => window.clearInterval(id));
    }, INTERVALO_MS);
    return () => window.clearInterval(id);
  }, [atualizando]);

  const procurar = () => {
    setProcura({ tipo: "trabalhando" });
    setNova(null);
    setAndamento({ estado: "parado" });
    acionar("/api/atualizacoes")
      .then((d) => {
        const v = d as Versoes;
        if (v.ha_nova && v.ultima) {
          setNova(v);
          setProcura({ tipo: "ok", texto: `Há uma versão nova: ${v.ultima} (você tem a ${v.atual}).` });
        } else if (v.ultima === null) {
          setProcura({ tipo: "ok", texto: "Ainda não há versão publicada para baixar." });
        } else {
          setProcura({ tipo: "ok", texto: `Você está na versão mais nova (${v.atual}).` });
        }
      })
      .catch((e: unknown) => setProcura({ tipo: "erro", texto: mensagemDeErro(e) }));
  };

  const atualizar = () => {
    setAndamento({ estado: "baixando", baixado: 0, total: null });
    acionar("/api/atualizacoes/instalar")
      .then((d) => setAndamento(d as Andamento))
      .catch((e: unknown) => setAndamento({ estado: "falhou", mensagem: mensagemDeErro(e) }));
  };

  return (
    <section aria-labelledby="cfg-atualizacoes">
      <h2 id="cfg-atualizacoes">
        <Icone nome="atualizar" size={18} /> Atualizações
      </h2>
      <p className="painel__dica">
        Procurar atualizações consulta a lista de versões no GitHub, pela internet. O Prometeu só usa a rede aqui, quando você
        clica, e nenhum dado seu é enviado.
      </p>
      <div className="painel__linha">
        <button type="button" className="painel__acao" onClick={procurar} disabled={procura.tipo === "trabalhando" || atualizando}>
          Procurar atualizações
        </button>
        <Situacao acao={procura} />
      </div>
      {nova?.pode_instalar && !atualizando && (
        <>
          <p className="painel__dica">
            Atualizar agora baixa o instalador do GitHub, confere o arquivo, fecha o Prometeu e o abre de novo na {nova.ultima}.
            Seu vault e suas configurações não mudam.
          </p>
          <div className="painel__linha">
            <button type="button" className="painel__acao" onClick={atualizar}>
              {andamento.estado === "falhou" ? "Tentar atualizar de novo" : "Atualizar agora"}
            </button>
          </div>
        </>
      )}
      {atualizando && (
        <div className="painel__progresso">
          <span role="status">{texto(andamento)}</span>
          <progress
            aria-label="Andamento da atualização"
            {...(andamento.estado === "baixando" && andamento.total ? { value: andamento.baixado, max: andamento.total } : {})}
          />
        </div>
      )}
      {andamento.estado === "falhou" && (
        <p role="alert" className="aviso-erro">
          {andamento.mensagem}
        </p>
      )}
      {nova?.pacote && (
        <>
          <p className="painel__dica">
            Baixe o <code>{nova.pacote.arquivo}</code> na página da versão, feche o Prometeu e abra o arquivo. Se preferir o
            terminal, rode este comando na pasta do download:
          </p>
          <p className="painel__caminho">
            <code>{nova.pacote.comando}</code>
          </p>
          <p className="painel__dica">
            O Prometeu não instala nada sozinho. Seu vault e suas configurações não mudam.
          </p>
        </>
      )}
      {nova && (!nova.pode_instalar || andamento.estado === "falhou") && (
        <a href={nova.url} target="_blank" rel="noopener noreferrer">
          Baixar a versão nova
        </a>
      )}
    </section>
  );
}
