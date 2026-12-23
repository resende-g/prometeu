import { useEffect, useMemo, useRef, useState } from "react";
import { caixaDeTodos } from "../desenho/cena";
import { lerCena } from "../desenho/formato";
import { enquadrar, pintarCena } from "../desenho/traco";

const ALTURA_MAXIMA = 720;
const MARGEM = 24;

/** O canvas de uma nota, só para ver, no lugar do bloco `excalidraw`. */
export function DesenhoDaNota({ json }: { json: string }) {
  const cena = useMemo(() => lerCena(json), [json]);
  const tela = useRef<HTMLCanvasElement>(null);
  const caixa = useRef<HTMLDivElement>(null);
  const [largura, setLargura] = useState(0);

  useEffect(() => {
    const alvo = caixa.current;
    if (alvo === null) return;
    const medir = () => setLargura(alvo.clientWidth);
    medir();
    if (typeof ResizeObserver === "undefined") return;
    const olho = new ResizeObserver(medir);
    olho.observe(alvo);
    return () => olho.disconnect();
  }, []);

  const limites = cena === null ? null : caixaDeTodos(cena.elementos);
  const escala = limites === null ? 1 : Math.min(1, (largura - MARGEM * 2) / Math.max(1, limites.w));
  const altura = limites === null ? 0 : Math.min(ALTURA_MAXIMA, Math.max(80, limites.h * escala + MARGEM * 2));

  useEffect(() => {
    const c = tela.current;
    if (c === null || cena === null || largura === 0) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = c.getContext("2d");
    } catch {
      /* sem canvas: a descrição em texto continua valendo */
    }
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(largura * dpr);
    c.height = Math.round(altura * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    pintarCena(ctx, cena.elementos, enquadrar(cena.elementos, largura, altura, MARGEM), largura, altura);
  }, [cena, largura, altura]);

  if (cena === null) return <p className="aviso">O desenho desta nota está danificado e não pôde ser mostrado.</p>;
  if (cena.elementos.length === 0) return <p className="aviso">Canvas vazio.</p>;
  const n = cena.elementos.length;
  return (
    <div ref={caixa} className="desenho-da-nota">
      <canvas
        ref={tela}
        role="img"
        aria-label={`Desenho com ${n} ${n === 1 ? "elemento" : "elementos"}`}
        style={{ width: "100%", height: altura }}
      />
    </div>
  );
}
