import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { ErroApi, capturarToken, requisitar } from "./api/cliente";
import { IndicadorAtividade } from "./components/IndicadorAtividade";
import { Navegacao } from "./components/Navegacao";
import type { NotaLida } from "./components/LeitorNota";
import type { MapaVault, RespostaGrafo } from "./grafo/tipos";
import { mensagemDeErro, useApi } from "./hooks/useApi";
import { useAcetes } from "./hooks/useAcetes";
import { buscarNoTexto } from "./hooks/useBuscaNoTexto";
import { useEntradaAutomatica } from "./hooks/useEntradaAutomatica";
import { motivoDaFalha, useFilaEnvio, type ResultadoEnvio } from "./hooks/useFilaEnvio";
import type { AlvoEditor } from "./editor/FolhaEditor";
import { Icone } from "./components/Icone";
import { useRota } from "./hooks/useRota";
import { Acetes } from "./pages/Acetes";
import { ConectarIA } from "./pages/ConectarIA";
import { Configuracoes } from "./pages/Configuracoes";
import { Conhecimento } from "./pages/Conhecimento";
import { ErroAuth } from "./pages/ErroAuth";
import type { ConfigServidor } from "./pages/estado";
import { Inicio } from "./pages/Inicio";
import { Termos } from "./pages/Termos";
import { Upload } from "./pages/Upload";
import { navegar } from "./rotas";
import { EVENTO_ATUALIZAR, avisarNotaNova } from "./universo/estado";

// O editor traz o ProseMirror e o desenho: só é baixado quando o lápis é usado.
const FolhaEditor = lazy(() => import("./editor/FolhaEditor"));
/** O índice passa a cada 2 s: o cosmos busca de novo quando a nota já deve estar lá. */
const ESPERAS_DO_INDICE_MS = [1500, 4500];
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
  return (await requisitar(`/api/nota/${encodeURIComponent(id)}`)) as NotaLida;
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
  const [alvo, setAlvo] = useState<AlvoEditor | null>(null);
  const salvou = useRef(false);
  const fechar = useCallback(() => {
    setAlvo(null);
    if (!salvou.current) return;
    salvou.current = false;
    for (const espera of ESPERAS_DO_INDICE_MS) window.setTimeout(avisarNotaNova, espera);
  }, []);
  const anotar = useCallback(() => {
    salvou.current = true;
  }, []);
  return (
    <>
      <Inicio
        estado={grafo}
        mapa={mapa.tipo === "pronto" ? mapa.dados : null}
        aoVivo={aoVivo}
        lerNota={lerNota}
        buscarNoTexto={buscarNoTexto}
        aoCriar={(formato) => setAlvo({ tipo: "nova", formato })}
        aoEditar={(caminho) => setAlvo({ tipo: "existente", caminho })}
        coberto={alvo !== null}
      />
      {alvo !== null && (
        <Suspense
          fallback={
            <div className="ed">
              <p role="status" className="ed-espera">
                <Icone nome="carregando" size={20} className="girar" /> Abrindo o editor…
              </p>
            </div>
          }
        >
          <FolhaEditor alvo={alvo} aoFechar={fechar} aoSalvar={anotar} />
        </Suspense>
      )}
    </>
  );
}

function PaginaConhecimento() {
  const negar = useCallback(() => navegar("erro-auth"), []);
  return <Conhecimento estado={useApi<RespostaGrafo>("/api/grafo", negar)} />;
}

async function acompanhar(id: string): Promise<ResultadoEnvio> {
  for (let i = 0; i < PRAZO_INGESTAO_S; i++) {
    const e = (await requisitar(`/api/ingestoes/${encodeURIComponent(id)}`, { silenciosa: true })) as {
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
  const acetes = useAcetes();
  const servidor = config.tipo === "pronto" ? config.dados : null;
  const limiteBytes = servidor?.limite_upload_bytes ?? LIMITE_PADRAO_BYTES;
  const fila = useFilaEnvio(enviarArquivo, limiteBytes);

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

  const enviando = fila.itens.find((i) => i.estado.tipo === "enviando")?.nome ?? entrada.estado?.processando;
  const recebendo = acetes.estado?.recebendo?.nome;
  const tarefa = enviando ? `Lendo ${enviando}…` : recebendo ? `Recebendo ${recebendo} do Acetes…` : null;

  return (
    <>
      <Navegacao atual={rota} servidor={servidor} />
      <main>
        {rota === "inicio" && <PaginaInicio aoVivo={servidor?.watch ?? false} />}
        {rota === "conhecimento" && <PaginaConhecimento />}
        {rota === "upload" && <Upload fila={fila} />}
        {rota === "acetes" && <Acetes ponte={acetes} limiteBytes={limiteBytes} />}
        {rota === "conectar-ia" && <ConectarIA />}
        {rota === "configuracoes" && (
          <Configuracoes estado={config} entrada={entrada} reduzirTransparencia={reduzir} aoAlternar={alternar} />
        )}
        {rota === "termos" && <Termos movel={servidor?.movel ?? false} />}
        {rota === "erro-auth" && <ErroAuth aoFechar={() => window.close()} />}
      </main>
      <IndicadorAtividade tarefa={tarefa} />
    </>
  );
}
