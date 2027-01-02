import { useEffect, useState } from "react";
import { requisitar } from "../api/cliente";
import { mensagemDeErro } from "./useApi";

/** Um item de `GET /api/buscar`. */
interface ItemDaBusca {
  id: string;
  nota: string | null;
  trecho: string;
}

/** Uma nota achada pelo texto, com o trecho que mais combina com a busca. */
export interface AchadaNoTexto {
  id: string;
  titulo: string;
  trecho: string;
}

export type BuscarNoTexto = (texto: string) => Promise<AchadaNoTexto[]>;

export type EstadoDaBusca =
  | { tipo: "parada" }
  | { tipo: "buscando" }
  | { tipo: "pronta"; achadas: readonly AchadaNoTexto[] }
  | { tipo: "erro"; mensagem: string };

const ESPERA_MS = 300;
/** Com uma letra só, quase toda nota entra. */
const MINIMO_LETRAS = 2;
/** O teto do servidor: são trechos, e vários podem ser da mesma nota. */
const LIMITE_TRECHOS = 50;
const PARADA: EstadoDaBusca = { tipo: "parada" };
const BUSCANDO: EstadoDaBusca = { tipo: "buscando" };

function nomeDoArquivo(caminho: string): string {
  return caminho.slice(caminho.lastIndexOf("/") + 1).replace(/\.md$/iu, "");
}

/** Os trechos vêm do mais para o menos parecido: o primeiro de cada nota a representa. */
export function juntarPorNota(itens: readonly ItemDaBusca[]): AchadaNoTexto[] {
  const notas = new Map<string, AchadaNoTexto>();
  for (const { id, nota, trecho } of itens) {
    const idDaNota = id.split("#", 1)[0]!;
    if (nota === null || notas.has(idDaNota)) continue;
    notas.set(idDaNota, { id: idDaNota, titulo: nomeDoArquivo(nota), trecho });
  }
  return [...notas.values()];
}

export async function buscarNoTexto(texto: string): Promise<AchadaNoTexto[]> {
  const q = new URLSearchParams({ q: texto, tipos: "trecho", limite: String(LIMITE_TRECHOS), prefixo: "1" });
  const pagina = (await requisitar(`/api/buscar?${q}`, { silenciosa: true })) as { itens: ItemDaBusca[] };
  return juntarPorNota(pagina.itens);
}

/** Busca no texto das notas enquanto a pessoa digita; resposta de um texto que já mudou é ignorada. */
export function useBuscaNoTexto(busca: string, buscar: BuscarNoTexto | undefined): EstadoDaBusca {
  const texto = busca.trim();
  const [resposta, setResposta] = useState<{ texto: string; estado: EstadoDaBusca }>({ texto: "", estado: PARADA });
  const ligada = buscar !== undefined && texto.length >= MINIMO_LETRAS;
  useEffect(() => {
    if (buscar === undefined || !ligada) return;
    let vivo = true;
    const espera = window.setTimeout(() => {
      buscar(texto)
        .then((achadas) => vivo && setResposta({ texto, estado: { tipo: "pronta", achadas } }))
        .catch((e: unknown) => vivo && setResposta({ texto, estado: { tipo: "erro", mensagem: mensagemDeErro(e) } }));
    }, ESPERA_MS);
    return () => {
      vivo = false;
      window.clearTimeout(espera);
    };
  }, [buscar, ligada, texto]);
  if (!ligada) return PARADA;
  return resposta.texto === texto ? resposta.estado : BUSCANDO;
}
