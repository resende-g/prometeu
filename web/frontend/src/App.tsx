import { useCallback, useEffect, useState } from "react";
import { capturarToken, requisitar } from "./api/cliente";
import { Navegacao } from "./components/Navegacao";
import type { RespostaGrafo } from "./grafo/tipos";
import { mensagemDeErro, useApi } from "./hooks/useApi";
import { useRota } from "./hooks/useRota";
import { ConectarIA } from "./pages/ConectarIA";
import { Configuracoes, type ConfigServidor } from "./pages/Configuracoes";
import { Conhecimento } from "./pages/Conhecimento";
import { ErroAuth } from "./pages/ErroAuth";
import { Inicio, type Resumo } from "./pages/Inicio";
import { Termos } from "./pages/Termos";
import { Upload, type EstadoUpload } from "./pages/Upload";
import { navegar } from "./rotas";

const CHAVE_TRANSPARENCIA = "prometeu.reduzirTransparencia";

function lerTransparencia(): boolean {
  try {
    return window.localStorage.getItem(CHAVE_TRANSPARENCIA) === "1";
  } catch {
    return false;
  }
}

// O token vem do fragmento da URL e precisa estar em memória antes do primeiro GET.
capturarToken();

function PaginaInicio() {
  const negar = useCallback(() => navegar("erro-auth"), []);
  return <Inicio estado={useApi<Resumo>("/api/estatisticas", negar)} />;
}

function PaginaConhecimento() {
  const negar = useCallback(() => navegar("erro-auth"), []);
  return <Conhecimento estado={useApi<RespostaGrafo>("/api/grafo", negar)} />;
}

async function acompanhar(id: string): Promise<EstadoUpload> {
  for (let i = 0; i < 120; i++) {
    const e = (await requisitar(`/api/ingestoes/${encodeURIComponent(id)}`)) as {
      estado: string;
    };
    if (e.estado === "concluida") return { tipo: "concluida" };
    if (e.estado === "falhou") return { tipo: "erro", mensagem: "A ingestão falhou." };
    await new Promise((r) => setTimeout(r, 1000));
  }
  return { tipo: "erro", mensagem: "A ingestão demorou demais." };
}

function PaginaUpload() {
  const config = useApi<ConfigServidor>("/api/config");
  const [estado, setEstado] = useState<EstadoUpload>({ tipo: "ocioso" });
  const limite = config.tipo === "pronto" ? config.dados.limite_upload_bytes : 50 * 1024 * 1024;
  const enviar = (arquivo: File) => {
    setEstado({ tipo: "enviando" });
    void (async () => {
      try {
        const { id } = (await requisitar("/api/upload", {
          metodo: "POST",
          corpo: arquivo,
          cabecalhos: {
            "Content-Type": "application/octet-stream",
            "X-Prometeu-Nome": encodeURIComponent(arquivo.name),
          },
        })) as { id: string };
        setEstado(await acompanhar(id));
      } catch (erro) {
        setEstado({ tipo: "erro", mensagem: mensagemDeErro(erro) });
      }
    })();
  };
  return <Upload limiteBytes={limite} estado={estado} aoEscolher={enviar} />;
}

export default function App() {
  const rota = useRota();
  const [reduzir, setReduzir] = useState(lerTransparencia);
  const config = useApi<ConfigServidor>("/api/config");

  useEffect(() => {
    document.documentElement.dataset.reduzirTransparencia = String(reduzir);
  }, [reduzir]);

  const alternar = (valor: boolean) => {
    setReduzir(valor);
    try {
      window.localStorage.setItem(CHAVE_TRANSPARENCIA, valor ? "1" : "0");
    } catch {
      /* armazenamento indisponível: vale só nesta sessão */
    }
  };

  return (
    <>
      <Navegacao atual={rota} />
      <main>
        {rota === "inicio" && <PaginaInicio />}
        {rota === "conhecimento" && <PaginaConhecimento />}
        {rota === "upload" && <PaginaUpload />}
        {rota === "conectar-ia" && <ConectarIA />}
        {rota === "configuracoes" && (
          <Configuracoes estado={config} reduzirTransparencia={reduzir} aoAlternar={alternar} />
        )}
        {rota === "termos" && <Termos />}
        {rota === "erro-auth" && <ErroAuth aoFechar={() => window.close()} />}
      </main>
    </>
  );
}
