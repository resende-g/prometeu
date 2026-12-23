import { useCallback, useEffect, useEffectEvent, useImperativeHandle, useRef, useState, type Ref, type RefObject } from "react";
import { Icone, type NomeIcone } from "../components/Icone";
import { ControlesZoom } from "../components/ControlesZoom";
import type { CorpoDaNota } from "../editor/dados";
import {
  ALTURA_LINHA,
  ESTILO_INICIAL,
  acomodar,
  apagar,
  caixaDe,
  caixaDeTodos,
  cartaoDeNota,
  centro,
  comPontos,
  comPresos,
  completarSelecao,
  criar,
  deslocar,
  duplicar,
  ehForma,
  ehLinha,
  escrever,
  esticar,
  familia,
  formaEm,
  larguraDoTexto,
  ligacoesDaCena,
  mudar,
  noPonto,
  novoId,
  ordenar,
  pontosDe,
  temPontos,
  toca,
  type Caixa,
  type Elemento,
  type Estilo,
  type Ordem,
  type Ponto,
} from "./cena";
import { Pinca } from "../universo/pinca";
import { escreverCanvas, lerCanvas } from "./formato";
import { enquadrar, pintarCena, type Janela } from "./traco";

interface Props {
  texto: string;
  ref: Ref<CorpoDaNota>;
  aoMudar: () => void;
  aoMudarLigacoes: (ligacoes: { alvo: string; nome: string }[]) => void;
  aoPedirNota: () => void;
}

type Ferramenta =
  | "selecionar"
  | "mao"
  | "rectangle"
  | "diamond"
  | "ellipse"
  | "arrow"
  | "line"
  | "freedraw"
  | "text"
  | "borracha";

const FERRAMENTAS: readonly { id: Ferramenta; nome: string; icone: NomeIcone; teclas: string }[] = [
  { id: "selecionar", nome: "Selecionar", icone: "selecionar", teclas: "1v" },
  { id: "mao", nome: "Mover a tela", icone: "mao", teclas: "h" },
  { id: "rectangle", nome: "Retângulo", icone: "retangulo", teclas: "2r" },
  { id: "diamond", nome: "Losango", icone: "losango", teclas: "3d" },
  { id: "ellipse", nome: "Elipse", icone: "elipse", teclas: "4o" },
  { id: "arrow", nome: "Seta", icone: "flecha", teclas: "5a" },
  { id: "line", nome: "Linha", icone: "linha", teclas: "6l" },
  { id: "freedraw", nome: "Mão livre", icone: "lapis", teclas: "7p" },
  { id: "text", nome: "Texto", icone: "texto", teclas: "8t" },
  { id: "borracha", nome: "Borracha", icone: "borracha", teclas: "0e" },
];
const CORES: readonly [string, string][] = [
  ["#ebd5b3", "Osso"],
  ["#ec2024", "Brasa"],
  ["#e8915a", "Laranja"],
  ["#f0c75e", "Amarelo"],
  ["#7fb685", "Verde"],
  ["#7aa7d9", "Azul"],
  ["#8a837b", "Cinza"],
];
const FUNDOS: readonly [string, string][] = [
  ["transparent", "Sem fundo"],
  ["#2b2825", "Carvão"],
  ["#6b1d1f", "Vermelho"],
  ["#6e4326", "Laranja"],
  ["#6b5722", "Amarelo"],
  ["#2f5236", "Verde"],
  ["#274566", "Azul"],
];
const ZOOM_MIN = 0.1;
const ZOOM_MAX = 8;
const PASSO_ZOOM = 1.25;
const ALCA_PX = 9;
const MAX_HISTORICO = 200;

/** As oito alças da caixa de seleção: posição em cada eixo (0, meio, 1). */
const ALCAS = [
  [0, 0],
  [0.5, 0],
  [1, 0],
  [1, 0.5],
  [1, 1],
  [0.5, 1],
  [0, 1],
  [0, 0.5],
] as const;

type Gesto =
  | { tipo: "tela"; x: number; y: number; janela: Janela }
  | { tipo: "mover"; de: Ponto; base: readonly Elemento[]; ids: ReadonlySet<string>; moveu: boolean; soEste: string | null }
  | { tipo: "esticar"; alca: readonly [number, number]; caixa: Caixa; base: readonly Elemento[]; ids: ReadonlySet<string> }
  | { tipo: "ponta"; id: string; indice: number; base: readonly Elemento[] }
  | { tipo: "cerca"; de: Ponto; ate: Ponto; antes: ReadonlySet<string> }
  | { tipo: "criar"; id: string; de: Ponto; base: readonly Elemento[]; pontos: Ponto[] }
  | { tipo: "apagar"; base: readonly Elemento[] };

interface Escrita {
  /** Elemento de texto, ou a forma que vai receber o texto. */
  alvo: Elemento;
  texto: string;
}

interface Cena {
  elementos: readonly Elemento[];
  passado: readonly (readonly Elemento[])[];
  futuro: readonly (readonly Elemento[])[];
}

export function EditorCanvas({ texto, ref, aoMudar, aoMudarLigacoes, aoPedirNota }: Props) {
  const [aberto] = useState(() => lerCanvas(texto));
  const [cena, setCena] = useState<Cena>({ elementos: aberto?.elementos ?? [], passado: [], futuro: [] });
  /** Durante um gesto, o que se vê; só no fim ele entra na história. */
  const [rascunho, setRascunho] = useState<readonly Elemento[] | null>(null);
  const [selecao, setSelecao] = useState<ReadonlySet<string>>(new Set());
  const [ferramenta, setFerramenta] = useState<Ferramenta>("selecionar");
  const [estilo, setEstilo] = useState<Estilo>(ESTILO_INICIAL);
  const [janela, setJanela] = useState<Janela>({ x: 0, y: 0, zoom: 1 });
  const [tamanho, setTamanho] = useState({ largura: 0, altura: 0 });
  const [escrita, setEscrita] = useState<Escrita | null>(null);
  const [cerca, setCerca] = useState<Caixa | null>(null);
  const [espaco, setEspaco] = useState(false);
  const [sobre, setSobre] = useState<string>("");

  const area = useRef<HTMLDivElement>(null);
  const tela = useRef<HTMLCanvasElement>(null);
  const campo = useRef<HTMLTextAreaElement>(null);
  const gesto = useRef<Gesto | null>(null);
  const pinca = useRef(new Pinca());
  const copiados = useRef<readonly Elemento[]>([]);
  const enquadrado = useRef(false);
  const escrevendo = useRef(false);

  const elementos = rascunho ?? cena.elementos;
  const { largura, altura } = tamanho;

  const guardar = (novos: readonly Elemento[]) => {
    setRascunho(null);
    if (novos === cena.elementos) return;
    setCena((c) => ({ elementos: novos, passado: [...c.passado, c.elementos].slice(-MAX_HISTORICO), futuro: [] }));
    aoMudar();
  };
  const desfazer = () => {
    const antes = cena.passado.at(-1);
    if (antes === undefined) return;
    setCena({ elementos: antes, passado: cena.passado.slice(0, -1), futuro: [cena.elementos, ...cena.futuro] });
    setSelecao(new Set());
    aoMudar();
  };
  const refazer = () => {
    const depois = cena.futuro[0];
    if (depois === undefined) return;
    setCena({ elementos: depois, passado: [...cena.passado, cena.elementos], futuro: cena.futuro.slice(1) });
    setSelecao(new Set());
    aoMudar();
  };

  // --- ligação com a folha ---
  const ligar = (alvo: string, titulo: string) => {
    if (aberto === null) return;
    const escolhidos = cena.elementos.filter((e) => selecao.has(e.id));
    if (escolhidos.length === 1) {
      const id = escolhidos[0]!.id;
      guardar(cena.elementos.map((e) => (e.id === id ? mudar(e, { link: `[[${alvo}]]` }) : e)));
      return;
    }
    const meio = { x: janela.x + largura / 2 / janela.zoom, y: janela.y + altura / 2 / janela.zoom };
    // Cartões em seguida não caem um em cima do outro.
    while (cena.elementos.some((e) => e.type === "rectangle" && toca({ ...e, link: "x" }, meio, 0))) meio.y += 92;
    const { elementos: novos, id } = cartaoDeNota(cena.elementos, meio, alvo, titulo, estilo);
    guardar(novos);
    setSelecao(new Set([id]));
    setFerramenta("selecionar");
  };
  useImperativeHandle(ref, () => {
    // O texto ainda aberto na tela também conta: fechar a folha não pode perdê-lo.
    const tudo = () =>
      escrita === null
        ? cena.elementos
        : escrever(cena.elementos, escrita.alvo, campo.current?.value ?? escrita.texto, estilo);
    return {
      obterTexto: () => (aberto === null ? texto : escreverCanvas({ ...aberto, elementos: [...tudo()] })),
      obterInicio: () => {
        const primeiro = tudo().find((e) => e.type === "text" && (e.originalText ?? "").trim() !== "");
        return primeiro?.originalText?.split("\n")[0] ?? "";
      },
      vazio: () => tudo().length === 0,
      ligar,
    };
  });
  useEffect(() => aoMudarLigacoes(ligacoesDaCena(cena.elementos)), [cena.elementos, aoMudarLigacoes]);

  // --- tamanho e pintura ---
  useEffect(() => {
    const alvo = area.current;
    if (alvo === null) return;
    const medir = () => setTamanho({ largura: alvo.clientWidth, altura: alvo.clientHeight });
    medir();
    if (typeof ResizeObserver === "undefined") return;
    const olho = new ResizeObserver(medir);
    olho.observe(alvo);
    return () => olho.disconnect();
  }, []);
  const enquadrarTudo = useCallback(
    (es: readonly Elemento[]) => setJanela(enquadrar(es, largura, altura, 90)),
    [largura, altura],
  );
  useEffect(() => {
    if (enquadrado.current || largura === 0) return;
    enquadrado.current = true;
    enquadrarTudo(cena.elementos);
  }, [largura, cena.elementos, enquadrarTudo]);

  const caixaSelecao = caixaDeTodos(elementos.filter((e) => selecao.has(e.id)));
  const unico = selecao.size === 1 ? elementos.find((e) => selecao.has(e.id)) : undefined;
  const linhaUnica = unico && ehLinha(unico) ? unico : undefined;
  const escondido = escrita === null ? null : (elementos.find((e) => e.containerId === escrita.alvo.id)?.id ?? escrita.alvo.id);

  useEffect(() => {
    const quadro = requestAnimationFrame(() => {
      const c = tela.current;
      let ctx: CanvasRenderingContext2D | null = null;
      try {
        ctx = c?.getContext("2d") ?? null;
      } catch {
        /* sem canvas (ambiente de teste): fica a superfície vazia */
      }
      if (c === null || !ctx) return;
      const dpr = window.devicePixelRatio || 1;
      if (c.width !== Math.round(largura * dpr) || c.height !== Math.round(altura * dpr)) {
        c.width = Math.round(largura * dpr);
        c.height = Math.round(altura * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, largura, altura);
      pintarCena(
        ctx,
        elementos.filter((e) => !(e.id === escondido && e.type === "text")),
        janela,
        largura,
        altura,
      );
    });
    return () => cancelAnimationFrame(quadro);
  }, [elementos, janela, largura, altura, escondido]);

  // --- coordenadas ---
  const naTela = (p: Ponto) => ({ x: (p.x - janela.x) * janela.zoom, y: (p.y - janela.y) * janela.zoom });
  const daTela = (x: number, y: number): Ponto => ({ x: janela.x + x / janela.zoom, y: janela.y + y / janela.zoom });
  const pontoDe = (e: { clientX: number; clientY: number }): Ponto => {
    const c = area.current!.getBoundingClientRect();
    return daTela(e.clientX - c.left, e.clientY - c.top);
  };
  const folga = 8 / janela.zoom;

  const darZoom = useCallback(
    (fator: number, x = largura / 2, y = altura / 2) =>
      setJanela((j) => {
        const zoom = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, j.zoom * fator));
        return { zoom, x: j.x + x / j.zoom - x / zoom, y: j.y + y / j.zoom - y / zoom };
      }),
    [largura, altura],
  );
  useEffect(() => {
    const alvo = area.current;
    if (alvo === null) return;
    const rodar = (e: WheelEvent) => {
      if ((e.target as Element).closest(".cv-painel, .cv-barra, .zoom")) return;
      e.preventDefault();
      const c = alvo.getBoundingClientRect();
      const k = e.deltaMode === 1 ? 30 : 1;
      if (e.ctrlKey || e.metaKey) {
        darZoom(Math.exp((-Math.max(-60, Math.min(60, e.deltaY * k))) / 200), e.clientX - c.left, e.clientY - c.top);
      } else {
        const [dx, dy] = e.shiftKey && e.deltaX === 0 ? [e.deltaY * k, 0] : [e.deltaX * k, e.deltaY * k];
        setJanela((j) => ({ ...j, x: j.x + dx / j.zoom, y: j.y + dy / j.zoom }));
      }
    };
    alvo.addEventListener("wheel", rodar, { passive: false });
    return () => alvo.removeEventListener("wheel", rodar);
  }, [darZoom]);

  // --- texto na tela ---
  const abrirEscrita = (alvo: Elemento) => {
    const preso = alvo.type === "text" ? alvo : cena.elementos.find((e) => e.containerId === alvo.id);
    setSelecao(new Set());
    escrevendo.current = true;
    setEscrita({ alvo, texto: preso?.originalText ?? preso?.text ?? "" });
  };
  const fecharEscrita = () => {
    // O clique fora e o `blur` chegam os dois: o primeiro fecha.
    if (escrita === null || !escrevendo.current) return;
    escrevendo.current = false;
    const valor = campo.current?.value ?? escrita.texto;
    setEscrita(null);
    const novos = escrever(cena.elementos, escrita.alvo, valor, estilo);
    if (escrita.texto !== valor) guardar(novos);
    setSelecao((escrita.texto !== valor ? novos : cena.elementos).some((e) => e.id === escrita.alvo.id) ? new Set([escrita.alvo.id]) : new Set());
    setFerramenta("selecionar");
    area.current?.focus();
  };
  useEffect(() => {
    if (escrita === null) return;
    const c = campo.current;
    c?.focus();
    c?.select();
  }, [escrita]);

  // --- gestos ---
  const alcaEm = (p: Ponto): { alca: readonly [number, number] } | { ponta: number } | null => {
    const perto = (q: Ponto) => Math.abs(p.x - q.x) * janela.zoom <= ALCA_PX && Math.abs(p.y - q.y) * janela.zoom <= ALCA_PX;
    if (linhaUnica) {
      const i = pontosDe(linhaUnica).findIndex(perto);
      return i < 0 ? null : { ponta: i };
    }
    if (caixaSelecao === null) return null;
    const c = caixaSelecao;
    const m = 6 / janela.zoom;
    for (const alca of ALCAS) {
      if (alca[0] === 0.5 && c.w * janela.zoom < 40) continue;
      if (alca[1] === 0.5 && c.h * janela.zoom < 40) continue;
      if (perto({ x: c.x - m + (c.w + 2 * m) * alca[0], y: c.y - m + (c.h + 2 * m) * alca[1] })) return { alca };
    }
    return null;
  };

  const aoDescer = (e: React.PointerEvent<HTMLDivElement>) => {
    if (aberto === null) return;
    if (pinca.current.descer(e.pointerId, { x: e.clientX, y: e.clientY })) {
      // Segundo dedo: o traço que mal começou é desfeito e a tela passa a andar com os dois.
      area.current?.setPointerCapture?.(e.pointerId);
      aoCancelar();
      return;
    }
    if (gesto.current !== null) return;
    if (escrita !== null) {
      e.preventDefault();
      fecharEscrita();
      return;
    }
    area.current?.setPointerCapture?.(e.pointerId);
    if (e.button === 1 || espaco || ferramenta === "mao") {
      e.preventDefault();
      gesto.current = { tipo: "tela", x: e.clientX, y: e.clientY, janela };
      return;
    }
    if (e.button !== 0) return;
    const p = pontoDe(e);
    const base = cena.elementos;
    if (ferramenta === "text") {
      e.preventDefault();
      const alvo = noPonto(base, p, 0);
      if (alvo?.type === "text" || (alvo && ehForma(alvo))) abrirEscrita(alvo);
      else abrirEscrita(criar("text", p.x, p.y - (estilo.fontSize * ALTURA_LINHA) / 2, estilo));
      return;
    }
    if (ferramenta === "borracha") {
      gesto.current = { tipo: "apagar", base };
      apagarEm(p, base);
      return;
    }
    if (ferramenta === "selecionar") {
      const alca = alcaEm(p);
      if (alca && "ponta" in alca) {
        gesto.current = { tipo: "ponta", id: linhaUnica!.id, indice: alca.ponta, base };
        return;
      }
      if (alca) {
        gesto.current = { tipo: "esticar", alca: alca.alca, caixa: caixaSelecao!, base, ids: selecao };
        return;
      }
      const c = caixaSelecao;
      const dentro = c !== null && !linhaUnica && p.x >= c.x && p.x <= c.x + c.w && p.y >= c.y && p.y <= c.y + c.h;
      const achado = noPonto(base, p, folga);
      if (achado === null && !(dentro && !e.shiftKey)) {
        gesto.current = { tipo: "cerca", de: p, ate: p, antes: e.shiftKey ? selecao : new Set() };
        if (!e.shiftKey) setSelecao(new Set());
        return;
      }
      const deles = achado === null ? selecao : completarSelecao(base, [achado.id]);
      const ja = [...deles].every((id) => selecao.has(id));
      let ids: ReadonlySet<string> = ja ? selecao : deles;
      if (e.shiftKey) ids = ja ? new Set([...selecao].filter((id) => !deles.has(id))) : new Set([...selecao, ...deles]);
      setSelecao(ids);
      // Clique sem arrastar num de vários escolhidos fica só com ele.
      const soEste = ja && !e.shiftKey && achado !== null && selecao.size > 1 ? achado.id : null;
      gesto.current = { tipo: "mover", de: p, base, ids, moveu: false, soEste };
      return;
    }
    const novo = criar(ferramenta, p.x, p.y, estilo);
    setSelecao(new Set());
    gesto.current = { tipo: "criar", id: novo.id, de: p, base: [...base, novo], pontos: [p] };
    setRascunho([...base, novo]);
  };

  const apagarEm = (p: Ponto, base: readonly Elemento[]) => {
    const agora = rascunho ?? base;
    const alvo = noPonto(agora, p, folga);
    if (alvo) setRascunho(apagar(agora, completarSelecao(agora, [alvo.id])));
  };

  const prender = (seta: Elemento, base: readonly Elemento[], qual: "startBinding" | "endBinding", p: Ponto): Elemento => {
    if (seta.type !== "arrow") return seta;
    const outra = qual === "startBinding" ? seta.endBinding : seta.startBinding;
    const forma = formaEm(base.filter((x) => x.id !== seta.id), p, 10 / janela.zoom);
    const serve = forma !== null && forma.id !== outra?.elementId;
    return { ...seta, [qual]: serve ? { elementId: forma.id, focus: 0, gap: 4 } : null };
  };
  /** A forma sabe quais setas estão presas nela, como no Excalidraw. */
  const anotarSetas = (es: readonly Elemento[]): Elemento[] => {
    const presas = new Map<string, string[]>();
    for (const s of es) {
      for (const l of [s.startBinding, s.endBinding]) if (l) presas.set(l.elementId, [...(presas.get(l.elementId) ?? []), s.id]);
    }
    return es.map((x) => {
      const antes = (x.boundElements ?? []).filter((b) => b.type === "arrow").map((b) => b.id);
      const agora = [...new Set(presas.get(x.id) ?? [])];
      if (antes.length === agora.length && antes.every((id) => agora.includes(id))) return x;
      const outros = (x.boundElements ?? []).filter((b) => b.type !== "arrow");
      return mudar(x, { boundElements: [...outros, ...agora.map((id) => ({ id, type: "arrow" }))] });
    });
  };

  const aoMover = (e: React.PointerEvent<HTMLDivElement>) => {
    const passo = pinca.current.mover(e.pointerId, { x: e.clientX, y: e.clientY });
    if (passo !== null) {
      const c = area.current!.getBoundingClientRect();
      setJanela((j) => ({ ...j, x: j.x - passo.dx / j.zoom, y: j.y - passo.dy / j.zoom }));
      darZoom(passo.fator, passo.x - c.left, passo.y - c.top);
      return;
    }
    const g = gesto.current;
    const p = pontoDe(e);
    if (g === null) {
      if (ferramenta !== "selecionar") return;
      const alca = alcaEm(p);
      if (alca) setSobre("ponta" in alca ? "pointer" : cursorDaAlca(alca.alca));
      else setSobre(noPonto(cena.elementos, p, folga) ? "move" : "");
      return;
    }
    if (g.tipo === "tela") {
      setJanela({ ...g.janela, x: g.janela.x - (e.clientX - g.x) / g.janela.zoom, y: g.janela.y - (e.clientY - g.y) / g.janela.zoom });
    } else if (g.tipo === "mover") {
      const [dx, dy] = [p.x - g.de.x, p.y - g.de.y];
      if (!g.moveu && Math.hypot(dx, dy) * janela.zoom < 3) return;
      g.moveu = true;
      setRascunho(deslocar(g.base, g.ids, dx, dy));
    } else if (g.tipo === "esticar") {
      setRascunho(esticar(g.base, g.ids, g.caixa, novaCaixa(g.caixa, g.alca, p, e.shiftKey || soTextos(g.base, g.ids))));
    } else if (g.tipo === "ponta") {
      setRascunho(
        acomodar(
          g.base.map((x) => {
            if (x.id !== g.id) return x;
            const pontos = pontosDe(x);
            const vizinho = pontos[g.indice === 0 ? 1 : g.indice - 1]!;
            pontos[g.indice] = e.shiftKey ? alinhar(vizinho, p) : p;
            const nova = comPontos(x, pontos);
            if (g.indice === 0) return prender(nova, g.base, "startBinding", p);
            return g.indice === pontos.length - 1 ? prender(nova, g.base, "endBinding", p) : nova;
          }),
        ),
      );
    } else if (g.tipo === "cerca") {
      g.ate = p;
      const c = { x: Math.min(g.de.x, p.x), y: Math.min(g.de.y, p.y), w: Math.abs(p.x - g.de.x), h: Math.abs(p.y - g.de.y) };
      setCerca(c);
      const dentro = cena.elementos.filter((x) => {
        const k = caixaDe(x);
        return !x.locked && k.x >= c.x && k.y >= c.y && k.x + k.w <= c.x + c.w && k.y + k.h <= c.y + c.h;
      });
      setSelecao(completarSelecao(cena.elementos, [...g.antes, ...dentro.map((x) => x.id)]));
    } else if (g.tipo === "apagar") {
      apagarEm(p, g.base);
    } else {
      const eventos = ferramenta === "freedraw" ? (e.nativeEvent.getCoalescedEvents?.() ?? []) : [];
      setRascunho(crescer(g, eventos.length > 0 ? eventos.map(pontoDe) : [p], e.shiftKey));
    }
  };

  /** O elemento que está nascendo, com o ponteiro onde está agora. */
  const crescer = (g: Extract<Gesto, { tipo: "criar" }>, chegada: Ponto[], reto: boolean): Elemento[] => {
    const p = chegada.at(-1)!;
    const nascendo = g.base.at(-1)!;
    const resto = g.base.slice(0, -1);
    if (nascendo.type === "freedraw") {
      g.pontos.push(...chegada);
      return [...resto, comPontos(nascendo, g.pontos)];
    }
    if (ehLinha(nascendo)) {
      const ate = reto ? alinhar(g.de, p) : p;
      let seta = comPontos(nascendo, [g.de, ate]);
      seta = prender(prender(seta, resto, "startBinding", g.de), resto, "endBinding", ate);
      return acomodar([...resto, seta]);
    }
    let [w, h] = [p.x - g.de.x, p.y - g.de.y];
    if (reto) {
      const lado = Math.max(Math.abs(w), Math.abs(h));
      [w, h] = [Math.sign(w || 1) * lado, Math.sign(h || 1) * lado];
    }
    return [
      ...resto,
      mudar(nascendo, { x: Math.min(g.de.x, g.de.x + w), y: Math.min(g.de.y, g.de.y + h), width: Math.abs(w), height: Math.abs(h) }),
    ];
  };

  const aoSoltar = (e: React.PointerEvent<HTMLDivElement>) => {
    if (pinca.current.soltar(e.pointerId)) return;
    const g = gesto.current;
    gesto.current = null;
    if (g === null) return;
    if (g.tipo === "cerca") {
      setCerca(null);
      return;
    }
    if (g.tipo === "tela") return;
    if (g.tipo === "mover" && !g.moveu) {
      if (g.soEste !== null) setSelecao(completarSelecao(g.base, [g.soEste]));
      return;
    }
    if (g.tipo !== "criar") {
      if (rascunho !== null) guardar(anotarSetas(rascunho));
      return;
    }
    const finais = rascunho ?? g.base;
    const nascido = finais.at(-1)!;
    const mao = nascido.type === "freedraw";
    const c = caixaDe(nascido);
    if (!mao && Math.max(c.w, c.h) * janela.zoom < 6) {
      // Clique sem arrastar: forma de tamanho padrão; linha de um ponto só não existe.
      if (ehLinha(nascido)) {
        setRascunho(null);
        return;
      }
      const p = pontoDe(e);
      guardar([...finais.slice(0, -1), mudar(nascido, { x: p.x - 80, y: p.y - 45, width: 160, height: 90 })]);
    } else guardar(anotarSetas(finais));
    if (mao) return;
    setSelecao(new Set([nascido.id]));
    setFerramenta("selecionar");
  };
  const aoCancelar = () => {
    gesto.current = null;
    setRascunho(null);
    setCerca(null);
  };

  // --- ações da seleção ---
  const agir = (novos: readonly Elemento[]) => guardar(novos);
  const apagarSelecao = () => {
    agir(anotarSetas(apagar(cena.elementos, selecao)));
    setSelecao(new Set());
  };
  const porCopias = (origem: readonly Elemento[], dx: number, dy: number) => {
    const { elementos: novos, novos: ids } = duplicar(cena.elementos, origem, dx, dy);
    agir(novos);
    setSelecao(ids);
  };
  const escolhidos = () => {
    const ids = comPresos(cena.elementos, selecao);
    return cena.elementos.filter((e) => ids.has(e.id));
  };
  const trazer = (ordem: Ordem) => agir(ordenar(cena.elementos, selecao, ordem));
  const agrupar = (juntar: boolean) => {
    const id = novoId();
    const ids = comPresos(cena.elementos, selecao);
    agir(
      cena.elementos.map((e) =>
        ids.has(e.id) ? mudar(e, { groupIds: juntar ? [...e.groupIds, id] : e.groupIds.slice(0, -1) }) : e,
      ),
    );
  };
  const estilizar = (parte: Partial<Estilo>) => {
    setEstilo((s) => ({ ...s, ...parte }));
    if (selecao.size === 0) return;
    const ids = comPresos(cena.elementos, selecao);
    agir(
      acomodar(
        cena.elementos.map((e) => {
          if (!ids.has(e.id)) return e;
          const { fontSize, fontFamily, backgroundColor, ...comum } = parte;
          const novo = mudar(e, {
            ...comum,
            ...(e.type !== "text" && backgroundColor !== undefined ? { backgroundColor } : {}),
          });
          if (e.type !== "text" || (fontSize === undefined && fontFamily === undefined)) return novo;
          const letra = { ...novo, fontSize: fontSize ?? e.fontSize, fontFamily: fontFamily ?? e.fontFamily };
          const linhas = (e.text ?? "").split("\n");
          return {
            ...letra,
            width: Math.max(...linhas.map((l) => larguraDoTexto(l, letra.fontSize ?? 20, letra.fontFamily))),
            height: linhas.length * (letra.fontSize ?? 20) * (letra.lineHeight ?? ALTURA_LINHA),
            // Obriga o texto preso a se acomodar de novo com a letra nova.
            ...(e.containerId ? { text: "" } : {}),
          };
        }),
      ),
    );
  };

  const inserirNoMeio = () => {
    const m = daTela(largura / 2, altura / 2);
    if (ferramenta === "text") {
      abrirEscrita(criar("text", m.x - 60, m.y - 12, estilo));
      return;
    }
    if (ferramenta === "selecionar" || ferramenta === "mao" || ferramenta === "borracha" || ferramenta === "freedraw") return;
    const linha = ferramenta === "arrow" || ferramenta === "line";
    const base = criar(ferramenta, m.x - 80, m.y - 45, estilo, { width: 160, height: 90 });
    const novo = linha ? comPontos(base, [{ x: m.x - 80, y: m.y }, { x: m.x + 80, y: m.y }]) : base;
    agir([...cena.elementos, novo]);
    setSelecao(new Set([novo.id]));
    setFerramenta("selecionar");
  };

  const aoTeclar = useEffectEvent((e: KeyboardEvent) => {
    const alvo = e.target as HTMLElement;
    if (aberto === null || /^(INPUT|TEXTAREA|SELECT)$/u.test(alvo.tagName) || alvo.closest?.("[aria-modal='true']:not(.ed)")) return;
    const tecla = e.key.toLowerCase();
    if (e.ctrlKey || e.metaKey) {
      const acoes: Record<string, () => void> = {
        z: e.shiftKey ? refazer : desfazer,
        y: refazer,
        d: () => porCopias(escolhidos(), 16, 16),
        g: () => agrupar(!e.shiftKey),
        a: () => setSelecao(new Set(cena.elementos.filter((x) => !x.containerId && !x.locked).map((x) => x.id))),
        c: () => (copiados.current = escolhidos()),
        x: () => {
          copiados.current = escolhidos();
          apagarSelecao();
        },
      };
      if (!(tecla in acoes)) return;
      if ("dgxc".includes(tecla) && selecao.size === 0) {
        if (tecla === "d") e.preventDefault();
        return;
      }
      e.preventDefault();
      acoes[tecla]!();
      return;
    }
    if (e.altKey) return;
    if (e.key === " " && !/^(BUTTON|A)$/u.test(alvo.tagName)) {
      e.preventDefault();
      setEspaco(true);
    } else if (e.key === "Escape") {
      if (gesto.current !== null) aoCancelar();
      setSelecao(new Set());
      setFerramenta("selecionar");
    } else if ((e.key === "Delete" || e.key === "Backspace") && selecao.size > 0) {
      e.preventDefault();
      apagarSelecao();
    } else if (e.key.startsWith("Arrow") && selecao.size > 0) {
      e.preventDefault();
      const n = e.shiftKey ? 10 : 1;
      const [dx, dy] = { ArrowLeft: [-n, 0], ArrowRight: [n, 0], ArrowUp: [0, -n], ArrowDown: [0, n] }[e.key] ?? [0, 0];
      agir(deslocar(cena.elementos, selecao, dx!, dy!));
    } else if (e.key === "Enter" && alvo === area.current) {
      e.preventDefault();
      if (unico && (ehForma(unico) || unico.type === "text")) abrirEscrita(unico);
      else inserirNoMeio();
    } else if (e.key === "+" || e.key === "=") darZoom(PASSO_ZOOM);
    else if (e.key === "-") darZoom(1 / PASSO_ZOOM);
    else {
      const f = FERRAMENTAS.find((x) => x.teclas.includes(tecla));
      if (f && !e.shiftKey) setFerramenta(f.id);
    }
  });
  const aoColar = useEffectEvent((e: ClipboardEvent) => {
    const alvo = e.target as HTMLElement;
    if (aberto === null || /^(INPUT|TEXTAREA)$/u.test(alvo.tagName)) return;
    if (copiados.current.length > 0) {
      e.preventDefault();
      copiados.current = copiados.current.map((x) => ({ ...x, x: x.x + 16, y: x.y + 16 }));
      porCopias(copiados.current, 0, 0);
      return;
    }
    const colado = e.clipboardData?.getData("text/plain").trim() ?? "";
    if (colado === "") return;
    e.preventDefault();
    const m = daTela(largura / 2, altura / 2);
    const novo = criar("text", m.x - 100, m.y, estilo);
    agir(escrever(cena.elementos, novo, colado.slice(0, 20_000), estilo));
    setSelecao(new Set([novo.id]));
  });
  useEffect(() => {
    const descer = (e: KeyboardEvent) => aoTeclar(e);
    const subir = (e: KeyboardEvent) => e.key === " " && setEspaco(false);
    const colar = (e: ClipboardEvent) => aoColar(e);
    window.addEventListener("keydown", descer);
    window.addEventListener("keyup", subir);
    window.addEventListener("paste", colar);
    return () => {
      window.removeEventListener("keydown", descer);
      window.removeEventListener("keyup", subir);
      window.removeEventListener("paste", colar);
    };
  }, []);
  useEffect(() => area.current?.focus(), []);

  if (aberto === null) {
    return (
      <p role="alert" className="aviso-erro ed-espera">
        <Icone nome="erro" /> O bloco de desenho desta nota está danificado e não foi mudado. Abra o arquivo num editor de
        texto para consertar.
      </p>
    );
  }

  const cursor =
    espaco || ferramenta === "mao" ? "grab" : ferramenta === "selecionar" ? sobre || "default" : ferramenta === "text" ? "text" : "crosshair";
  const cs = caixaSelecao && !linhaUnica && escrita === null ? caixaSelecao : null;
  const comEstilo = selecao.size > 0 || !["selecionar", "mao", "borracha"].includes(ferramenta);
  const escolhidosAgora = elementos.filter((e) => selecao.has(e.id));
  // Os botões mostram o estilo do que está escolhido; sem escolha, o do próximo desenho.
  const mostrado: Estilo = escolhidosAgora[0] ? { ...estilo, ...soEstilo(escolhidosAgora[0], elementos) } : estilo;
  const ligado = unico?.link ?? null;
  const temFundo = selecao.size > 0 ? escolhidosAgora.some((e) => ehForma(e) || e.type === "line") : ["rectangle", "diamond", "ellipse", "line"].includes(ferramenta);
  const temLetra =
    selecao.size > 0
      ? escolhidosAgora.some((e) => e.type === "text" || (e.boundElements ?? []).some((b) => b.type === "text"))
      : ferramenta === "text";

  return (
    <div className="cv">
      <div
        ref={area}
        className="cv-superficie"
        tabIndex={0}
        role="application"
        aria-label={`Canvas com ${elementos.length} ${elementos.length === 1 ? "elemento" : "elementos"}. Escolha uma ferramenta e arraste, ou tecle Enter para inserir no meio.`}
        style={{ cursor }}
        onPointerDown={aoDescer}
        onPointerMove={aoMover}
        onPointerUp={aoSoltar}
        onPointerCancel={(e) => {
          pinca.current.soltar(e.pointerId);
          aoCancelar();
        }}
        onDoubleClick={(e) => {
          if (ferramenta !== "selecionar") return;
          const p = pontoDe(e);
          const alvo = noPonto(cena.elementos, p, folga) ?? formaEm(cena.elementos, p, 0);
          if (alvo && temPontos(alvo)) return;
          const dono = alvo?.containerId ? cena.elementos.find((x) => x.id === alvo.containerId) : alvo;
          abrirEscrita(dono ?? criar("text", p.x, p.y - (estilo.fontSize * ALTURA_LINHA) / 2, estilo));
        }}
        onContextMenu={(e) => e.preventDefault()}
      >
        <canvas ref={tela} aria-hidden="true" />
        {elementos.length === 0 && escrita === null && (
          <p className="cv-convite">
            Escolha uma ferramenta e arraste para desenhar.
            <br />
            Dois cliques escrevem um texto; dois cliques numa forma escrevem dentro dela.
          </p>
        )}
        <svg className="cv-alcas" aria-hidden="true">
          {cs !== null && (
            <>
              <rect
                x={naTela(cs).x - 6}
                y={naTela(cs).y - 6}
                width={cs.w * janela.zoom + 12}
                height={cs.h * janela.zoom + 12}
              />
              {ALCAS.filter(
                ([ax, ay]) => !(ax === 0.5 && cs.w * janela.zoom < 40) && !(ay === 0.5 && cs.h * janela.zoom < 40),
              ).map(([ax, ay]) => (
                <rect
                  key={`${ax}-${ay}`}
                  className="cv-alca"
                  x={naTela(cs).x - 6 + (cs.w * janela.zoom + 12) * ax - 4.5}
                  y={naTela(cs).y - 6 + (cs.h * janela.zoom + 12) * ay - 4.5}
                  width={9}
                  height={9}
                  rx={2}
                />
              ))}
            </>
          )}
          {linhaUnica &&
            pontosDe(linhaUnica).map((p, i) => <circle key={i} className="cv-alca" cx={naTela(p).x} cy={naTela(p).y} r={5} />)}
          {cerca !== null && (
            <rect
              className="cv-cerca"
              x={naTela(cerca).x}
              y={naTela(cerca).y}
              width={cerca.w * janela.zoom}
              height={cerca.h * janela.zoom}
            />
          )}
        </svg>
        {escrita !== null && (
          <CampoDeTexto
            ref={campo}
            escrita={escrita}
            estilo={estilo}
            janela={janela}
            naTela={naTela}
            preso={cena.elementos.find((e) => e.containerId === escrita.alvo.id)}
            aoMudar={aoMudar}
            aoFechar={fecharEscrita}
          />
        )}
      </div>

      <div className="cv-barra" role="toolbar" aria-label="Ferramentas">
        {FERRAMENTAS.map((f) => (
          <button
            key={f.id}
            type="button"
            aria-label={f.nome}
            aria-pressed={ferramenta === f.id}
            title={`${f.nome} (${[...f.teclas].map((t) => t.toUpperCase()).join(" ou ")})`}
            onClick={() => {
              setFerramenta(f.id);
              if (f.id !== "selecionar") setSelecao(new Set());
              area.current?.focus();
            }}
          >
            <Icone nome={f.icone} size={20} />
          </button>
        ))}
        <span className="ed-divisa" />
        <button type="button" className="ed-ligar" title="Pôr uma nota no desenho, ou ligar o que está escolhido" onClick={aoPedirNota}>
          <Icone nome="documento" size={18} /> Ligar nota
        </button>
        <span className="ed-divisa" />
        <button type="button" aria-label="Desfazer" title="Desfazer (Ctrl+Z)" disabled={cena.passado.length === 0} onClick={desfazer}>
          <Icone nome="desfazer" size={20} />
        </button>
        <button type="button" aria-label="Refazer" title="Refazer (Ctrl+Y)" disabled={cena.futuro.length === 0} onClick={refazer}>
          <Icone nome="refazer" size={20} />
        </button>
      </div>

      {comEstilo && escrita === null && (
        <div className="cv-painel" role="group" aria-label="Aparência">
          <Amostras titulo="Traço" cores={CORES} atual={mostrado.strokeColor} aoEscolher={(strokeColor) => estilizar({ strokeColor })} />
          {temFundo && (
            <>
              <Amostras titulo="Fundo" cores={FUNDOS} atual={mostrado.backgroundColor} aoEscolher={(backgroundColor) => estilizar({ backgroundColor })} />
              {mostrado.backgroundColor !== "transparent" && (
                <Opcoes
                  titulo="Preenchimento"
                  atual={mostrado.fillStyle}
                  opcoes={[
                    ["hachure", "Riscado"],
                    ["cross-hatch", "Xadrez"],
                    ["solid", "Cheio"],
                  ]}
                  aoEscolher={(fillStyle) => estilizar({ fillStyle })}
                />
              )}
            </>
          )}
          {!(temLetra && escolhidosAgora.every((e) => e.type === "text")) && (
            <>
              <Opcoes
                titulo="Espessura"
                atual={mostrado.strokeWidth}
                opcoes={[
                  [1, "Fina"],
                  [2, "Média"],
                  [4, "Grossa"],
                ]}
                aoEscolher={(strokeWidth) => estilizar({ strokeWidth })}
              />
              <Opcoes
                titulo="Linha"
                atual={mostrado.strokeStyle}
                opcoes={[
                  ["solid", "Cheia"],
                  ["dashed", "Tracejada"],
                  ["dotted", "Pontos"],
                ]}
                aoEscolher={(strokeStyle) => estilizar({ strokeStyle })}
              />
            </>
          )}
          {temLetra && (
            <>
              <Opcoes
                titulo="Tamanho da letra"
                atual={mostrado.fontSize}
                opcoes={[
                  [16, "P"],
                  [20, "M"],
                  [28, "G"],
                  [36, "GG"],
                ]}
                aoEscolher={(fontSize) => estilizar({ fontSize })}
              />
              <Opcoes
                titulo="Letra"
                atual={mostrado.fontFamily}
                opcoes={[
                  [5, "À mão"],
                  [2, "Normal"],
                  [3, "Código"],
                ]}
                aoEscolher={(fontFamily) => estilizar({ fontFamily })}
              />
            </>
          )}
          <label className="cv-opacidade">
            <span>Opacidade</span>
            <input
              type="range"
              min={10}
              max={100}
              step={10}
              value={mostrado.opacity}
              onChange={(e) => estilizar({ opacity: Number(e.target.value) })}
            />
          </label>
          {selecao.size > 0 && (
            <div className="cv-acoes">
              <button type="button" onClick={() => trazer("frente")}>
                Para a frente
              </button>
              <button type="button" onClick={() => trazer("tras")}>
                Para trás
              </button>
              <button type="button" onClick={() => porCopias(escolhidos(), 16, 16)}>
                Duplicar
              </button>
              {selecao.size > 1 && (
                <button type="button" onClick={() => agrupar(true)}>
                  Agrupar
                </button>
              )}
              {escolhidosAgora.some((e) => e.groupIds.length > 0) && (
                <button type="button" onClick={() => agrupar(false)}>
                  Desagrupar
                </button>
              )}
              <button type="button" onClick={apagarSelecao}>
                Apagar
              </button>
              {ligado !== null && unico && (
                <button
                  type="button"
                  title={ligado}
                  onClick={() => agir(cena.elementos.map((e) => (e.id === unico.id ? mudar(e, { link: null }) : e)))}
                >
                  Tirar ligação
                </button>
              )}
            </div>
          )}
        </div>
      )}

      <ControlesZoom
        zoom={janela.zoom}
        noMaximo={janela.zoom >= ZOOM_MAX}
        noMinimo={janela.zoom <= ZOOM_MIN}
        mudou
        aoAproximar={() => darZoom(PASSO_ZOOM)}
        aoAfastar={() => darZoom(1 / PASSO_ZOOM)}
        aoVoltar={() => enquadrarTudo(cena.elementos)}
      />
    </div>
  );
}

function soEstilo(e: Elemento, todos: readonly Elemento[]): Partial<Estilo> {
  const letra = e.type === "text" ? e : todos.find((t) => t.containerId === e.id);
  return {
    strokeColor: e.strokeColor,
    backgroundColor: e.backgroundColor,
    fillStyle: e.fillStyle,
    strokeWidth: e.strokeWidth,
    strokeStyle: e.strokeStyle,
    opacity: e.opacity,
    ...(letra ? { fontSize: letra.fontSize ?? 20, fontFamily: letra.fontFamily === 1 ? 5 : (letra.fontFamily ?? 5) } : {}),
  };
}

const soTextos = (es: readonly Elemento[], ids: ReadonlySet<string>): boolean =>
  es.every((e) => !ids.has(e.id) || e.type === "text");

function cursorDaAlca([ax, ay]: readonly [number, number]): string {
  if (ax === 0.5) return "ns-resize";
  if (ay === 0.5) return "ew-resize";
  return ax === ay ? "nwse-resize" : "nesw-resize";
}

/** Com Shift, a linha fica em passos de 15 graus. */
function alinhar(de: Ponto, p: Ponto): Ponto {
  const longe = Math.hypot(p.x - de.x, p.y - de.y);
  const passo = Math.PI / 12;
  const t = Math.round(Math.atan2(p.y - de.y, p.x - de.x) / passo) * passo;
  return { x: de.x + Math.cos(t) * longe, y: de.y + Math.sin(t) * longe };
}

function novaCaixa(c: Caixa, [ax, ay]: readonly [number, number], p: Ponto, proporcional: boolean): Caixa {
  const fixo = { x: ax === 0 ? c.x + c.w : c.x, y: ay === 0 ? c.y + c.h : c.y };
  let w = ax === 0.5 ? c.w : Math.max(4, ax === 0 ? fixo.x - p.x : p.x - fixo.x);
  let h = ay === 0.5 ? c.h : Math.max(4, ay === 0 ? fixo.y - p.y : p.y - fixo.y);
  if (proporcional && c.w > 0 && c.h > 0) {
    const k = ax === 0.5 ? h / c.h : ay === 0.5 ? w / c.w : Math.max(w / c.w, h / c.h);
    [w, h] = [c.w * k, c.h * k];
  }
  return { x: ax === 0 ? fixo.x - w : fixo.x, y: ay === 0 ? fixo.y - h : fixo.y, w, h };
}

function CampoDeTexto({
  ref,
  escrita,
  estilo,
  janela,
  naTela,
  preso,
  aoMudar,
  aoFechar,
}: {
  ref: RefObject<HTMLTextAreaElement | null>;
  escrita: Escrita;
  estilo: Estilo;
  janela: Janela;
  naTela: (p: Ponto) => Ponto;
  preso: Elemento | undefined;
  aoMudar: () => void;
  aoFechar: () => void;
}) {
  const { alvo } = escrita;
  const [valor, setValor] = useState(escrita.texto);
  const letra = alvo.type === "text" ? alvo : preso;
  const fontSize = letra?.fontSize ?? estilo.fontSize;
  const fontFamily = letra?.fontFamily ?? estilo.fontFamily;
  const dentro = alvo.type !== "text";
  const c = caixaDe(alvo);
  const linhas = valor.split("\n");
  const largura = dentro
    ? Math.max(60, c.w - 16)
    : Math.max(20, ...linhas.map((l) => larguraDoTexto(l, fontSize, fontFamily))) + fontSize;
  const noMeio = Math.max(1, dentro ? linhas.reduce((n, l) => n + Math.max(1, Math.ceil(larguraDoTexto(l, fontSize, fontFamily) / largura)), 0) : linhas.length);
  const alto = noMeio * fontSize * ALTURA_LINHA;
  const m = centro(c);
  const canto = naTela(dentro ? { x: m.x - largura / 2, y: m.y - alto / 2 } : { x: alvo.x, y: alvo.y });
  return (
    <textarea
      ref={ref}
      className="cv-campo"
      aria-label={dentro ? "Texto da forma" : "Texto"}
      value={valor}
      spellCheck
      onChange={(e) => {
        setValor(e.target.value);
        aoMudar();
      }}
      onPointerDown={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
      onBlur={aoFechar}
      onKeyDown={(e) => {
        if (e.key === "Escape" || (e.key === "Enter" && (e.ctrlKey || e.metaKey))) {
          e.preventDefault();
          e.stopPropagation();
          aoFechar();
        }
      }}
      style={{
        left: canto.x,
        top: canto.y,
        width: largura * janela.zoom,
        height: alto * janela.zoom + 4,
        fontSize: fontSize * janela.zoom,
        lineHeight: ALTURA_LINHA,
        fontFamily: familia(fontFamily),
        textAlign: dentro ? "center" : "left",
        color: letra?.strokeColor ?? alvo.strokeColor,
      }}
    />
  );
}

function Amostras({
  titulo,
  cores,
  atual,
  aoEscolher,
}: {
  titulo: string;
  cores: readonly [string, string][];
  atual: string;
  aoEscolher: (cor: string) => void;
}) {
  return (
    <div role="radiogroup" aria-label={titulo} className="cv-amostras">
      <span aria-hidden="true">{titulo}</span>
      <div>
        {cores.map(([cor, nome]) => (
          <button
            key={cor}
            type="button"
            role="radio"
            aria-checked={atual.toLowerCase() === cor}
            aria-label={nome}
            title={nome}
            className={cor === "transparent" ? "cv-sem-fundo" : undefined}
            style={cor === "transparent" ? undefined : { background: cor }}
            onClick={() => aoEscolher(cor)}
          />
        ))}
      </div>
    </div>
  );
}

function Opcoes<T extends string | number>({
  titulo,
  opcoes,
  atual,
  aoEscolher,
}: {
  titulo: string;
  opcoes: readonly (readonly [T, string])[];
  atual: T;
  aoEscolher: (valor: T) => void;
}) {
  return (
    <div role="radiogroup" aria-label={titulo} className="cv-opcoes">
      <span aria-hidden="true">{titulo}</span>
      <div>
        {opcoes.map(([valor, nome]) => (
          <button key={valor} type="button" role="radio" aria-checked={atual === valor} onClick={() => aoEscolher(valor)}>
            {nome}
          </button>
        ))}
      </div>
    </div>
  );
}
