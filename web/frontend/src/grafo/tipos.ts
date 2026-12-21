// Formato de /api/grafo (Subgrafo de ConsultasGrafo, I6). Os nomes seguem o JSON do servidor.

export type TipoNo =
  | "documento"
  | "secao"
  | "trecho"
  | "norma"
  | "julgado"
  | "orgao"
  | "obra"
  | "pessoa"
  | "tag"
  | "url";

export type TipoAresta =
  | "contem"
  | "cita"
  | "parte_de"
  | "linka"
  | "menciona"
  | "autor_de"
  | "marcado_com"
  | "julgado_por"
  | "emitida_por"
  | "exemplar_de";

export interface NoGrafo {
  id: string;
  tipo: TipoNo;
  titulo: string;
  distancia: number;
  grau: number;
  peso: number;
  /** Tags do documento; opcional porque o contrato mínimo da API não as exige. */
  tags?: readonly string[];
  /** Pasta da nota no vault (POSIX, "" = raiz); null/ausente para entidade sem arquivo. */
  pasta?: string | null;
}

export interface ArestaGrafo {
  origem: string;
  destino: string;
  tipo: TipoAresta;
  ocorrencias: number;
  intensidade: number;
}

export interface RespostaGrafo {
  centro: string | null;
  nos: readonly NoGrafo[];
  arestas: readonly ArestaGrafo[];
  truncado: boolean;
  total_nos: number;
  total_arestas: number;
  geracao: number;
  limite_aplicado: number;
}

export interface Filtros {
  /** Tipos de nó ocultos. Vazio = todos visíveis. */
  tiposOcultos: ReadonlySet<TipoNo>;
  tag: string | null;
  busca: string;
}

export const FILTROS_VAZIOS: Filtros = {
  tiposOcultos: new Set(),
  tag: null,
  busca: "",
};

// Formato de /api/mapa (MapaVault de ConsultasGrafo, gate J).
export interface MapaVault {
  pastas: readonly { pasta: string; notas: number }[];
  total_pastas: number;
  documentos: readonly {
    id: string;
    titulo: string;
    caminho: string | null;
    grau: number;
    peso: number;
  }[];
  entidades: Readonly<Record<string, readonly { id: string; titulo: string; documentos: number }[]>>;
  tags: readonly { id: string; tag: string; documentos: number }[];
  nos_por_tipo: Readonly<Record<string, number>>;
  arquivos: number;
  geracao: number;
}
