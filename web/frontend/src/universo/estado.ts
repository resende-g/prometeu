// Ajustes do céu compartilhados entre o cosmos e os painéis da dock (gate J).
// Um armazém mínimo para useSyncExternalStore, salvo no localStorage do navegador.

import { useSyncExternalStore } from "react";
import type { TipoNo } from "../grafo/tipos";
import type { Agrupamento } from "./cena";

export type Passeio = "desligado" | "1" | "5";
export type Vista = "universo" | "neural" | "arvore";

/** Ordem em que o ícone da dock passa pelas vistas. */
export const VISTAS: readonly Vista[] = ["universo", "neural", "arvore"];

export function vistaSeguinte(vista: Vista): Vista {
  return VISTAS[(VISTAS.indexOf(vista) + 1) % VISTAS.length] ?? "universo";
}

export interface AjustesCeu {
  vista: Vista;
  agrupamento: Agrupamento;
  nomesOrbitas: boolean;
  nomesEstrelas: boolean;
  girar: boolean;
  passeio: Passeio;
  /** Tipos de nota escondidos no cosmos (painel Filtrar). */
  tiposOcultos: readonly TipoNo[];
}

export const AJUSTES_PADRAO: AjustesCeu = {
  vista: "universo",
  agrupamento: "tipo",
  nomesOrbitas: true,
  nomesEstrelas: true,
  girar: true,
  passeio: "desligado",
  tiposOcultos: [],
};

const CHAVE = "prometeu.ceu";
const TIPOS = new Set<string>([
  "documento", "secao", "trecho", "norma", "julgado", "orgao", "obra", "pessoa", "tag", "url",
]);

export function lerAjustes(armazenamento: Pick<Storage, "getItem"> | null): AjustesCeu {
  try {
    const bruto = armazenamento?.getItem(CHAVE);
    if (!bruto) return AJUSTES_PADRAO;
    const dados = JSON.parse(bruto) as Partial<Record<keyof AjustesCeu, unknown>>;
    return {
      vista: VISTAS.find((v) => v === dados.vista) ?? "universo",
      agrupamento: dados.agrupamento === "pasta" ? "pasta" : "tipo",
      nomesOrbitas: dados.nomesOrbitas !== false,
      nomesEstrelas: dados.nomesEstrelas !== false,
      girar: dados.girar !== false,
      passeio: dados.passeio === "1" || dados.passeio === "5" ? dados.passeio : "desligado",
      tiposOcultos: Array.isArray(dados.tiposOcultos)
        ? (dados.tiposOcultos.filter((t) => typeof t === "string" && TIPOS.has(t)) as TipoNo[])
        : [],
    };
  } catch {
    return AJUSTES_PADRAO;
  }
}

function armazenamento(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

let atual: AjustesCeu | null = null;
const ouvintes = new Set<() => void>();

export function obterAjustes(): AjustesCeu {
  atual ??= lerAjustes(armazenamento());
  return atual;
}

export function mudarAjustes(parcial: Partial<AjustesCeu>): void {
  atual = { ...obterAjustes(), ...parcial };
  try {
    armazenamento()?.setItem(CHAVE, JSON.stringify(atual));
  } catch {
    /* sem armazenamento: vale só nesta sessão */
  }
  for (const ouvir of ouvintes) ouvir();
}

/** Só para testes: volta ao que está salvo (ou ao padrão). */
export function reiniciarAjustes(): void {
  atual = null;
  for (const ouvir of ouvintes) ouvir();
}

function assinar(ouvir: () => void): () => void {
  ouvintes.add(ouvir);
  return () => ouvintes.delete(ouvir);
}

export function useAjustes(): AjustesCeu {
  return useSyncExternalStore(assinar, obterAjustes, obterAjustes);
}

// --- avisos entre partes da tela ---------------------------------------------------------------

/** Disparado quando um documento novo entra no vault: o cosmos busca o grafo de novo. */
export const EVENTO_ATUALIZAR = "prometeu:atualizar";

export function avisarAtualizacao(janela: Window = window): void {
  janela.dispatchEvent(new Event(EVENTO_ATUALIZAR));
}

// A observação do vault só indexa um arquivo parado há duas varreduras de 2 s.
const ESPERA_INDICE_MS = 6000;

/** Nota nova no vault: atualiza o cosmos já e de novo quando o índice a tiver alcançado. */
export function avisarNotaNova(janela: Window = window): void {
  avisarAtualizacao(janela);
  janela.setTimeout(() => avisarAtualizacao(janela), ESPERA_INDICE_MS);
}
