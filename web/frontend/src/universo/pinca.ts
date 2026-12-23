// Dois dedos na tela: quanto a distância entre eles mudou e para onde o meio andou.

export interface Dedo {
  x: number;
  y: number;
}

export interface PassoDaPinca {
  /** > 1 afasta os dedos (aproxima a imagem). */
  fator: number;
  /** Meio entre os dedos, na mesma medida dos pontos recebidos. */
  x: number;
  y: number;
  dx: number;
  dy: number;
}

/** Abaixo disto os dedos estão colados: a razão entre distâncias tão pequenas daria saltos. */
const DISTANCIA_MINIMA_PX = 16;

/**
 * Acompanha os dedos por `pointerId`. Com menos de dois não há pinça, e quem chama segue com o
 * gesto de um dedo; um terceiro dedo é ignorado.
 */
export class Pinca {
  private readonly dedos = new Map<number, Dedo>();

  get ativa(): boolean {
    return this.dedos.size >= 2;
  }

  /** `true` se este dedo começou (ou faz parte de) uma pinça. */
  descer(id: number, dedo: Dedo): boolean {
    if (this.dedos.size < 2 || this.dedos.has(id)) this.dedos.set(id, dedo);
    return this.ativa;
  }

  mover(id: number, dedo: Dedo): PassoDaPinca | null {
    if (!this.dedos.has(id)) return null;
    const antes = this.medir();
    this.dedos.set(id, dedo);
    const depois = this.medir();
    if (antes === null || depois === null) return null;
    return {
      fator: Math.max(depois.distancia, DISTANCIA_MINIMA_PX) / Math.max(antes.distancia, DISTANCIA_MINIMA_PX),
      x: depois.x,
      y: depois.y,
      dx: depois.x - antes.x,
      dy: depois.y - antes.y,
    };
  }

  /** `true` se o dedo que saiu era de uma pinça: soltar não pode valer como toque. */
  soltar(id: number): boolean {
    const era = this.ativa;
    return this.dedos.delete(id) && era;
  }

  private medir(): { distancia: number; x: number; y: number } | null {
    const [a, b] = [...this.dedos.values()];
    if (a === undefined || b === undefined) return null;
    return { distancia: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  }
}
