export type IdRota =
  | "inicio"
  | "conhecimento"
  | "upload"
  | "acetes"
  | "conectar-ia"
  | "configuracoes"
  | "termos"
  | "erro-auth";

export interface Rota {
  caminho: string;
  /** Nome no menu e título da página. */
  rotulo: string;
}

export const ROTAS: Record<IdRota, Rota> = {
  inicio: { caminho: "/", rotulo: "Universo" },
  conhecimento: { caminho: "/conhecimento", rotulo: "Grafo detalhado" },
  upload: { caminho: "/upload", rotulo: "Enviar documentos" },
  acetes: { caminho: "/acetes", rotulo: "Acetes" },
  "conectar-ia": { caminho: "/conectar-ia", rotulo: "Conectar com IA" },
  configuracoes: { caminho: "/configuracoes", rotulo: "Configurações" },
  termos: { caminho: "/termos", rotulo: "Termos e privacidade" },
  "erro-auth": { caminho: "/erro-auth", rotulo: "Erro de acesso" },
};

export const EVENTO_ROTA = "prometeu:rota";

/** Caminho desconhecido cai no início: o roteador nunca quebra. */
export function resolverRota(caminho: string): IdRota {
  for (const [id, r] of Object.entries(ROTAS) as [IdRota, Rota][]) {
    if (r.caminho === caminho) return id;
  }
  return "inicio";
}

/** Navegação SPA: pushState + evento; a página nunca recarrega. */
export function navegar(id: IdRota, janela: Window = window): void {
  janela.history.pushState({}, "", ROTAS[id].caminho);
  janela.dispatchEvent(new Event(EVENTO_ROTA));
}
