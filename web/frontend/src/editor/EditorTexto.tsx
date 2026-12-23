import { toggleMark } from "prosemirror-commands";
import { history, redo, undo } from "prosemirror-history";
import { keymap } from "prosemirror-keymap";
import type { MarkType } from "prosemirror-model";
import { Slice } from "prosemirror-model";
import { EditorState, Plugin, type Command } from "prosemirror-state";
import {
  addColumnAfter,
  addRowAfter,
  deleteColumn,
  deleteRow,
  deleteTable,
  isInTable,
  tableEditing,
} from "prosemirror-tables";
import { Decoration, DecorationSet, EditorView } from "prosemirror-view";
import { useEffect, useEffectEvent, useImperativeHandle, useRef, useState, type Ref } from "react";
import { Icone, type NomeIcone } from "../components/Icone";
import {
  TECLAS,
  alternarCitacao,
  alternarLista,
  baseKeymap,
  blocoAtual,
  inserirRegua,
  inserirTabela,
  ligarNota,
  ligarSite,
  linkAtual,
  listaAtual,
  marcaAtiva,
  mudarBloco,
  naCitacao,
  regrasDeDigitacao,
  tirarLink,
  type TipoBloco,
} from "./comandos";
import type { CorpoDaNota } from "./dados";
import { esquema } from "./esquema";
import { escreverMarkdown, lerMarkdown, linksDoDocumento } from "./markdown";

interface Props {
  texto: string;
  ref: Ref<CorpoDaNota>;
  aoMudar: () => void;
  aoMudarLigacoes: (ligacoes: { alvo: string; nome: string }[]) => void;
  aoPedirNota: () => void;
}

const BLOCOS: readonly [TipoBloco, string][] = [
  ["texto", "Texto normal"],
  ["titulo1", "Título 1"],
  ["titulo2", "Título 2"],
  ["titulo3", "Título 3"],
  ["titulo4", "Título 4"],
  ["titulo5", "Título 5"],
  ["titulo6", "Título 6"],
  ["codigo", "Código"],
];
const M = esquema.marks;

/** Convite no parágrafo vazio de uma nota nova. */
const convite = new Plugin({
  props: {
    decorations(estado) {
      const { doc } = estado;
      const so = doc.childCount === 1 && doc.firstChild!.type === esquema.nodes.paragraph && doc.firstChild!.childCount === 0;
      if (!so) return null;
      return DecorationSet.create(doc, [
        Decoration.node(0, doc.firstChild!.nodeSize, { class: "ed-convite", "data-convite": "Escreva aqui. Digite [[ para ligar a outra nota." }),
      ]);
    },
  },
});

const contarPalavras = (texto: string): number => texto.match(/[\p{L}\p{N}][\p{L}\p{N}'’-]*/gu)?.length ?? 0;

export function EditorTexto({ texto, ref, aoMudar, aoMudarLigacoes, aoPedirNota }: Props) {
  const lugar = useRef<HTMLDivElement>(null);
  const vista = useRef<EditorView | null>(null);
  const [estado, setEstado] = useState<EditorState | null>(null);
  const [site, setSite] = useState<string | null>(null);
  const mudou = useEffectEvent((novo: EditorState) => {
    aoMudar();
    aoMudarLigacoes(linksDoDocumento(novo.doc));
  });
  const pedirNota = useEffectEvent(() => aoPedirNota());
  const textoInicial = useRef(texto);

  useEffect(() => {
    const dom = lugar.current;
    if (dom === null) return;
    const doc = lerMarkdown(textoInicial.current);
    const view = new EditorView(
      { mount: dom },
      {
        state: EditorState.create({
          doc,
          plugins: [
            regrasDeDigitacao(() => pedirNota()),
            keymap(TECLAS),
            keymap(baseKeymap),
            history(),
            tableEditing(),
            convite,
          ],
        }),
        attributes: { role: "textbox", "aria-multiline": "true", "aria-label": "Texto da nota", spellcheck: "true", lang: "pt-BR" },
        dispatchTransaction(tr) {
          const novo = view.state.apply(tr);
          view.updateState(novo);
          setEstado(novo);
          if (tr.docChanged) mudou(novo);
        },
        handleDOMEvents: {
          mousedown(v, e) {
            const caixa = (e.target as Element).closest?.(".ed-caixa");
            if (!caixa) return false;
            e.preventDefault();
            const $pos = v.state.doc.resolve(v.posAtDOM(caixa.parentElement!, 0));
            for (let d = $pos.depth; d > 0; d--) {
              const no = $pos.node(d);
              if (no.type !== esquema.nodes.list_item) continue;
              v.dispatch(v.state.tr.setNodeMarkup($pos.before(d), undefined, { feito: !(no.attrs.feito as boolean) }));
              break;
            }
            return true;
          },
        },
        // Texto puro colado é lido como Markdown; com Ctrl+Shift+V entra como está.
        clipboardTextParser(colado, contexto, puro) {
          const partes = colado.replace(/\r\n?/gu, "\n");
          if (puro || contexto.parent.type.spec.code) {
            const nos = contexto.parent.type.spec.code
              ? [esquema.nodes.code_block!.create(null, partes === "" ? null : esquema.text(partes))]
              : partes.split(/\n+/u).map((l) => esquema.nodes.paragraph!.create(null, l === "" ? null : esquema.text(l)));
            return new Slice(esquema.nodes.doc!.create(null, nos).content, 1, 1);
          }
          const lido = lerMarkdown(partes).content;
          const linha = lido.childCount === 1 && lido.firstChild!.type === esquema.nodes.paragraph;
          return new Slice(lido, linha ? 1 : 0, linha ? 1 : 0);
        },
      },
    );
    vista.current = view;
    setEstado(view.state);
    aoMudarLigacoes(linksDoDocumento(doc));
    return () => {
      vista.current = null;
      view.destroy();
    };
  }, [aoMudarLigacoes]);
  useImperativeHandle(
    ref,
    () => ({
      obterTexto: () => (vista.current === null ? textoInicial.current : escreverMarkdown(vista.current.state.doc)),
      obterInicio: () => {
        let inicio = "";
        vista.current?.state.doc.descendants((no) => {
          if (inicio === "" && no.isTextblock) inicio = no.textContent.trim();
          return inicio === "";
        });
        return inicio;
      },
      vazio: () => {
        const doc = vista.current?.state.doc;
        return doc === undefined || (doc.textContent.trim() === "" && doc.childCount <= 1);
      },
      ligar: (alvo, titulo) => {
        const view = vista.current;
        if (view === null) return;
        ligarNota(alvo, titulo)(view.state, view.dispatch.bind(view));
        view.focus();
      },
    }),
    [],
  );

  const fazer = (comando: Command) => {
    const view = vista.current;
    if (view === null) return;
    comando(view.state, view.dispatch.bind(view), view);
    view.focus();
  };
  const pode = (comando: Command) => estado !== null && comando(estado);
  const botao = (nome: NomeIcone, rotulo: string, comando: Command, ativo?: boolean, tecla?: string) => (
    <button
      type="button"
      aria-label={rotulo}
      title={tecla ? `${rotulo} (${tecla})` : rotulo}
      aria-pressed={ativo}
      disabled={!pode(comando)}
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => fazer(comando)}
    >
      <Icone nome={nome} size={18} />
    </button>
  );
  const letra = (sinal: string, classe: string, rotulo: string, marca: MarkType, tecla: string) => (
    <button
      type="button"
      className={classe}
      aria-label={rotulo}
      title={`${rotulo} (${tecla})`}
      aria-pressed={estado !== null && marcaAtiva(estado, marca)}
      disabled={!pode(toggleMark(marca))}
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => fazer(toggleMark(marca))}
    >
      {sinal}
    </button>
  );
  const lista = estado === null ? null : listaAtual(estado);
  const naTabela = estado !== null && isInTable(estado);
  const emCodigo = estado?.selection.$from.parent.type.spec.code === true;
  const palavras = estado === null ? 0 : contarPalavras(estado.doc.textBetween(0, estado.doc.content.size, " ", " "));

  return (
    <div className="ed-texto">
      <div className="ed-ferramentas" role="toolbar" aria-label="Formatação">
        {botao("desfazer", "Desfazer", undo, undefined, "Ctrl+Z")}
        {botao("refazer", "Refazer", redo, undefined, "Ctrl+Y")}
        <span className="ed-divisa" />
        <select
          aria-label="Estilo do parágrafo"
          value={estado === null ? "texto" : blocoAtual(estado)}
          onChange={(e) => fazer(mudarBloco(e.target.value as TipoBloco))}
        >
          {BLOCOS.map(([valor, nome]) => (
            <option key={valor} value={valor}>
              {nome}
            </option>
          ))}
        </select>
        <span className="ed-divisa" />
        {letra("N", "ed-negrito", "Negrito", M.strong!, "Ctrl+B")}
        {letra("I", "ed-italico", "Itálico", M.em!, "Ctrl+I")}
        {letra("R", "ed-riscado", "Riscado", M.strike!, "Ctrl+Shift+X")}
        {letra("A", "ed-marcado", "Marca-texto", M.marca!, "Ctrl+Shift+H")}
        {botao("codigo", "Código na linha", toggleMark(M.code!), estado !== null && marcaAtiva(estado, M.code!), "Ctrl+E")}
        <span className="ed-divisa" />
        <button
          type="button"
          className="ed-ligar"
          title="Ligar a uma nota ([[)"
          disabled={emCodigo}
          onMouseDown={(e) => e.preventDefault()}
          onClick={aoPedirNota}
        >
          <Icone nome="documento" size={18} /> Ligar nota
        </button>
        <button
          type="button"
          aria-label="Link para site"
          title="Link para site"
          aria-pressed={estado !== null && linkAtual(estado) !== null}
          disabled={emCodigo}
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => setSite(estado === null ? "" : (linkAtual(estado)?.href ?? ""))}
        >
          <Icone nome="ligar" size={18} />
        </button>
        <span className="ed-divisa" />
        {botao("marcadores", "Lista com marcadores", alternarLista("marcadores"), lista === "marcadores", "Ctrl+Shift+8")}
        {botao("numerada", "Lista numerada", alternarLista("numerada"), lista === "numerada", "Ctrl+Shift+7")}
        {botao("tarefas", "Lista de tarefas", alternarLista("tarefas"), lista === "tarefas", "Ctrl+Shift+9")}
        {botao("citacao", "Citação", alternarCitacao, estado !== null && naCitacao(estado))}
        {botao("tabela", "Inserir tabela", inserirTabela())}
        {botao("menos", "Linha divisória", inserirRegua)}
        {naTabela && (
          <span className="ed-da-tabela" role="group" aria-label="Tabela">
            {(
              [
                ["+ linha", addRowAfter],
                ["+ coluna", addColumnAfter],
                ["− linha", deleteRow],
                ["− coluna", deleteColumn],
                ["Apagar tabela", deleteTable],
              ] as const
            ).map(([nome, comando]) => (
              <button key={nome} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => fazer(comando)}>
                {nome}
              </button>
            ))}
          </span>
        )}
      </div>
      <div
        className="ed-mesa"
        onMouseDown={(e) => {
          // Clique na mesa, fora do papel, leva o cursor ao fim do texto.
          if (e.target !== e.currentTarget) return;
          e.preventDefault();
          vista.current?.focus();
        }}
      >
        <div ref={lugar} className="ed-papel" />
      </div>
      <p className="ed-contagem">{palavras === 1 ? "1 palavra" : `${palavras.toLocaleString("pt-BR")} palavras`}</p>
      {site !== null && (
        <JanelaSite
          inicial={site}
          aoFechar={() => {
            setSite(null);
            vista.current?.focus();
          }}
          aoAplicar={(href) => {
            setSite(null);
            fazer(href === null ? tirarLink : ligarSite(href));
          }}
        />
      )}
    </div>
  );
}

function JanelaSite({
  inicial,
  aoAplicar,
  aoFechar,
}: {
  inicial: string;
  aoAplicar: (href: string | null) => void;
  aoFechar: () => void;
}) {
  const [valor, setValor] = useState(inicial);
  const [erro, setErro] = useState(false);
  const campo = useRef<HTMLInputElement>(null);
  useEffect(() => campo.current?.focus(), []);
  return (
    <div className="ed-janela" onPointerDown={(e) => e.target === e.currentTarget && aoFechar()}>
      <form
        className="ed-caixa-dialogo"
        role="dialog"
        aria-modal="true"
        aria-label="Link para site"
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Escape") aoFechar();
        }}
        onSubmit={(e) => {
          e.preventDefault();
          const t = valor.trim();
          const href = /^(?:https?:\/\/|mailto:)/iu.test(t) ? t : `https://${t}`;
          if (/\s/u.test(href) || !/^(?:https?:\/\/[^/]+\.[^/]+|https?:\/\/localhost|mailto:.+@)/iu.test(href)) setErro(true);
          else aoAplicar(href);
        }}
      >
        <label className="ed-busca">
          <Icone nome="ligar" size={18} />
          <span className="visually-hidden">Endereço do site</span>
          <input
            ref={campo}
            type="text"
            inputMode="url"
            placeholder="https://"
            value={valor}
            maxLength={2000}
            onChange={(e) => {
              setValor(e.target.value);
              setErro(false);
            }}
          />
        </label>
        {erro && (
          <p role="alert" className="aviso-erro">
            <Icone nome="erro" size={16} /> Escreva um endereço como https://exemplo.com.br
          </p>
        )}
        <div className="ed-dialogo-acoes">
          <button type="submit">Aplicar</button>
          {inicial !== "" && (
            <button type="button" className="ed-secundario" onClick={() => aoAplicar(null)}>
              Tirar o link
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
