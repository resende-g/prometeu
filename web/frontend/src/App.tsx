import { useCallback, useEffect, useState } from "react";
import { ErroApi, capturarToken, requisitar } from "./api/cliente";
import { Navegacao } from "./components/Navegacao";
import type { NotaLida } from "./components/Universo";
import type { MapaVault, RespostaGrafo } from "./grafo/tipos";
import { mensagemDeErro, useApi } from "./hooks/useApi";
import { useEntradaAutomatica } from "./hooks/useEntradaAutomatica";
import { motivoDaFalha, useFilaEnvio, type ResultadoEnvio } from "./hooks/useFilaEnvio";
import { useRota } from "./hooks/useRota";
import { ConectarIA } from "./pages/ConectarIA";
import { Configuracoes, type ConfigServidor } from "./pages/Configuracoes";
import { Conhecimento } from "./pages/Conhecimento";
import { ErroAuth } from "./pages/ErroAuth";
import { Inicio } from "./pages/Inicio";
import { Termos } from "./pages/Termos";
import { Upload } from "./pages/Upload";
import { navegar } from "./rotas";
import { EVENTO_ATUALIZAR, avisarNotaNova } from "./universo/estado";

const LIMITE_PADRAO_BYTES = 50 * 1024 * 1024;
// Um pouco além do prazo do servidor (150 s): se a página desistisse antes, o próximo arquivo da
// fila encontraria a ingestão ainda ocupada.
const PRAZO_INGESTAO_S = 160;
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

async function lerNota(id: string): Promise<NotaLida> {
  const nota = (await requisitar(`/api/no/${encodeURIComponent(id)}`)) as {
    titulo: string;
    texto: string;
  };
  return { titulo: nota.titulo, texto: nota.texto };
}

function PaginaInicio({ aoVivo }: { aoVivo: boolean }) {
  const negar = useCallback(() => navegar("erro-auth"), []);
  // Documento novo (painel de envio): o cosmos busca o grafo e o mapa de novo, sem recarregar.
  const [versao, setVersao] = useState(0);
  useEffect(() => {
    const atualizar = () => setVersao((v) => v + 1);
    window.addEventListener(EVENTO_ATUALIZAR, atualizar);
    return () => window.removeEventListener(EVENTO_ATUALIZAR, atualizar);
  }, []);
  const grafo = useApi<RespostaGrafo>("/api/grafo", negar, versao);
  const mapa = useApi<MapaVault>("/api/mapa", negar, versao);
  return (
    <Inicio
      estado={grafo}
      mapa={mapa.tipo === "pronto" ? mapa.dados : null}
      aoVivo={aoVivo}
      lerNota={lerNota}
    />
  );
}

function PaginaConhecimento() {
  const negar = useCallback(() => navegar("erro-auth"), []);
  return <Conhecimento estado={useApi<RespostaGrafo>("/api/grafo", negar)} />;
}

async function acompanhar(id: string): Promise<ResultadoEnvio> {
  for (let i = 0; i < PRAZO_INGESTAO_S; i++) {
    const e = (await requisitar(`/api/ingestoes/${encodeURIComponent(id)}`)) as {
      estado: string;
      codigo?: string;
    };
    if (e.estado === "concluida") return { tipo: "concluida" };
    if (e.estado === "falhou") {
      return { tipo: "erro", mensagem: motivoDaFalha(e.codigo) };
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  return { tipo: "erro", mensagem: "A ingestão demorou demais." };
}

/** Entrega o arquivo ao servidor; se a pasta de entrada estiver sendo lida, espera a vez. */
async function depositar(arquivo: File): Promise<string> {
  for (let i = 0; ; i++) {
    try {
      const { id } = (await requisitar("/api/upload", {
        metodo: "POST",
        corpo: arquivo,
        cabecalhos: {
          "Content-Type": "application/octet-stream",
          "X-Prometeu-Nome": encodeURIComponent(arquivo.name),
        },
      })) as { id: string };
      return id;
    } catch (erro) {
      const ocupado = erro instanceof ErroApi && erro.codigo === "WEB_BUSY";
      if (!ocupado || i >= PRAZO_INGESTAO_S) throw erro;
      await new Promise((r) => setTimeout(r, 1000));
    }
  }
}

/** Envia o arquivo, acompanha a ingestão e, se der certo, avisa o cosmos para se atualizar. */
async function enviarArquivo(arquivo: File): Promise<ResultadoEnvio> {
  try {
    const estado = await acompanhar(await depositar(arquivo));
    if (estado.tipo === "concluida") avisarNotaNova();
    return estado;
  } catch (erro) {
    return { tipo: "erro", mensagem: mensagemDeErro(erro) };
  }
}

export default function App() {
  const rota = useRota();
  const [reduzir, setReduzir] = useState(lerTransparencia);
  const config = useApi<ConfigServidor>("/api/config");
  const entrada = useEntradaAutomatica();
  const fila = useFilaEnvio(
    enviarArquivo,
    config.tipo === "pronto" ? config.dados.limite_upload_bytes : LIMITE_PADRAO_BYTES,
  );

  useEffect(() => {
    document.documentElement.dataset.reduzirTransparencia = String(reduzir);
  }, [reduzir]);

  useEffect(() => {
    document.documentElement.dataset.rota = rota;
  }, [rota]);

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
      <Navegacao
        atual={rota}
        fila={fila}
        entrada={entrada}
        servidor={config.tipo === "pronto" ? { vault: config.dados.vault, versao: config.dados.versao } : null}
        reduzirTransparencia={reduzir}
        aoAlternarTransparencia={alternar}
      />
      <main>
        {rota === "inicio" && (
          <PaginaInicio aoVivo={config.tipo === "pronto" && config.dados.watch} />
        )}
        {rota === "conhecimento" && <PaginaConhecimento />}
        {rota === "upload" && <Upload fila={fila} />}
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
