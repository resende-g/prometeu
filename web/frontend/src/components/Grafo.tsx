import type Graph from "graphology";
import type Sigma from "sigma";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { buscarNaArvore, comCaminho, construirArvore, focoNaArvore } from "../grafo/arvore";
import {
  COR_FUNDO_ROTULO,
  COR_ROTULO,
  COR_TIPO,
  ROTULO_TIPO,
  TIPOS_NO,
  aplicarEstadoVisual,
  buscarNos,
  type ContextoVisual,
  LIMITE_MODO_LEVE,
  nosVisiveis,
  tagsDisponiveis,
  vizinhosDe,
} from "../grafo/modelo";
import { FILTROS_VAZIOS, type Filtros, type RespostaGrafo, type TipoNo } from "../grafo/tipos";
import { useGrafo, useLayout, type CriarTrabalhador, criarTrabalhadorPadrao } from "../hooks/useGrafo";
import { Icone } from "./Icone";

export type Forma = "rede" | "arvore";

const FORMAS: readonly (readonly [Forma, string])[] = [
  ["rede", "Rede"],
  ["arvore", "Árvore"],
];

interface Props {
  dados: RespostaGrafo;
  formaInicial?: Forma;
  criarTrabalhador?: CriarTrabalhador;
}

export function Grafo({ dados, formaInicial = "rede", criarTrabalhador = criarTrabalhadorPadrao }: Props) {
  const [forma, setForma] = useState<Forma>(formaInicial);
  const rede = useGrafo(dados);
  const arvore = useMemo(() => (forma === "arvore" ? construirArvore(dados) : null), [dados, forma]);
  const grafo = arvore?.grafo ?? rede;
  const [filtros, setFiltros] = useState<Filtros>(FILTROS_VAZIOS);
  const [hover, setHover] = useState<string | null>(null);
  const contêiner = useRef<HTMLDivElement>(null);
  const sigma = useRef<Sigma | null>(null);

  const visiveis = useMemo(() => {
    const notas = nosVisiveis(dados, filtros);
    return arvore === null ? notas : comCaminho(notas, arvore.pai);
  }, [dados, filtros, arvore]);
  const busca = useMemo(() => {
    const achadas = buscarNos(dados, filtros.busca);
    return arvore === null ? achadas : buscarNaArvore(arvore, achadas, filtros.busca);
  }, [dados, filtros.busca, arvore]);
  const tags = useMemo(() => tagsDisponiveis(dados), [dados]);

  const redesenhar = useCallback(() => sigma.current?.refresh(), []);
  useLayout(rede, redesenhar, criarTrabalhador, arvore === null);
  // A aparência (esmaecer, esconder) vive nos atributos do graphology, não em reducers:
  // o sigma 4 reaplica 10⁴ nós a cada zoom/pan se houver reducer (I13, ui-ux.md §9).
  const anterior = useRef<{
    grafo: Graph | null;
    visiveis: ReadonlySet<string> | null;
    busca: ReadonlySet<string> | null;
  }>({ grafo: null, visiveis: null, busca: null });

  useEffect(() => {
    const vizinhosHover =
      hover === null ? undefined : arvore === null ? vizinhosDe(grafo, hover) : focoNaArvore(arvore, hover);
    const modoLeve = grafo.order > LIMITE_MODO_LEVE;
    const ctx: ContextoVisual = { grafo, visiveis, hover, busca, vizinhosHover, modoLeve };
    const antes = anterior.current;
    const soHover = antes.grafo === grafo && antes.visiveis === visiveis && antes.busca === busca;
    anterior.current = { grafo, visiveis, busca };
    // Grafo grande: o hover é só o realce do próprio sigma; reescrever 10⁴ nós a cada passagem
    // do mouse derrubaria os quadros.
    if (soHover && modoLeve) {
      if (arvore === null) return;
      // Na árvore as ligações dependem do foco: troca só as da nota em foco.
      const alvo = hover;
      if (alvo === null || !grafo.hasNode(alvo)) return;
      const suas = grafo.filterEdges(alvo, (_e, a, o, d) => a.tipo === "ligacao" && visiveis.has(o) && visiveis.has(d));
      for (const e of suas) grafo.setEdgeAttribute(e, "hidden", false);
      return () => {
        for (const e of suas) if (grafo.hasEdge(e)) grafo.setEdgeAttribute(e, "hidden", true);
      };
    }
    aplicarEstadoVisual(grafo, ctx);
    // `hidden` só vale depois de reindexar.
    sigma.current?.refresh();
  }, [grafo, arvore, visiveis, hover, busca]);

  useEffect(() => {
    const alvo = contêiner.current;
    if (alvo === null || dados.nos.length === 0) return;
    let vivo = true;
    let instancia: Sigma | null = null;
    void import("sigma").then(({ default: SigmaClasse, DEFAULT_STYLES }) => {
      if (!vivo) return;
      instancia = new SigmaClasse(grafo, alvo, {
        // Estilo por atributos (dependência estática): sem reducers, o zoom e o pan
        // não reaplicam os 10⁴ nós. `hidden` e `zIndex` vêm dos atributos gravados por
        // aplicarEstadoVisual.
        styles: {
          nodes: {
            ...DEFAULT_STYLES.nodes,
            visibility: { whenData: "hidden", then: "hidden", else: "visible" },
            zIndex: { attribute: "zIndex", defaultValue: 0 },
            labelColor: COR_ROTULO,
            // O padrão do sigma é branco, e o nome em osso sumiria sobre ele.
            backdropColor: COR_FUNDO_ROTULO,
            // Na árvore, os galhos mais cheios têm o nome sempre à vista.
            labelVisibility: {
              whenState: "isHovered",
              then: "visible",
              else: { attribute: "rotulo", defaultValue: "auto" },
            },
          },
          edges: {
            ...DEFAULT_STYLES.edges,
            visibility: { whenData: "hidden", then: "hidden", else: "visible" },
          },
        },
        settings: {
          renderEdgeLabels: false,
          // LOD: durante zoom/pan o sigma não desenha rótulos nem arestas.
          hideLabelsOnMove: true,
          hideEdgesOnMove: arvore === null || grafo.order > LIMITE_MODO_LEVE,
        },
      });
      instancia.on("enterNode", ({ node }) =>
        setHover((grafo.getNodeAttribute(node, "dono") as string | undefined) ?? node),
      );
      instancia.on("leaveNode", () => setHover(null));
      sigma.current = instancia;
    });
    return () => {
      vivo = false;
      instancia?.kill();
      sigma.current = null;
      setHover(null);
    };
  }, [grafo, arvore, dados.nos.length]);

  const alternarTipo = (tipo: TipoNo) =>
    setFiltros((f) => {
      const ocultos = new Set(f.tiposOcultos);
      if (ocultos.has(tipo)) ocultos.delete(tipo);
      else ocultos.add(tipo);
      return { ...f, tiposOcultos: ocultos };
    });

  return (
    <section className="grafo" aria-label="Grafo de conhecimento">
      <div className="chapa grafo__painel" role="search">
        <fieldset className="grafo__formas">
          <legend>
            <Icone nome="arvore" /> Forma
          </legend>
          {FORMAS.map(([valor, rotulo]) => (
            <label key={valor}>
              <input type="radio" name="forma-grafo" checked={forma === valor} onChange={() => setForma(valor)} />
              {rotulo}
            </label>
          ))}
        </fieldset>
        <label className="grafo__busca">
          <Icone nome="buscar" />
          <span className="visually-hidden">Buscar no grafo</span>
          <input
            type="search"
            placeholder="Buscar no grafo"
            value={filtros.busca}
            onChange={(e) => setFiltros((f) => ({ ...f, busca: e.target.value }))}
          />
        </label>
        <fieldset className="grafo__tipos">
          <legend>
            <Icone nome="filtrar" /> Tipos
          </legend>
          {TIPOS_NO.map((tipo) => (
            <label key={tipo}>
              <input
                type="checkbox"
                checked={!filtros.tiposOcultos.has(tipo)}
                onChange={() => alternarTipo(tipo)}
              />
              <span className="grafo__cor" style={{ background: COR_TIPO[tipo] }} aria-hidden="true" />
              {ROTULO_TIPO[tipo]}
            </label>
          ))}
        </fieldset>
        <label className="grafo__tag">
          Tag
          <select
            value={filtros.tag ?? ""}
            onChange={(e) => setFiltros((f) => ({ ...f, tag: e.target.value || null }))}
          >
            <option value="">Todas</option>
            {tags.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        {arvore !== null && (
          <p className="grafo__dica">
            Cada pasta é um galho e cada nota, uma folha. O que não tem nota no vault fica no chão. Passe o mouse numa
            nota para ver as ligações dela.
          </p>
        )}
        {dados.truncado && (
          <p role="status" className="grafo__aviso">
            <Icone nome="erro" /> Resultado parcial: mostrando {dados.nos.length} de {dados.total_nos} nós.
          </p>
        )}
      </div>
      {dados.nos.length === 0 ? (
        <p role="status" className="chapa grafo__vazio">
          Nenhum nó para mostrar.
        </p>
      ) : (
        <div ref={contêiner} className="grafo__canvas" data-testid="grafo-canvas" />
      )}
    </section>
  );
}
