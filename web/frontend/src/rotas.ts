export type IdRota =
  | "inicio"
  | "conhecimento"
  | "upload"
  | "conectar-ia"
  | "configuracoes"
  | "termos"
  | "erro-auth";

export interface Rota {
  caminho: string;
  rotulo: string;
  /** Aparece na navegação principal. */
  menu: boolean;
}

export const ROTAS: Record<IdRota, Rota> = {
  inicio: { caminho: "/", rotulo: "Início", menu: true },
  conhecimento: { caminho: "/conhecimento", rotulo: "Conhecimento", menu: true },
  upload: { caminho: "/upload", rotulo: "Enviar documento", menu: true },
  "conectar-ia": { caminho: "/conectar-ia", rotulo: "Conectar com IA", menu: true },
  configuracoes: { caminho: "/configuracoes", rotulo: "Configurações", menu: true },
  termos: { caminho: "/termos", rotulo: "Termos", menu: true },
  "erro-auth": { caminho: "/erro-auth", rotulo: "Erro de acesso", menu: false },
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
