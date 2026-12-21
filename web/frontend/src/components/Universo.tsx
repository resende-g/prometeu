import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { MapaVault, RespostaGrafo } from "../grafo/tipos";
import { ROTULO_TIPO } from "../grafo/modelo";
import {
  type Agrupamento,
  type Projecao,
  buscarEstrelas,
  estrelaEm,
  geometria,
  maisLigadas,
  montarCena,
} from "../universo/cena";
import { pintarFundo, pintarQuadro } from "../universo/desenho";
import { Icone } from "./Icone";
import { PainelMarkdown } from "./PainelMarkdown";

export type Passeio = "desligado" | "1" | "5";

export interface AjustesCeu {
  agrupamento: Agrupamento;
  nomesOrbitas: boolean;
  nomesEstrelas: boolean;
  girar: boolean;
  passeio: Passeio;
}

export const AJUSTES_PADRAO: AjustesCeu = {
  agrupamento: "tipo",
  nomesOrbitas: true,
  nomesEstrelas: true,
  girar: true,
  passeio: "desligado",
};

const CHAVE_AJUSTES = "prometeu.ceu";
const ROTULOS_FIXOS = 10;
const PASSO_PASSEIO_MS = 6000;

export function lerAjustes(armazenamento: Pick<Storage, "getItem"> | null): AjustesCeu {
  try {
    const bruto = armazenamento?.getItem(CHAVE_AJUSTES);
    if (!bruto) return AJUSTES_PADRAO;
    const dados = JSON.parse(bruto) as Partial<AjustesCeu>;
    return {
      agrupamento: dados.agrupamento === "pasta" ? "pasta" : "tipo",
      nomesOrbitas: dados.nomesOrbitas !== false,
      nomesEstrelas: dados.nomesEstrelas !== false,
      girar: dados.girar !== false,
      passeio: dados.passeio === "1" || dados.passeio === "5" ? dados.passeio : "desligado",
    };
  } catch {
    return AJUSTES_PADRAO;
  }
}

function armazenamento(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function movimentoReduzido(): boolean {
  return typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** jsdom não desenha: lá o céu é só a parte acessível (lista, busca, painéis). */
function contextoPadrao(canvas: HTMLCanvasElement): CanvasRenderingContext2D | null {
  if (/jsdom/i.test(navigator.userAgent)) return null;
  return canvas.getContext("2d");
}

export interface NotaLida {
  titulo: string;
  texto: string;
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
  const [ajustes, setAjustes] = useState<AjustesCeu>(() => lerAjustes(armazenamento()));
  const [busca, setBusca] = useState("");
  const [hover, setHover] = useState<string | null>(null);
  const [passeioId, setPasseioId] = useState<string | null>(null);
  const [selecionado, setSelecionado] = useState<string | null>(null);
  const [painelAberto, setPainelAberto] = useState(false);
  const [nota, setNota] = useState<NotaLida | "lendo" | "erro" | null>(null);
  const [hora, setHora] = useState(() => formatarHora(new Date()));

  const cena = useMemo(() => montarCena(dados, ajustes.agrupamento), [dados, ajustes.agrupamento]);
  const achadas = useMemo(() => buscarEstrelas(cena, busca), [cena, busca]);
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
  const destaque = useMemo(() => new Set(achadas.map((e) => e.id)), [achadas]);
  const quadro = useRef({ ativo, selecionado, destaque, rotulos, ajustes });
  // O laço de desenho lê o estado mais recente por ref, sem recriar o requestAnimationFrame.
  useEffect(() => {
    quadro.current = { ativo, selecionado, destaque, rotulos, ajustes };
  }, [ativo, selecionado, destaque, rotulos, ajustes]);

  const mudarAjustes = (parcial: Partial<AjustesCeu>) =>
    setAjustes((a) => {
      const novo = { ...a, ...parcial };
      try {
        armazenamento()?.setItem(CHAVE_AJUSTES, JSON.stringify(novo));
      } catch {
        /* sem armazenamento: vale só nesta sessão */
      }
      return novo;
    });

  const tocar = useCallback(() => {
    ultimoToque.current = Date.now();
    setPasseioId(null);
  }, []);

  const selecionar = useCallback((id: string | null) => {
    setSelecionado(id);
    setNota(null);
  }, []);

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
      if (q.ajustes.girar && !reduzido) tempo += Math.min(agora - antes, 100) / 1000;
      antes = agora;
      const g = geometria(largura, altura);
      posicoes.current = pintarQuadro(ctx, fundo, largura, altura, {
        cena,
        g,
        tempo,
        ativo: q.ativo,
        selecionado: q.selecionado,
        destaque: q.destaque,
        rotulos: q.rotulos,
        nomesOrbitas: q.ajustes.nomesOrbitas,
      });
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
  }, [cena, obterContexto]);

  const ponto = (e: { clientX: number; clientY: number }) => {
    const caixa = canvas.current?.getBoundingClientRect();
    if (caixa === undefined) return null;
    return estrelaEm(posicoes.current, e.clientX - caixa.left, e.clientY - caixa.top, 12);
  };

  const emFoco = ativo === null ? undefined : cena.porId.get(ativo);
  const sel = selecionado === null ? undefined : cena.porId.get(selecionado);
  const vizinhosSel = selecionado === null ? [] : (cena.vizinhos.get(selecionado) ?? []);
  const vazio = dados.nos.length === 0;

  const abrirNota = async (id: string) => {
    if (lerNota === undefined) return;
    setNota("lendo");
    try {
      setNota(await lerNota(id));
    } catch {
      setNota("erro");
    }
  };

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
        aria-label={`Céu de conhecimento: ${plural(dados.nos.length, "estrela", "estrelas")} em ${plural(cena.orbitas.length, "órbita", "órbitas")}. Use a busca ou a lista de órbitas para navegar.`}
        style={{ cursor: hover === null ? "default" : "pointer" }}
        onPointerMove={(e) => {
          tocar();
          const id = ponto(e);
          if (id !== hover) setHover(id);
        }}
        onPointerLeave={() => setHover(null)}
        onClick={(e) => selecionar(ponto(e))}
      />

      <div className="universo__nucleo">
        <h1 id="t-universo">Prometeu</h1>
        <p>
          {vazio
            ? "Nenhuma estrela ainda"
            : `${plural(dados.total_nos, "nota", "notas")} em ${plural(cena.orbitas.length, "órbita", "órbitas")}`}
        </p>
      </div>

      <div className="universo__topo">
        <label className="universo__busca">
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
          <ul id="universo-achadas" className="universo__achadas glass" aria-label="Notas encontradas">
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

      <div ref={cartao} className="universo__cartao glass" aria-hidden={emFoco === undefined}>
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
        <aside className="universo__selecao glass" aria-label="Estrela selecionada">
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
            <button type="button" onClick={() => void abrirNota(sel.id)}>
              Ler nota
            </button>
          )}
          {nota === "lendo" && <p role="status">Lendo a nota…</p>}
          {nota === "erro" && (
            <p role="alert" className="aviso-erro">
              <Icone nome="erro" /> Não foi possível ler a nota. Confira se o índice está atualizado.
            </p>
          )}
          {nota !== null && typeof nota === "object" && <PainelMarkdown titulo={nota.titulo} texto={nota.texto} />}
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

      <aside className={`universo__ajustes glass${painelAberto ? " universo__ajustes--aberto" : ""}`} aria-label="Ajustes do céu">
        <button
          type="button"
          className="universo__alternar"
          aria-expanded={painelAberto}
          aria-controls="universo-ajustes"
          onClick={() => setPainelAberto((v) => !v)}
        >
          <Icone nome="configuracoes" /> Céu
        </button>
        <div id="universo-ajustes" hidden={!painelAberto}>
          <fieldset>
            <legend>Agrupar órbitas por</legend>
            <label>
              <input
                type="radio"
                name="agrupamento"
                checked={ajustes.agrupamento === "tipo"}
                onChange={() => mudarAjustes({ agrupamento: "tipo" })}
              />
              Tipo de nota
            </label>
            <label>
              <input
                type="radio"
                name="agrupamento"
                checked={ajustes.agrupamento === "pasta"}
                onChange={() => mudarAjustes({ agrupamento: "pasta" })}
              />
              Pasta do vault
            </label>
          </fieldset>
          <fieldset>
            <legend>Nomes</legend>
            <label>
              <input
                type="checkbox"
                checked={ajustes.nomesOrbitas}
                onChange={(e) => mudarAjustes({ nomesOrbitas: e.target.checked })}
              />
              Nomes das órbitas
            </label>
            <label>
              <input
                type="checkbox"
                checked={ajustes.nomesEstrelas}
                onChange={(e) => mudarAjustes({ nomesEstrelas: e.target.checked })}
              />
              Nomes das notas mais ligadas
            </label>
          </fieldset>
          <fieldset>
            <legend>Movimento</legend>
            <label>
              <input
                type="checkbox"
                checked={ajustes.girar}
                onChange={(e) => mudarAjustes({ girar: e.target.checked })}
              />
              Girar o céu
            </label>
          </fieldset>
          <fieldset>
            <legend>Passeio quando ninguém mexe</legend>
            {(
              [
                ["desligado", "Desligado"],
                ["1", "Depois de 1 minuto"],
                ["5", "Depois de 5 minutos"],
              ] as const
            ).map(([valor, rotulo]) => (
              <label key={valor}>
                <input
                  type="radio"
                  name="passeio"
                  checked={ajustes.passeio === valor}
                  onChange={() => mudarAjustes({ passeio: valor })}
                />
                {rotulo}
              </label>
            ))}
          </fieldset>
        </div>
      </aside>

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
