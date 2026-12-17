import type Sigma from "sigma";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  COR_DESMAIADA,
  ROTULO_TIPO,
  TIPOS_NO,
  buscarNos,
  estadoVisual,
  nosVisiveis,
  tagsDisponiveis,
} from "../grafo/modelo";
import { FILTROS_VAZIOS, type Filtros, type RespostaGrafo, type TipoNo } from "../grafo/tipos";
import { useGrafo, useLayout, type CriarTrabalhador, criarTrabalhadorPadrao } from "../hooks/useGrafo";
import { Icone } from "./Icone";

interface Props {
  dados: RespostaGrafo;
  criarTrabalhador?: CriarTrabalhador;
}

export function Grafo({ dados, criarTrabalhador = criarTrabalhadorPadrao }: Props) {
  const grafo = useGrafo(dados);
  const [filtros, setFiltros] = useState<Filtros>(FILTROS_VAZIOS);
  const [hover, setHover] = useState<string | null>(null);
  const contêiner = useRef<HTMLDivElement>(null);
  const sigma = useRef<Sigma | null>(null);

  const visiveis = useMemo(() => nosVisiveis(dados, filtros), [dados, filtros]);
  const busca = useMemo(() => buscarNos(dados, filtros.busca), [dados, filtros.busca]);
  const tags = useMemo(() => tagsDisponiveis(dados), [dados]);
  // O sigma lê o contexto mais recente por ref: reducers não recriam a instância.
  const contexto = useRef({ grafo, visiveis, hover, busca });

  const redesenhar = useCallback(() => sigma.current?.refresh(), []);
  useLayout(grafo, redesenhar, criarTrabalhador);

  useEffect(() => {
    const alvo = contêiner.current;
    if (alvo === null || dados.nos.length === 0) return;
    let vivo = true;
    let instancia: Sigma | null = null;
    void import("sigma").then(({ default: SigmaClasse }) => {
      if (!vivo) return;
      instancia = new SigmaClasse(grafo, alvo, {
        settings: { renderEdgeLabels: false },
        nodeReducer: (id, atributos) => {
          const e = estadoVisual(id, contexto.current);
          return {
            ...atributos,
            hidden: e.hidden,
            color: e.esmaecido ? COR_DESMAIADA : atributos.color,
            label: e.esmaecido ? "" : atributos.label,
            zIndex: e.destaque ? 1 : 0,
          };
        },
        edgeReducer: (aresta, atributos) => {
          const [o, d] = grafo.extremities(aresta);
          const ctx = contexto.current;
          const oculta = !ctx.visiveis.has(o) || !ctx.visiveis.has(d);
          const ativo = ctx.hover;
          const fora = ativo !== null && o !== ativo && d !== ativo;
          return { ...atributos, hidden: oculta || fora };
        },
      });
      instancia.on("enterNode", ({ node }) => setHover(node));
      instancia.on("leaveNode", () => setHover(null));
      sigma.current = instancia;
    });
    return () => {
      vivo = false;
      instancia?.kill();
      sigma.current = null;
    };
  }, [grafo, dados.nos.length]);

  useEffect(() => {
    contexto.current = { grafo, visiveis, hover, busca };
    sigma.current?.refresh();
  }, [grafo, visiveis, hover, busca]);

  const alternarTipo = (tipo: TipoNo) =>
    setFiltros((f) => {
      const ocultos = new Set(f.tiposOcultos);
      if (ocultos.has(tipo)) ocultos.delete(tipo);
      else ocultos.add(tipo);
      return { ...f, tiposOcultos: ocultos };
    });

  return (
    <section className="grafo" aria-label="Grafo de conhecimento">
      <div className="glass grafo__painel" role="search">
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
        {dados.truncado && (
          <p role="status" className="grafo__aviso">
            <Icone nome="erro" /> Resultado parcial: mostrando {dados.nos.length} de {dados.total_nos} nós.
          </p>
        )}
      </div>
      {dados.nos.length === 0 ? (
        <p role="status" className="glass grafo__vazio">
          Nenhum nó para mostrar.
        </p>
      ) : (
        <div ref={contêiner} className="grafo__canvas" data-testid="grafo-canvas" />
      )}
    </section>
  );
}
