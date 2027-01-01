import { useCallback, useEffect, useRef, useState } from "react";
import { acionar, requisitar } from "../api/cliente";
import { avisarNotaNova } from "../universo/estado";
import { mensagemDeErro } from "./useApi";

export interface Coleta {
  id: number;
  /** Nome do bot que coletou; é também o nome da pasta das notas. */
  rota: string;
  fonte: string | null;
  criada_em: string | null;
  registros: number;
  /** Documentos que o Acetes ainda vai baixar. */
  por_baixar: number;
  coletando: boolean;
  recebida: { em: string; registros: number } | null;
}

export interface Contagem {
  lidos: number;
  criadas: number;
  existentes: number;
  completadas: number;
  invalidos: number;
  falhas: number;
}

export interface Recebimento extends Contagem {
  nome: string;
  total: number;
  vez: number;
  vezes: number;
}

export interface Resultado extends Contagem {
  nome: string | null;
  pasta: string;
  problema: string | null;
  interrompido: boolean;
  ha_mais: boolean;
}

export interface EstadoAcetes {
  conectado: boolean;
  /** Por que a lista não veio (o Acetes está fechado, por exemplo). */
  problema: string | null;
  versao: string | null;
  coletas: Coleta[];
  recebendo: Recebimento | null;
  ultimo: Resultado | null;
}

export type AcaoAcetes = "conectar" | "desconectar" | "parar" | "receber/todas" | `receber/${number}`;

export interface Acetes {
  estado: EstadoAcetes | null;
  erro: string | null;
  ocupado: boolean;
  carregar: () => void;
  agir: (acao: AcaoAcetes) => void;
  enviar: (arquivo: File) => void;
}

const ROTA = "/api/acetes";
const INTERVALO_MS = 1000;

/**
 * Ponte com o Acetes. Mora no App porque o recebimento segue em qualquer tela: quando ele termina,
 * o cosmos busca as notas novas. Nada é pedido ao servidor antes de a página Acetes abrir.
 */
export function useAcetes(): Acetes {
  const [estado, setEstado] = useState<EstadoAcetes | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const esperandoNotas = useRef(false);

  const guardar = useCallback((dados: unknown) => {
    const novo = dados as EstadoAcetes;
    if (novo.recebendo !== null) esperandoNotas.current = true;
    else if (esperandoNotas.current) {
      esperandoNotas.current = false;
      if (novo.ultimo !== null && novo.ultimo.criadas + novo.ultimo.completadas > 0) avisarNotaNova();
    }
    // Durante o recebimento o servidor não consulta o Acetes: a lista de antes continua na tela.
    setEstado((antes) =>
      novo.recebendo !== null && antes !== null ? { ...novo, versao: antes.versao, coletas: antes.coletas } : novo,
    );
    setErro(null);
  }, []);

  const pedir = useCallback(
    (pedido: Promise<unknown>) => {
      setOcupado(true);
      pedido
        .then(guardar)
        .catch((e: unknown) => setErro(mensagemDeErro(e)))
        .finally(() => setOcupado(false));
    },
    [guardar],
  );

  const carregar = useCallback(() => pedir(requisitar(ROTA)), [pedir]);

  const agir = useCallback(
    (acao: AcaoAcetes) => {
      if (acao.startsWith("receber/")) esperandoNotas.current = true;
      pedir(acionar(`${ROTA}/${acao}`));
    },
    [pedir],
  );

  const enviar = useCallback(
    (arquivo: File) => {
      esperandoNotas.current = true;
      pedir(
        requisitar(`${ROTA}/arquivo`, {
          metodo: "POST",
          corpo: arquivo,
          cabecalhos: {
            "Content-Type": "application/octet-stream",
            "X-Prometeu-Nome": encodeURIComponent(arquivo.name),
          },
        }),
      );
    },
    [pedir],
  );

  const recebendo = estado?.recebendo != null;
  useEffect(() => {
    if (!recebendo) return;
    const relogio = window.setInterval(() => {
      // Uma consulta perdida não vira aviso: a próxima vem em 1 s.
      requisitar(ROTA, { silenciosa: true }).then(guardar, () => undefined);
    }, INTERVALO_MS);
    return () => window.clearInterval(relogio);
  }, [recebendo, guardar]);

  return { estado, erro, ocupado, carregar, agir, enviar };
}
