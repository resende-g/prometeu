// O cosmos do site: o laço de desenho em volta do código do aplicativo (web/frontend/src/universo).
//
// Aqui só há o que é da página: quando desenhar, quando parar e qual estrela está em foco. A
// geometria, as órbitas, a esfera de Dyson e o cérebro vêm do aplicativo, importados.

import { ROTULO_TIPO } from "../../web/frontend/src/grafo/modelo";
import type { RespostaGrafo } from "../../web/frontend/src/grafo/tipos";
import {
  type Cena,
  type Estrela,
  type Geometria,
  type Projecao,
  estrelaEm,
  maisLigadas,
  montarCena,
} from "../../web/frontend/src/universo/cena";
import {
  pintarFundo,
  pintarQuadro,
  pintarQuadroNeural,
} from "../../web/frontend/src/universo/desenho";
import {
  type Ponto3,
  gerarCerebro,
  geometriaNeural,
  posicoesNeurais,
} from "../../web/frontend/src/universo/neural";
import exemplo from "./ceu-exemplo.json";

export type Vista = "universo" | "neural";

/** Notas fictícias, tiradas do aplicativo por exemplo/capturar.mjs. */
export const CEU_DE_EXEMPLO = exemplo as unknown as RespostaGrafo;

const cena: Cena = montarCena(CEU_DE_EXEMPLO, "tipo");
/** Instante em que o céu abre (e fica, com movimento reduzido): os anéis já entreabertos. */
const TEMPO_INICIAL = 9;
const NADA: ReadonlySet<string> = new Set();

// O cérebro só é calculado se alguém pedir a vista.
let cerebro: { poeira: readonly Ponto3[]; neurais: ReadonlyMap<string, Ponto3> } | null = null;
const obterCerebro = () => (cerebro ??= { poeira: gerarCerebro(), neurais: posicoesNeurais(cena) });

/** Texto do cartão da estrela em foco: tipo e número de ligações. */
export function resumoDaEstrela(estrela: Estrela): string {
  const n = (cena.vizinhos.get(estrela.id) ?? []).length;
  return `${ROTULO_TIPO[estrela.tipo]}, ${n} ${n === 1 ? "ligação" : "ligações"}`;
}

export interface Opcoes {
  enquadrar: (largura: number, altura: number) => Geometria;
  /** Nomes das órbitas e das notas mais ligadas. */
  nomes: boolean;
  /** Quanto apagar a nebulosa (0 a 1), para o núcleo ser o único ponto aceso. */
  penumbra?: number;
  /** Onde ouvir o mouse, se o canvas fica embaixo do texto. */
  alvoDoMouse?: HTMLElement;
  aoFocar?: (estrela: Estrela | null, onde: Projecao | null) => void;
}

export interface Cosmos {
  mudarVista: (vista: Vista) => void;
  mover: (sim: boolean) => void;
}

export function montarCosmos(canvas: HTMLCanvasElement, opcoes: Opcoes): Cosmos | null {
  const ctx = canvas.getContext("2d");
  if (ctx === null) return null;
  let largura = 0;
  let altura = 0;
  let fundo: HTMLCanvasElement | null = null;
  let rotulos: ReadonlySet<string> = NADA;
  let vista: Vista = "universo";
  let tempo = TEMPO_INICIAL;
  let antes = 0;
  let quadro = 0;
  let movendo = false;
  let visivel = false;
  let ativo: string | null = null;
  let posicoes = new Map<string, Projecao>();

  const medir = () => {
    const caixa = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    largura = Math.max(1, caixa.width);
    altura = Math.max(1, caixa.height);
    canvas.width = Math.round(largura * dpr);
    canvas.height = Math.round(altura * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    fundo = document.createElement("canvas");
    fundo.width = canvas.width;
    fundo.height = canvas.height;
    const f = fundo.getContext("2d");
    if (f === null) fundo = null;
    else {
      f.setTransform(dpr, 0, 0, dpr, 0, 0);
      pintarFundo(f, largura, altura);
      f.fillStyle = `rgba(0,0,0,${opcoes.penumbra ?? 0})`;
      f.fillRect(0, 0, largura, altura);
    }
    // Na tela estreita, menos nomes: os outros aparecem ao tocar na estrela.
    rotulos = opcoes.nomes
      ? new Set(maisLigadas(cena, largura < 600 ? 3 : 9).map((e) => e.id))
      : NADA;
  };

  const pintar = () => {
    const comum = {
      cena,
      tempo,
      ativo,
      selecionado: null,
      destaque: NADA,
      rotulos,
      nomesOrbitas: opcoes.nomes,
    };
    posicoes =
      vista === "neural"
        ? pintarQuadroNeural(ctx, largura, altura, {
            ...comum,
            ...obterCerebro(),
            g: geometriaNeural(largura, altura),
          })
        : pintarQuadro(ctx, fundo, largura, altura, {
            ...comum,
            g: opcoes.enquadrar(largura, altura),
          });
    const estrela = ativo === null ? undefined : cena.porId.get(ativo);
    const onde = ativo === null ? undefined : posicoes.get(ativo);
    opcoes.aoFocar?.(estrela ?? null, onde ?? null);
  };

  const andar = (agora: number) => {
    // Depois de uma pausa o céu continua de onde parou, sem salto.
    tempo += Math.min(agora - antes, 100) / 1000;
    antes = agora;
    pintar();
    quadro = requestAnimationFrame(andar);
  };

  const acertarLaco = () => {
    cancelAnimationFrame(quadro);
    quadro = 0;
    if (!visivel) return;
    if (movendo) {
      antes = performance.now();
      quadro = requestAnimationFrame(andar);
    } else pintar();
  };

  const redesenharParado = () => {
    if (quadro === 0 && visivel) pintar();
  };

  new ResizeObserver(() => {
    medir();
    redesenharParado();
  }).observe(canvas);
  // Fora da tela, nada é desenhado; com a aba escondida o navegador já para o laço.
  new IntersectionObserver(([entrada]) => {
    visivel = entrada?.isIntersecting ?? false;
    acertarLaco();
  }).observe(canvas);

  const alvo = opcoes.alvoDoMouse ?? canvas;
  const focar = (id: string | null) => {
    if (id === ativo) return;
    ativo = id;
    redesenharParado();
  };
  const apontar = (e: PointerEvent) => {
    const caixa = canvas.getBoundingClientRect();
    const alcance = e.pointerType === "touch" ? 24 : 14;
    focar(estrelaEm(posicoes, e.clientX - caixa.left, e.clientY - caixa.top, alcance));
  };
  alvo.addEventListener("pointermove", apontar);
  alvo.addEventListener("pointerdown", apontar);
  alvo.addEventListener("pointerleave", (e) => {
    // No toque o dedo sempre sai: a estrela tocada continua em foco.
    if (e.pointerType !== "touch") focar(null);
  });

  medir();
  return {
    mudarVista: (nova) => {
      vista = nova;
      ativo = null;
      redesenharParado();
    },
    mover: (sim) => {
      movendo = sim;
      acertarLaco();
    },
  };
}
