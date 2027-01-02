import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { MapaVault, RespostaGrafo } from "../grafo/tipos";
import { ROTULO_TIPO } from "../grafo/modelo";
import { geometriaArvore, montarArvore } from "../universo/arvore";
import {
  CAMERA_INICIAL,
  PASSO_ZOOM,
  ZOOM_MAXIMO,
  ZOOM_MINIMO,
  type Camera,
  aplicarCamera,
  aproximar,
  cameraParada,
  mover,
  zoomEm,
} from "../universo/camera";
import {
  type Geometria,
  type Projecao,
  buscarEstrelas,
  estrelaEm,
  geometria,
  maisLigadas,
  montarCena,
} from "../universo/cena";
import { pintarFundo, pintarQuadro, pintarQuadroArvore, pintarQuadroNeural } from "../universo/desenho";
import { plural } from "../pages/estado";
import { useAjustes, type Vista } from "../universo/estado";
import { Pinca } from "../universo/pinca";
import { avancarMolas, type Deslocamento } from "../universo/mola";
import { gerarCerebro, geometriaNeural, posicoesNeurais } from "../universo/neural";
import { type BuscarNoTexto, useBuscaNoTexto } from "../hooks/useBuscaNoTexto";
import { AchadasDaBusca } from "./AchadasDaBusca";
import { BotaoCriar, type TipoNovo } from "./BotaoCriar";
import { ControlesDoCeu } from "./ControlesDoCeu";
import { ControlesZoom } from "./ControlesZoom";
import { Icone } from "./Icone";
import { LeitorNota, type NotaLida } from "./LeitorNota";

const ROTULOS_FIXOS = 10;
const PASSO_PASSEIO_MS = 6000;
/** Abaixo disto, soltar o mouse conta como clique (seleciona); acima, foi um arrasto. */
const LIMIAR_ARRASTO_PX = 4;
const POEIRA_DO_CEREBRO = gerarCerebro();
/** Quanto da distância até o alvo do zoom se percorre por segundo (amortecimento exponencial). */
const PRESSA_DO_ZOOM = 12;
/** Quantas notas achadas pelo texto cabem na lista. */
const MAXIMO_NO_TEXTO = 12;
const PASTA_DAS_NOTAS = "prometeu/notas";
const NOME_DA_VISTA: Record<Vista, string> = { universo: "Céu", neural: "Cérebro", arvore: "Árvore" };

/** Quantas notas ganham nome fixo: de perto cabem mais. */
function rotulosPara(zoom: number): number {
  return zoom >= 3 ? 240 : zoom >= 1.7 ? 60 : ROTULOS_FIXOS;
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

interface Props {
  dados: RespostaGrafo;
  mapa?: MapaVault | null;
  /** O índice é observado (`--watch`): o céu está ao vivo. */
  aoVivo: boolean;
  lerNota?: (id: string) => Promise<NotaLida>;
  /** Busca no texto das notas; sem ela, a busca olha só os títulos. */
  buscarNoTexto?: BuscarNoTexto;
  obterContexto?: (canvas: HTMLCanvasElement) => CanvasRenderingContext2D | null;
  /** O botão Criar nota; sem ele, a tela é só de leitura. */
  aoCriar?: (tipo: TipoNovo) => void;
  /** Abre no editor uma nota escrita no Prometeu, pelo caminho. */
  aoEditar?: (caminho: string) => void;
  /** Outra folha (o editor) cobre o cosmos: ele para de desenhar e de ouvir o teclado. */
  coberto?: boolean;
}

function formatarHora(d: Date): string {
  return d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function Universo({
  dados,
  mapa,
  aoVivo,
  lerNota,
  buscarNoTexto,
  obterContexto = contextoPadrao,
  aoCriar,
  aoEditar,
  coberto: cobertoPorFora = false,
}: Props) {
  const ajustes = useAjustes();
  const [busca, setBusca] = useState("");
  // A lista do que a busca achou some quando a pessoa escolhe: ela cobriria o painel da nota.
  const [procurando, setProcurando] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [passeioId, setPasseioId] = useState<string | null>(null);
  const [selecionado, setSelecionado] = useState<string | null>(null);
  const [arrastando, setArrastando] = useState(false);
  const [lendo, setLendo] = useState<string | null>(null);
  const [hora, setHora] = useState(() => formatarHora(new Date()));

  const naArvore = ajustes.vista === "arvore";
  const agrupamento = naArvore ? "pasta" : ajustes.agrupamento;
  const cena = useMemo(() => montarCena(dados, agrupamento), [dados, agrupamento]);
  const arvore = useMemo(() => montarArvore(dados), [dados]);
  // Zoom: o alvo mora no estado (botões e textos) e o laço de desenho desliza até ele.
  const [alvoCamera, setAlvoCamera] = useState<Camera>(CAMERA_INICIAL);
  const [vistaDaCamera, setVistaDaCamera] = useState(ajustes.vista);
  if (vistaDaCamera !== ajustes.vista) {
    setVistaDaCamera(ajustes.vista);
    setAlvoCamera(CAMERA_INICIAL);
  }
  const camera = useRef<Camera>(CAMERA_INICIAL);
  const quantosRotulos = rotulosPara(alvoCamera.zoom);
  const achadas = useMemo(() => buscarEstrelas(cena, busca), [cena, busca]);
  const noTexto = useBuscaNoTexto(busca, buscarNoTexto);
  const achadasNoTexto = useMemo(() => {
    if (noTexto.tipo !== "pronta") return [];
    const peloTitulo = new Set(achadas.map((e) => e.id));
    return noTexto.achadas
      .filter((a) => !peloTitulo.has(a.id) && (cena.porId.has(a.id) || lerNota !== undefined))
      .slice(0, MAXIMO_NO_TEXTO)
      .map((a) => ({ ...a, titulo: cena.porId.get(a.id)?.titulo ?? a.titulo }));
  }, [noTexto, achadas, cena, lerNota]);
  const neurais = useMemo(() => posicoesNeurais(cena), [cena]);
  const ocultas = useMemo(() => {
    const tipos = new Set(ajustes.tiposOcultos);
    return new Set(cena.estrelas.filter((e) => tipos.has(e.tipo)).map((e) => e.id));
  }, [cena, ajustes.tiposOcultos]);
  const rotulos = useMemo(
    () => new Set(ajustes.nomesEstrelas ? maisLigadas(cena, quantosRotulos).map((e) => e.id) : []),
    [cena, ajustes.nomesEstrelas, quantosRotulos],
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
  const destaque = useMemo(() => new Set([...achadas, ...achadasNoTexto].map((e) => e.id)), [achadas, achadasNoTexto]);
  const passeando = useRef<{ x: number; y: number; moveu: boolean } | null>(null);
  const pinca = useRef(new Pinca());
  const coberto = lendo !== null || cobertoPorFora;
  const quadro = useRef({ ativo, selecionado, destaque, rotulos, ajustes, ocultas, coberto, alvoCamera });
  // O laço de desenho lê o estado mais recente por ref, sem recriar o requestAnimationFrame.
  useEffect(() => {
    quadro.current = { ativo, selecionado, destaque, rotulos, ajustes, ocultas, coberto, alvoCamera };
  }, [ativo, selecionado, destaque, rotulos, ajustes, ocultas, coberto, alvoCamera]);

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

  /** Aproxima ou afasta em volta de um ponto da tela; sem ponto, em volta do centro. */
  const darZoom = useCallback((fator: number, ponto?: { x: number; y: number }) => {
    const caixa = canvas.current?.getBoundingClientRect();
    const largura = caixa?.width || 1;
    const altura = caixa?.height || 1;
    setAlvoCamera((c) => zoomEm(c, fator, ponto?.x ?? largura / 2, ponto?.y ?? altura / 2, largura, altura));
  }, []);

  // Roda do mouse: o React registra `wheel` como passivo, e aqui a página não pode rolar junto.
  useEffect(() => {
    const alvo = canvas.current;
    if (alvo === null) return;
    const rodar = (e: WheelEvent) => {
      e.preventDefault();
      const caixa = alvo.getBoundingClientRect();
      const passo = e.deltaMode === 0 ? e.deltaY / 100 : e.deltaY / 3;
      darZoom(Math.pow(1.2, -Math.max(-2, Math.min(2, passo))), {
        x: e.clientX - caixa.left,
        y: e.clientY - caixa.top,
      });
    };
    alvo.addEventListener("wheel", rodar, { passive: false });
    return () => alvo.removeEventListener("wheel", rodar);
  }, [darZoom]);

  // "/" leva à busca, Esc limpa o foco, + − e 0 cuidam do zoom.
  useEffect(() => {
    if (coberto) return;
    const aoTeclar = (e: globalThis.KeyboardEvent) => {
      const alvo = e.target as HTMLElement | null;
      const digitando = alvo !== null && (/^(INPUT|TEXTAREA|SELECT)$/.test(alvo.tagName) || alvo.isContentEditable);
      const atalho = !digitando && !e.ctrlKey && !e.metaKey && !e.altKey;
      if (e.key === "/" && !digitando) {
        e.preventDefault();
        busca$.current?.focus();
      } else if (e.key === "Escape") {
        setBusca("");
        selecionar(null);
      } else if (atalho && (e.key === "+" || e.key === "=")) {
        darZoom(PASSO_ZOOM);
      } else if (atalho && (e.key === "-" || e.key === "_")) {
        darZoom(1 / PASSO_ZOOM);
      } else if (atalho && e.key === "0") {
        setAlvoCamera(CAMERA_INICIAL);
      }
    };
    window.addEventListener("keydown", aoTeclar);
    return () => window.removeEventListener("keydown", aoTeclar);
  }, [selecionar, darZoom, coberto]);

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
      const jaChega = reduzido || passeando.current !== null;
      camera.current = aproximar(camera.current, q.alvoCamera, jaChega ? 1 : 1 - Math.exp(-dt * PRESSA_DO_ZOOM));
      const ver = (g: Geometria) => aplicarCamera(g, camera.current, largura, altura);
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
        zoom: camera.current.zoom,
      };
      posicoes.current =
        q.ajustes.vista === "neural"
          ? pintarQuadroNeural(ctx, largura, altura, {
              ...comum,
              g: ver(geometriaNeural(largura, altura)),
              poeira: POEIRA_DO_CEREBRO,
              neurais,
            })
          : q.ajustes.vista === "arvore"
            ? pintarQuadroArvore(ctx, largura, altura, { ...comum, g: ver(geometriaArvore(largura, altura)), arvore })
            : pintarQuadro(ctx, fundo, largura, altura, { ...comum, g: ver(geometria(largura, altura)) });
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
  }, [cena, neurais, arvore, obterContexto]);

  const ponto = (e: { clientX: number; clientY: number }) => {
    const caixa = canvas.current?.getBoundingClientRect();
    if (caixa === undefined) return null;
    return estrelaEm(posicoes.current, e.clientX - caixa.left, e.clientY - caixa.top, 12);
  };

  const emFoco = ativo === null ? undefined : cena.porId.get(ativo);
  const sel = selecionado === null ? undefined : cena.porId.get(selecionado);
  const vizinhosSel = selecionado === null ? [] : (cena.vizinhos.get(selecionado) ?? []);
  const vazio = dados.nos.length === 0;
  const grupos = naArvore
    ? plural(arvore.galhos.length - 1, "galho", "galhos")
    : plural(cena.orbitas.length, "órbita", "órbitas");
  const noInicio = cameraParada(alvoCamera);
  const caminhoEditavel =
    sel?.tipo === "documento" && sel.pasta !== null && `${sel.pasta}/`.startsWith(`${PASTA_DAS_NOTAS}/`)
      ? `${sel.pasta}/${sel.titulo}.md`
      : null;

  const escolher = (id: string) => {
    setProcurando(false);
    // Vault grande: a nota pode não estar entre as desenhadas. Ela abre direto no leitor.
    if (cena.porId.has(id)) selecionar(id);
    else setLendo(id);
  };
  const aoTeclarBusca = (e: KeyboardEvent<HTMLInputElement>) => {
    const primeira = achadas[0] ?? achadasNoTexto[0];
    if (e.key === "Enter" && primeira !== undefined) escolher(primeira.id);
  };

  return (
    <section className="universo" aria-labelledby="t-universo" onPointerDown={tocar}>
      <canvas
        ref={canvas}
        className="universo__ceu"
        role="img"
        aria-label={`${NOME_DA_VISTA[ajustes.vista]} de conhecimento: ${naArvore ? plural(dados.nos.length, "folha", "folhas") : plural(dados.nos.length, "estrela", "estrelas")} em ${grupos}. Use a busca ou a lista de ${naArvore ? "galhos" : "órbitas"} para navegar.`}
        style={{ cursor: arrastando ? "grabbing" : hover === null ? "default" : "grab" }}
        onPointerDown={(e) => {
          tocar();
          if (pinca.current.descer(e.pointerId, { x: e.clientX, y: e.clientY })) {
            // Segundo dedo: a nota segurada volta com a mola e o passeio de um dedo termina.
            segurada.current = null;
            passeando.current = null;
            setArrastando(false);
            setHover(null);
            e.currentTarget.setPointerCapture?.(e.pointerId);
            return;
          }
          const id = ponto(e);
          const base = id === null ? undefined : posicoes.current.get(id);
          if (id === null || base === undefined) {
            // Fundo: arrastar passeia pelo cosmos; soltar no lugar conta como clique.
            passeando.current = { x: e.clientX, y: e.clientY, moveu: false };
            e.currentTarget.setPointerCapture?.(e.pointerId);
            return;
          }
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
          const passo = pinca.current.mover(e.pointerId, { x: e.clientX, y: e.clientY });
          if (passo !== null) {
            const { left, top, width, height } = e.currentTarget.getBoundingClientRect();
            const [largura, altura] = [width || 1, height || 1];
            setAlvoCamera((c) =>
              zoomEm(mover(c, passo.dx, passo.dy, largura, altura), passo.fator, passo.x - left, passo.y - top, largura, altura),
            );
            return;
          }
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
          const p = passeando.current;
          if (p !== null) {
            const dx = e.clientX - p.x;
            const dy = e.clientY - p.y;
            if (!p.moveu && Math.hypot(dx, dy) <= LIMIAR_ARRASTO_PX) return;
            passeando.current = { x: e.clientX, y: e.clientY, moveu: true };
            setArrastando(true);
            const { width, height } = e.currentTarget.getBoundingClientRect();
            setAlvoCamera((c) => mover(c, dx, dy, width || 1, height || 1));
            return;
          }
          const id = ponto(e);
          if (id !== hover) setHover(id);
        }}
        onPointerUp={(e) => {
          if (pinca.current.soltar(e.pointerId)) return;
          const s = segurada.current;
          segurada.current = null;
          setArrastando(false);
          e.currentTarget.releasePointerCapture?.(e.pointerId);
          const passeou = passeando.current?.moveu === true;
          passeando.current = null;
          if (passeou) return;
          if (s === null) selecionar(ponto(e));
          else if (!s.moveu) selecionar(s.id);
          // arrastou: ao soltar, a mola leva a nota de volta (avancarMolas, a cada quadro)
        }}
        onPointerCancel={(e) => {
          pinca.current.soltar(e.pointerId);
          segurada.current = null;
          passeando.current = null;
          setArrastando(false);
        }}
        onPointerLeave={() => setHover(null)}
      />

      <div className={`universo__nucleo${ajustes.vista === "universo" ? "" : " universo__nucleo--neural"}${noInicio ? "" : " universo__nucleo--longe"}`}>
        <h1 id="t-universo">Prometeu</h1>
        <p>
          {vazio
            ? "Nenhuma estrela ainda"
            : `${plural(dados.total_nos, "nota", "notas")} em ${grupos}`}
        </p>
      </div>

      <div className="universo__topo">
        <div className="universo__procura">
          <label className="universo__busca chapa">
            <Icone nome="buscar" />
            <span className="visually-hidden">Buscar notas no céu</span>
            <input
              ref={busca$}
              type="search"
              placeholder="Buscar notas"
              value={busca}
              onChange={(e) => {
                setBusca(e.target.value);
                setProcurando(true);
              }}
              onFocus={() => setProcurando(true)}
              onKeyDown={aoTeclarBusca}
              aria-controls="universo-achadas"
            />
            <kbd aria-hidden="true">/</kbd>
          </label>
          <AchadasDaBusca
            busca={busca}
            aberta={procurando}
            porTitulo={achadas}
            noTexto={noTexto}
            achadasNoTexto={achadasNoTexto}
            aoEscolher={escolher}
          />
        </div>
        <ControlesDoCeu />
        {aoCriar !== undefined && <BotaoCriar aoCriar={aoCriar} />}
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
            <span>{naArvore ? "Pasta" : "Órbita"}: {cena.orbitas[emFoco.orbita]?.nome}</span>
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
            {!naArvore && (
              <>
                <dt>Órbita</dt>
                <dd>{cena.orbitas[sel.orbita]?.nome}</dd>
              </>
            )}
            {sel.pasta !== null && (
              <>
                <dt>Pasta</dt>
                <dd>{sel.pasta === "" ? "Raiz do vault" : sel.pasta}</dd>
              </>
            )}
          </dl>
          <div className="universo__acoes">
            {lerNota !== undefined && (
              <button type="button" onClick={() => setLendo(sel.id)}>
                Ler nota
              </button>
            )}
            {aoEditar !== undefined && caminhoEditavel !== null && (
              <button type="button" onClick={() => aoEditar(caminhoEditavel)}>
                <Icone nome="lapis" size={16} /> Editar
              </button>
            )}
          </div>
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
          aoEditar={
            aoEditar === undefined
              ? undefined
              : (caminho) => {
                  setLendo(null);
                  aoEditar(caminho);
                }
          }
        />
      )}

      <ControlesZoom
        zoom={alvoCamera.zoom}
        noMaximo={alvoCamera.zoom >= ZOOM_MAXIMO}
        noMinimo={alvoCamera.zoom <= ZOOM_MINIMO}
        mudou={!noInicio}
        aoAproximar={() => darZoom(PASSO_ZOOM)}
        aoAfastar={() => darZoom(1 / PASSO_ZOOM)}
        aoVoltar={() => setAlvoCamera(CAMERA_INICIAL)}
      />

      <footer className="universo__rodape">
        <ul className="universo__orbitas" aria-label={naArvore ? "Galhos" : "Órbitas"}>
          {cena.orbitas.map((o) => (
            <li key={o.chave}>
              {o.nome} <span>{o.estrelas.toLocaleString("pt-BR")}</span>
            </li>
          ))}
        </ul>
        <p className="universo__lema">{naArvore ? "Cada pasta, um galho. Cada nota, uma folha." : "Cada nota, uma estrela. Cada ligação, um feixe."}</p>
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
