import { useCallback, useRef, useState } from "react";
import { formatarBytes } from "../pages/estado";

/** Como terminou o envio de um arquivo. */
export type ResultadoEnvio = { tipo: "concluida" } | { tipo: "erro"; mensagem: string };
export type EstadoEnvio = { tipo: "na-fila" } | { tipo: "enviando" } | ResultadoEnvio;
export type Enviar = (arquivo: File) => Promise<ResultadoEnvio>;

export interface ItemEnvio {
  id: number;
  nome: string;
  estado: EstadoEnvio;
}

export interface FilaEnvio {
  itens: readonly ItemEnvio[];
  limiteBytes: number;
  adicionar: (arquivos: Iterable<File>) => void;
}

const MOTIVOS: Record<string, string> = {
  PDF_VISUAL_ONLY_CONTENT: "É um PDF digitalizado (só imagem), que o Prometeu ainda não lê.",
  PDF_ENCRYPTED: "O PDF está protegido por senha.",
  EPUB_DRM: "O EPUB está protegido por DRM.",
  EPUB_FIXED_LAYOUT: "EPUB de layout fixo não é suportado.",
  VAULT_NOTE_EDITED: "A nota deste documento foi editada à mão e não foi alterada.",
  INPUT_FORMAT_UNKNOWN: "Não é um PDF, EPUB, DOCX nem Markdown (texto em UTF-8).",
  INPUT_TOO_LARGE: "O arquivo é grande demais.",
  VAULT_PATH_OUTSIDE: "O nome do arquivo não é aceito. Renomeie e tente de novo.",
  VAULT_NOTE_LOCKED: "A nota está aberta em outro programa. Feche e tente de novo.",
};

/** O código de falha da ingestão em uma frase; sem frase própria, mostra o código. */
export function motivoDaFalha(codigo = "INGEST_FAILED"): string {
  return MOTIVOS[codigo] ?? `Não foi possível ler (${codigo}).`;
}

const terminou = (item: ItemEnvio) => item.estado.tipo === "concluida" || item.estado.tipo === "erro";

/**
 * Fila de envio: um arquivo por vez, porque o servidor faz uma ingestão por vez (a segunda é
 * 429). Uma falha não para as demais. Mora no App, não no painel: fechar o painel não perde a
 * fila. Um lote novo, com o anterior já terminado, substitui a lista.
 */
export function useFilaEnvio(enviar: Enviar, limiteBytes: number): FilaEnvio {
  const [itens, setItens] = useState<readonly ItemEnvio[]>([]);
  const espera = useRef<{ id: number; arquivo: File }[]>([]);
  const andando = useRef(false);
  const proximoId = useRef(1);

  const adicionar = useCallback(
    (arquivos: Iterable<File>) => {
      const novos = Array.from(arquivos, (arquivo): ItemEnvio => {
        const id = proximoId.current++;
        if (arquivo.size > limiteBytes) {
          const mensagem = `O arquivo passa de ${formatarBytes(limiteBytes)}.`;
          return { id, nome: arquivo.name, estado: { tipo: "erro", mensagem } };
        }
        espera.current.push({ id, arquivo });
        return { id, nome: arquivo.name, estado: { tipo: "na-fila" } };
      });
      if (novos.length === 0) return;
      setItens((atuais) => (atuais.every(terminou) ? novos : [...atuais, ...novos]));

      const marcar = (id: number, estado: EstadoEnvio) =>
        setItens((atuais) => atuais.map((item) => (item.id === id ? { ...item, estado } : item)));
      const andar = async () => {
        if (andando.current) return;
        andando.current = true;
        for (let vez = espera.current.shift(); vez !== undefined; vez = espera.current.shift()) {
          marcar(vez.id, { tipo: "enviando" });
          const resultado = await enviar(vez.arquivo).catch(
            (): ResultadoEnvio => ({ tipo: "erro", mensagem: "Algo deu errado. Tente de novo." }),
          );
          marcar(vez.id, resultado);
        }
        andando.current = false;
      };
      void andar();
    },
    [enviar, limiteBytes],
  );

  return { itens, limiteBytes, adicionar };
}
