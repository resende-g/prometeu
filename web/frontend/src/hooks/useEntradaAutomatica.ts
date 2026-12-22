import { useCallback, useEffect, useRef, useState } from "react";
import { requisitar } from "../api/cliente";
import { avisarNotaNova } from "../universo/estado";
import { mensagemDeErro } from "./useApi";

export interface EstadoEntrada {
  ligada: boolean;
  processando: string | null;
  /** Quantas viraram nota desde que o servidor subiu. */
  convertidas: number;
  recentes: { nome: string; nota: string }[];
  falhas: { nome: string; codigo: string }[];
  total_falhas: number;
}

export type AcaoEntrada = "ligar" | "desligar" | "tentar";

export interface EntradaAutomatica {
  estado: EstadoEntrada | null;
  erro: string | null;
  ocupada: boolean;
  agir: (acao: AcaoEntrada) => void;
}

const ROTA = "/api/entrada-automatica";
const INTERVALO_MS = 5000;

/**
 * Ingestão automática de `prometeu/_entrada/`. Com ela ligada, pergunta ao servidor a cada 5 s;
 * nota nova atualiza o cosmos mesmo com o painel fechado, por isso mora no App.
 */
export function useEntradaAutomatica(): EntradaAutomatica {
  const [estado, setEstado] = useState<EstadoEntrada | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupada, setOcupada] = useState(false);
  const convertidas = useRef<number | null>(null);

  const receber = useCallback((dados: unknown) => {
    const novo = dados as EstadoEntrada;
    if (convertidas.current !== null && novo.convertidas > convertidas.current) avisarNotaNova();
    convertidas.current = novo.convertidas;
    setEstado(novo);
    setErro(null);
  }, []);

  useEffect(() => {
    requisitar(ROTA)
      .then(receber)
      .catch((e: unknown) => setErro(mensagemDeErro(e)));
  }, [receber]);

  const ligada = estado?.ligada ?? false;
  useEffect(() => {
    if (!ligada) return;
    const relogio = window.setInterval(() => {
      // Uma consulta perdida não vira aviso: a próxima vem em 5 s.
      requisitar(ROTA).then(receber, () => undefined);
    }, INTERVALO_MS);
    return () => window.clearInterval(relogio);
  }, [ligada, receber]);

  const agir = useCallback(
    (acao: AcaoEntrada) => {
      setOcupada(true);
      requisitar(`${ROTA}/${acao}`, { metodo: "POST", corpo: "", cabecalhos: { "Content-Type": "text/plain" } })
        .then(receber)
        .catch((e: unknown) => setErro(mensagemDeErro(e)))
        .finally(() => setOcupada(false));
    },
    [receber],
  );

  return { estado, erro, ocupada, agir };
}
