import { createElement, type SVGProps } from "react";
import { ICONES_KIT, type NomeIconeKit } from "./iconesKit";
import { ICONES_PROPRIOS } from "./iconesProprios";

// Ícones da folha fornecida pelo Gabriel (docs/brand/fonte/icones.svg), traço de 1,5 px em
// currentColor. Os nomes de uso abaixo são os da interface; cada um aponta para um desenho.
export const ICONES = {
  upload: "upload",
  conhecimento: "camadas",
  "conectar-ia": "link",
  acetes: "baixar",
  configuracoes: "configuracoes",
  termos: "cadeado",
  buscar: "buscar",
  filtrar: "filtrar",
  mostrar: "mostrar",
  ocultar: "ocultar",
  expandir: "expandir",
  erro: "erro",
  carregando: "carregando",
  confirmar: "confirmar",
  fechar: "fechar",
  ajustes: "ajustes",
  documento: "documento",
  info: "info",
  menu: "menu",
  "chevron-baixo": "chevron-baixo",
  atualizar: "atualizar",
  voltar: "chevron-esquerda",
  avancar: "chevron-direita",
  mais: "mais",
  menos: "menos",
  ligar: "link",
  copiar: "copiar",
  salvar: "ok-caixa",
  sair: "sair",
} satisfies Record<string, NomeIconeKit>;

type NomeProprio = keyof typeof ICONES_PROPRIOS;
export type NomeIcone = keyof typeof ICONES | NomeProprio;

const proprio = (nome: NomeIcone): nome is NomeProprio => nome in ICONES_PROPRIOS;

export interface IconeProps extends Omit<SVGProps<SVGSVGElement>, "ref"> {
  nome: NomeIcone;
  size?: number | string;
}

// Decorativo por padrão: o texto ao lado (ou o aria-label do botão) é que dá o nome à ação.
export function Icone({ nome, size = 24, ...resto }: IconeProps) {
  const desenho = proprio(nome) ? ICONES_PROPRIOS[nome] : ICONES_KIT[ICONES[nome]];
  return (
    <svg
      width={size}
      height={size}
      viewBox={`${desenho.x} ${desenho.y} 24 24`}
      fill="none"
      aria-hidden="true"
      focusable="false"
      data-icone={nome}
      {...resto}
    >
      {desenho.formas.map(([tag, props], i) => createElement(tag, { key: i, ...props }))}
    </svg>
  );
}
