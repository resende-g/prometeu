import {
  Check,
  Eye,
  EyeOff,
  Expand,
  FilePlus,
  Filter,
  Layers,
  Link,
  LoaderCircle,
  LockKeyhole,
  Search,
  Settings,
  TriangleAlert,
  type LucideIcon,
  type LucideProps,
} from "lucide-react";

// Mapa de uso -> ícone lucide-react (ISC), conforme docs/design/grafo-mcp.md.
// Nenhum ativo do kit Figma é usado: só o pacote aberto.
export const ICONES = {
  upload: FilePlus,
  conhecimento: Layers,
  "conectar-ia": Link,
  configuracoes: Settings,
  termos: LockKeyhole,
  buscar: Search,
  filtrar: Filter,
  mostrar: Eye,
  ocultar: EyeOff,
  expandir: Expand,
  erro: TriangleAlert,
  carregando: LoaderCircle,
  confirmar: Check,
} satisfies Record<string, LucideIcon>;

export type NomeIcone = keyof typeof ICONES;

export interface IconeProps extends Omit<LucideProps, "ref"> {
  nome: NomeIcone;
}

// Decorativo por padrão: o texto ao lado é que dá o nome à ação.
export function Icone({ nome, ...resto }: IconeProps) {
  const Componente = ICONES[nome];
  return <Componente aria-hidden="true" focusable="false" {...resto} />;
}
