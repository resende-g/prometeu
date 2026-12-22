import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { MapaVault, RespostaGrafo } from "../grafo/tipos";
import { ROTULO_TIPO } from "../grafo/modelo";
import {
  type Projecao,
  buscarEstrelas,
  estrelaEm,
  geometria,
  maisLigadas,
  montarCena,
} from "../universo/cena";
import { pintarFundo, pintarQuadro, pintarQuadroNeural } from "../universo/desenho";
import { useAjustes } from "../universo/estado";
import { avancarMolas, type Deslocamento } from "../universo/mola";
import { gerarCerebro, geometriaNeural, posicoesNeurais } from "../universo/neural";
import { Icone } from "./Icone";
import { LeitorNota, type NotaLida } from "./LeitorNota";

const ROTULOS_FIXOS = 10;
const PASSO_PASSEIO_MS = 6000;
/** Abaixo disto, soltar o mouse conta como clique (seleciona); acima, foi um arrasto. */
const LIMIAR_ARRASTO_PX = 4;
const POEIRA_DO_CEREBRO = gerarCerebro();

function movimentoReduzido(): boolean {
  return typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** jsdom não desenha: lá o céu é só a parte acessível (lista, busca, painéis). */
function contextoPadrao(canvas: HTMLCanvasElement): CanvasRenderingContext2D | null {
  if (/jsdom/i.test(navigator.userAgent)) return null;
  return canvas.getContext("2d");
}

interface Props {
  dados: RespostaGrafo;
  mapa?: MapaVault | null;
  /** O índice é observado (`--watch`): o céu está ao vivo. */
  aoVivo: boolean;
  lerNota?: (id: string) => Promise<NotaLida>;
  obterContexto?: (canvas: HTMLCanvasElement) => CanvasRenderingContext2D | null;
}

function formatarHora(d: Date): string {
  return d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function plural(n: number, um: string, varios: string): string {
  return `${n.toLocaleString("pt-BR")} ${n === 1 ? um : varios}`;
}

export function Universo({ dados, mapa, aoVivo, lerNota, obterContexto = contextoPadrao }: Props) {
  const ajustes = useAjustes();
  const [busca, setBusca] = useState("");
  const [hover, setHover] = useState<string | null>(null);
  const [passeioId, setPasseioId] = useState<string | null>(null);
  const [selecionado, setSelecionado] = useState<string | null>(null);
  const [arrastando, setArrastando] = useState(false);
  const [lendo, setLendo] = useState<string | null>(null);
  const [hora, setHora] = useState(() => formatarHora(new Date()));

  const cena = useMemo(() => montarCena(dados, ajustes.agrupamento), [dados, ajustes.agrupamento]);
  const achadas = useMemo(() => buscarEstrelas(cena, busca), [cena, busca]);
  const neurais = useMemo(() => posicoesNeurais(cena), [cena]);
  const ocultas = useMemo(() => {
    const tipos = new Set(ajustes.tiposOcultos);
    return new Set(cena.estrelas.filter((e) => tipos.has(e.tipo)).map((e) => e.id));
  }, [cena, ajustes.tiposOcultos]);
  const rotulos = useMemo(
    () => new Set(ajustes.nomesEstrelas ? maisLigadas(cena, ROTULOS_FIXOS).map((e) => e.id) : []),
    [cena, ajustes.nomesEstrelas],
  );
  const roteiro = useMemo(() => {
    const doMapa = (mapa?.documentos ?? []).map((d) => d.id).filter((id) => cena.porId.has(id));
    return doMapa.length > 0 ? doMapa : maisLigadas(cena, 12).map((e) => e.id);
  }, [mapa, cena]);

  const ativo = hover ?? passeioId;
  const canvas = useRef<HTMLCanvasElement>(null);
  const cartao = useRef<HTMLDivElement>(null);
  const busca$ = useRef<HTMLInputElement>(null);
  const posicoes = useRef<Map<string, Projecao>>(new Map());
  const ultimoToque = useRef(0);
  // Arrasto: a nota segurada segue o mouse; ao soltar, volta ao lugar com mola.
  const molas = useRef(new Map<string, Deslocamento>());
  const segurada = useRef<{ id: string; inicioX: number; inicioY: number; base: Projecao; moveu: boolean } | null>(null);
  const destaque = useMemo(() => new Set(achadas.map((e) => e.id)), [achadas]);
  const coberto = lendo !== null;
  const quadro = useRef({ ativo, selecionado, destaque, rotulos, ajustes, ocultas, coberto });
  // O laço de desenho lê o estado mais recente por ref, sem recriar o requestAnimationFrame.
  useEffect(() => {
    quadro.current = { ativo, selecionado, destaque, rotulos, ajustes, ocultas, coberto };
  }, [ativo, selecionado, destaque, rotulos, ajustes, ocultas, coberto]);

  const tocar = useCallback(() => {
    ultimoToque.current = Date.now();
    setPasseioId(null);
  }, []);

  const selecionar = useCallback((id: string | null) => {
    setSelecionado(id);
  }, []);
  const ligacoesDe = useCallback(
    (id: string) =>
      (cena.vizinhos.get(id) ?? []).flatMap((v) => {
        const e = cena.porId.get(v);
        return e === undefined ? [] : [{ id: v, titulo: e.titulo, tipo: ROTULO_TIPO[e.tipo] }];
      }),
    [cena],
  );

  // Relógio do céu.
  useEffect(() => {
    const t = window.setInterval(() => setHora(formatarHora(new Date())), 1000);
    return () => window.clearInterval(t);
  }, []);

  // "/" leva à busca, Esc limpa o foco.
  useEffect(() => {
    const aoTeclar = (e: globalThis.KeyboardEvent) => {
      const alvo = e.target as HTMLElement | null;
      const digitando = alvo !== null && /^(INPUT|TEXTAREA|SELECT)$/.test(alvo.tagName);
      if (e.key === "/" && !digitando) {
        e.preventDefault();
        busca$.current?.focus();
      } else if (e.key === "Escape") {
        setBusca("");
        selecionar(null);
      }
    };
    window.addEventListener("keydown", aoTeclar);
    return () => window.removeEventListener("keydown", aoTeclar);
  }, [selecionar]);

  // Passeio quando ninguém mexe: percorre os documentos centrais do mapa.
  useEffect(() => {
    if (ajustes.passeio === "desligado" || roteiro.length === 0) return;
    ultimoToque.current = Date.now();
    const espera = Number(ajustes.passeio) * 60_000;
    let i = 0;
    const t = window.setInterval(() => {
      if (Date.now() - ultimoToque.current < espera) return;
      setPasseioId(roteiro[i % roteiro.length] ?? null);
      i++;
    }, PASSO_PASSEIO_MS);
    return () => window.clearInterval(t);
  }, [ajustes.passeio, roteiro]);

  // Laço de desenho: um requestAnimationFrame só, lendo o estado por ref.
  useEffect(() => {
    const alvo = canvas.current;
    if (alvo === null) return;
    const ctx = obterContexto(alvo);
    if (ctx === null) return;
    const reduzido = movimentoReduzido();
    let largura = 0;
    let altura = 0;
    let fundo: HTMLCanvasElement | null = null;
    let tempo = 0;
    let antes = performance.now();
    let quadroId = 0;

    const medir = () => {
      const caixa = alvo.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      largura = Math.max(1, caixa.width);
      altura = Math.max(1, caixa.height);
      alvo.width = Math.round(largura * dpr);
      alvo.height = Math.round(altura * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      fundo = document.createElement("canvas");
      fundo.width = alvo.width;
      fundo.height = alvo.height;
      const f = fundo.getContext("2d");
      if (f === null) fundo = null;
      else {
        f.setTransform(dpr, 0, 0, dpr, 0, 0);
        pintarFundo(f, largura, altura);
      }
    };

    const pintar = (agora: number) => {
      const q = quadro.current;
      if (q.coberto) {
        // O leitor cobre a tela: o céu espera parado, sem gastar processador.
        antes = agora;
        quadroId = requestAnimationFrame(pintar);
        return;
      }
      const dt = Math.min(agora - antes, 100) / 1000;
      // Com uma nota segurada o céu para de girar, para ela não fugir do mouse.
      if (q.ajustes.girar && !reduzido && segurada.current === null) tempo += dt;
      antes = agora;
      avancarMolas(molas.current, segurada.current?.id ?? null, dt);
      const comum = {
        cena,
        tempo,
        ativo: q.ativo,
        selecionado: q.selecionado,
        destaque: q.destaque,
        rotulos: q.rotulos,
        nomesOrbitas: q.ajustes.nomesOrbitas,
        deslocamentos: molas.current,
        ocultas: q.ocultas,
      };
      posicoes.current =
        q.ajustes.vista === "neural"
          ? pintarQuadroNeural(ctx, largura, altura, {
              ...comum,
              g: geometriaNeural(largura, altura),
              poeira: POEIRA_DO_CEREBRO,
              neurais,
            })
          : pintarQuadro(ctx, fundo, largura, altura, { ...comum, g: geometria(largura, altura) });
      const p = q.ativo === null ? undefined : posicoes.current.get(q.ativo);
      if (cartao.current !== null) {
        cartao.current.style.transform =
          p === undefined ? "translate(-9999px, 0)" : `translate(${p.x + 14}px, ${p.y - 12}px)`;
      }
      quadroId = requestAnimationFrame(pintar);
    };

    medir();
    const observador =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => medir());
    observador?.observe(alvo);
    quadroId = requestAnimationFrame(pintar);
    return () => {
      cancelAnimationFrame(quadroId);
      observador?.disconnect();
    };
  }, [cena, neurais, obterContexto]);

  const ponto = (e: { clientX: number; clientY: number }) => {
    const caixa = canvas.current?.getBoundingClientRect();
    if (caixa === undefined) return null;
    return estrelaEm(posicoes.current, e.clientX - caixa.left, e.clientY - caixa.top, 12);
  };

  const emFoco = ativo === null ? undefined : cena.porId.get(ativo);
  const sel = selecionado === null ? undefined : cena.porId.get(selecionado);
  const vizinhosSel = selecionado === null ? [] : (cena.vizinhos.get(selecionado) ?? []);
  const vazio = dados.nos.length === 0;

  const aoTeclarBusca = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && achadas[0] !== undefined) {
      selecionar(achadas[0].id);
    }
  };

  return (
    <section className="universo" aria-labelledby="t-universo" onPointerDown={tocar}>
      <canvas
        ref={canvas}
        className="universo__ceu"
        role="img"
        aria-label={`${ajustes.vista === "neural" ? "Cérebro" : "Céu"} de conhecimento: ${plural(dados.nos.length, "estrela", "estrelas")} em ${plural(cena.orbitas.length, "órbita", "órbitas")}. Use a busca ou a lista de órbitas para navegar.`}
        style={{ cursor: arrastando ? "grabbing" : hover === null ? "default" : "grab" }}
        onPointerDown={(e) => {
          tocar();
          const id = ponto(e);
          const base = id === null ? undefined : posicoes.current.get(id);
          if (id === null || base === undefined) return;
          const atual = molas.current.get(id) ?? { dx: 0, dy: 0, vx: 0, vy: 0 };
          segurada.current = {
            id,
            inicioX: e.clientX,
            inicioY: e.clientY,
            base: { x: base.x - atual.dx, y: base.y - atual.dy, z: base.z },
            moveu: false,
          };
          molas.current.set(id, { ...atual, vx: 0, vy: 0 });
          setArrastando(true);
          e.currentTarget.setPointerCapture?.(e.pointerId);
        }}
        onPointerMove={(e) => {
          tocar();
          const s = segurada.current;
          if (s !== null) {
            const caixa = e.currentTarget.getBoundingClientRect();
            if (Math.hypot(e.clientX - s.inicioX, e.clientY - s.inicioY) > LIMIAR_ARRASTO_PX) {
              s.moveu = true;
            }
            molas.current.set(s.id, {
              dx: e.clientX - caixa.left - s.base.x,
              dy: e.clientY - caixa.top - s.base.y,
              vx: 0,
              vy: 0,
            });
            return;
          }
          const id = ponto(e);
          if (id !== hover) setHover(id);
        }}
        onPointerUp={(e) => {
          const s = segurada.current;
          segurada.current = null;
          setArrastando(false);
          e.currentTarget.releasePointerCapture?.(e.pointerId);
          if (s === null) selecionar(ponto(e));
          else if (!s.moveu) selecionar(s.id);
          // arrastou: ao soltar, a mola leva a nota de volta (avancarMolas, a cada quadro)
        }}
        onPointerLeave={() => setHover(null)}
      />

      {/* O painel da nota abre neste canto: com ele aberto, o busto sai. */}
      {sel === undefined && (
        <img className="universo__busto" src="./icone-192.png" alt="" width={40} height={40} />
      )}

      <div className={`universo__nucleo${ajustes.vista === "neural" ? " universo__nucleo--neural" : ""}`}>
        <h1 id="t-universo">Prometeu</h1>
        <p>
          {vazio
            ? "Nenhuma estrela ainda"
            : `${plural(dados.total_nos, "nota", "notas")} em ${plural(cena.orbitas.length, "órbita", "órbitas")}`}
        </p>
      </div>

      <div className="universo__topo">
        <label className="universo__busca chapa">
          <Icone nome="buscar" />
          <span className="visually-hidden">Buscar notas no céu</span>
          <input
            ref={busca$}
            type="search"
            placeholder="Buscar notas"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            onKeyDown={aoTeclarBusca}
            aria-controls="universo-achadas"
          />
          <kbd aria-hidden="true">/</kbd>
        </label>
        {achadas.length > 0 && (
          <ul id="universo-achadas" className="universo__achadas chapa" aria-label="Notas encontradas">
            {achadas.map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => selecionar(e.id)}>
                  <span>{e.titulo}</span>
                  <small>{ROTULO_TIPO[e.tipo]}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
        {busca.trim() !== "" && achadas.length === 0 && (
          <p role="status" className="universo__nada">
            Nenhuma nota com esse nome. Tente outra palavra.
          </p>
        )}
      </div>

      <p className={`universo__estado${aoVivo ? " universo__estado--vivo" : ""}`} role="status">
        <span aria-hidden="true" className="universo__pulso" />
        {aoVivo ? "Ao vivo" : "Índice parado"} <time>{hora}</time>
      </p>

      <div ref={cartao} className="universo__cartao chapa" aria-hidden={emFoco === undefined}>
        {emFoco !== undefined && (
          <>
            <strong>{emFoco.titulo}</strong>
            <span>
              {ROTULO_TIPO[emFoco.tipo]}, {plural((cena.vizinhos.get(emFoco.id) ?? []).length, "ligação", "ligações")}
            </span>
            <span>Órbita: {cena.orbitas[emFoco.orbita]?.nome}</span>
          </>
        )}
      </div>

      {sel !== undefined && (
        <aside className="universo__selecao chapa" aria-label="Estrela selecionada">
          <header>
            <h2>{sel.titulo}</h2>
            <button type="button" className="universo__fechar" onClick={() => selecionar(null)}>
              Fechar
            </button>
          </header>
          <dl>
            <dt>Tipo</dt>
            <dd>{ROTULO_TIPO[sel.tipo]}</dd>
            <dt>Órbita</dt>
            <dd>{cena.orbitas[sel.orbita]?.nome}</dd>
            {sel.pasta !== null && (
              <>
                <dt>Pasta</dt>
                <dd>{sel.pasta === "" ? "Raiz do vault" : sel.pasta}</dd>
              </>
            )}
          </dl>
          {lerNota !== undefined && (
            <button type="button" onClick={() => setLendo(sel.id)}>
              Ler nota
            </button>
          )}
          {vizinhosSel.length > 0 && (
            <>
              <h3>{plural(vizinhosSel.length, "ligação", "ligações")}</h3>
              <ul className="universo__ligacoes">
                {vizinhosSel.slice(0, 30).map((v) => (
                  <li key={v}>
                    <button type="button" onClick={() => selecionar(v)}>
                      {cena.porId.get(v)?.titulo ?? v}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </aside>
      )}

      {lendo !== null && lerNota !== undefined && (
        <LeitorNota
          key={lendo}
          id={lendo}
          lerNota={lerNota}
          ligacoesDe={ligacoesDe}
          aoTrocar={selecionar}
          aoFechar={() => setLendo(null)}
        />
      )}

      <footer className="universo__rodape">
        <ul className="universo__orbitas" aria-label="Órbitas">
          {cena.orbitas.map((o) => (
            <li key={o.chave}>
              {o.nome} <span>{o.estrelas.toLocaleString("pt-BR")}</span>
            </li>
          ))}
        </ul>
        <p className="universo__lema">Cada nota, uma estrela. Cada ligação, um feixe.</p>
        {dados.truncado && (
          <p role="status" className="universo__parcial">
            <Icone nome="erro" /> Mostrando as {dados.nos.length.toLocaleString("pt-BR")} notas mais ligadas de{" "}
            {dados.total_nos.toLocaleString("pt-BR")}.
          </p>
        )}
      </footer>
    </section>
  );
}
