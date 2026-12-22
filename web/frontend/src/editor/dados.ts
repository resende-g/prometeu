// O que o editor troca com o servidor (/api/editor).

import { requisitar } from "../api/cliente";

export interface Propriedade {
  nome: string;
  valor: string;
}

export interface Cabecalho {
  titulo: string;
  pasta: string;
  tags: readonly string[];
  propriedades: readonly Propriedade[];
}

export interface NotaAberta extends Cabecalho {
  caminho: string;
  versao: string;
  /** Chaves do cabeçalho que o editor não sabe mudar e guarda como estão. */
  mantidas: readonly string[];
  canvas: boolean;
  texto: string;
}

export interface NotaSalva {
  caminho: string;
  versao: string;
  titulo: string;
  pasta: string;
  links_atualizados: number;
}

export interface NotaLigavel {
  /** O que se escreve em `[[...]]`. */
  alvo: string;
  titulo: string;
  pasta: string;
}

export async function abrirNota(caminho: string): Promise<NotaAberta> {
  return (await requisitar(`/api/editor?caminho=${encodeURIComponent(caminho)}`)) as NotaAberta;
}

export async function salvarNota(
  nota: Cabecalho & { caminho: string | null; versao: string; texto: string; canvas: boolean; forcar: boolean },
): Promise<NotaSalva> {
  return (await requisitar("/api/editor", {
    metodo: "POST",
    corpo: JSON.stringify(nota),
    cabecalhos: { "Content-Type": "application/json" },
    silenciosa: true, // a barra do editor já diz "Salvando…"
  })) as NotaSalva;
}

export async function listarPastas(): Promise<string[]> {
  return ((await requisitar("/api/editor/pastas", { silenciosa: true })) as { pastas: string[] }).pastas;
}

export async function buscarNotas(busca: string): Promise<NotaLigavel[]> {
  const rota = `/api/editor/ligar?q=${encodeURIComponent(busca)}`;
  return ((await requisitar(rota, { silenciosa: true })) as { notas: NotaLigavel[] }).notas;
}

/** O corpo da folha (texto ou canvas), visto por quem salva. */
export interface CorpoDaNota {
  obterTexto: () => string;
  /** Primeira linha com texto, para dar nome a uma nota sem título. */
  obterInicio: () => string;
  vazio: () => boolean;
  ligar: (alvo: string, titulo: string) => void;
}

const TAG = /^(?=.*[\p{L}_/-])[\p{L}\p{N}_/-]{1,60}$/u;

/** O que foi digitado vira tag: sem `#`, espaço vira hífen; `null` se não der. */
export function normalizarTag(digitado: string): string | null {
  const tag = digitado.trim().replace(/^#+/u, "").replace(/\s+/gu, "-").normalize("NFC");
  return TAG.test(tag) && /\p{L}/u.test(tag) ? tag : null;
}

/** Nome de arquivo provável a partir do começo da nota. */
export function tituloDoTexto(texto: string): string {
  const limpo = texto
    .replace(/[\\/:*?"<>|#^[\]]/gu, " ")
    .replace(/\s+/gu, " ")
    .replace(/^[.\s]+/u, "")
    .trim();
  return limpo.length <= 60 ? limpo : limpo.slice(0, 60).replace(/\s+\S*$/u, "");
}
