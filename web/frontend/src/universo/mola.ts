// Arrastar e soltar com mola: a nota segue o mouse e, ao soltar, volta ao lugar (gate J).
// Física pura, sem DOM, para o canvas usar a cada quadro e os testes conferirem.

export interface Deslocamento {
  dx: number;
  dy: number;
  vx: number;
  vy: number;
}

/** Rigidez e amortecimento: volta em ~0,6 s, com uma oscilação pequena. */
export const RIGIDEZ = 120;
export const AMORTECIMENTO = 14;
const PARADO = 0.05;

/** Um passo da mola (integração semi-implícita, estável com quadros de até 50 ms). */
export function passoDaMola(d: Deslocamento, dt: number): Deslocamento {
  const passo = Math.min(Math.max(dt, 0), 0.05);
  const vx = d.vx + (-RIGIDEZ * d.dx - AMORTECIMENTO * d.vx) * passo;
  const vy = d.vy + (-RIGIDEZ * d.dy - AMORTECIMENTO * d.vy) * passo;
  return { dx: d.dx + vx * passo, dy: d.dy + vy * passo, vx, vy };
}

export function parado(d: Deslocamento): boolean {
  return Math.hypot(d.dx, d.dy) < PARADO && Math.hypot(d.vx, d.vy) < PARADO * 10;
}

/** Avança todas as molas soltas (a nota segurada fica onde o mouse está) e tira as paradas. */
export function avancarMolas(
  molas: Map<string, Deslocamento>,
  segurada: string | null,
  dt: number,
): void {
  for (const [id, d] of molas) {
    if (id === segurada) continue;
    const proximo = passoDaMola(d, dt);
    if (parado(proximo)) molas.delete(id);
    else molas.set(id, proximo);
  }
}
