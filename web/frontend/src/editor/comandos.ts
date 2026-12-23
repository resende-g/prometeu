// Comandos do editor de texto sobre o ProseMirror.

import { baseKeymap, chainCommands, exitCode, setBlockType, toggleMark, wrapIn, lift } from "prosemirror-commands";
import { redo, undo } from "prosemirror-history";
import {
  InputRule,
  inputRules,
  textblockTypeInputRule,
  undoInputRule,
  wrappingInputRule,
} from "prosemirror-inputrules";
import type { MarkType, Node as No, NodeType } from "prosemirror-model";
import { liftListItem, sinkListItem, splitListItem, wrapInList } from "prosemirror-schema-list";
import { TextSelection, type Command, type EditorState } from "prosemirror-state";
import { goToNextCell, isInTable } from "prosemirror-tables";
import { esquema } from "./esquema";

const N = esquema.nodes;
const M = esquema.marks;

export type TipoLista = "marcadores" | "numerada" | "tarefas";
export type TipoBloco = "texto" | "codigo" | `titulo${1 | 2 | 3 | 4 | 5 | 6}`;

function ancestral(estado: EditorState, serve: (no: No) => boolean): { no: No; pos: number } | null {
  const { $from } = estado.selection;
  for (let d = $from.depth; d > 0; d--) if (serve($from.node(d))) return { no: $from.node(d), pos: $from.before(d) };
  return null;
}

const ehLista = (no: No) => no.type === N.bullet_list || no.type === N.ordered_list;

export function listaAtual(estado: EditorState): TipoLista | null {
  const lista = ancestral(estado, ehLista);
  if (lista === null) return null;
  if (lista.no.type === N.ordered_list) return "numerada";
  const item = ancestral(estado, (no) => no.type === N.list_item);
  return item !== null && item.no.attrs.feito !== null ? "tarefas" : "marcadores";
}

export function blocoAtual(estado: EditorState): TipoBloco {
  const { parent } = estado.selection.$from;
  if (parent.type === N.heading) return `titulo${parent.attrs.nivel as 1}`;
  return parent.type === N.code_block || parent.type === N.bruto ? "codigo" : "texto";
}

export function marcaAtiva(estado: EditorState, marca: MarkType): boolean {
  const { from, to, empty, $from } = estado.selection;
  return empty ? marca.isInSet(estado.storedMarks ?? $from.marks()) !== undefined : estado.doc.rangeHasMark(from, to, marca);
}

export const naCitacao = (estado: EditorState): boolean =>
  ancestral(estado, (no) => no.type === N.blockquote) !== null;

export function mudarBloco(tipo: TipoBloco): Command {
  if (tipo === "texto") return setBlockType(N.paragraph!);
  if (tipo === "codigo") return setBlockType(N.code_block!);
  return setBlockType(N.heading!, { nivel: Number(tipo.slice(6)) });
}

export const alternarCitacao: Command = (estado, despachar, view) =>
  naCitacao(estado) ? lift(estado, despachar) : wrapIn(N.blockquote!)(estado, despachar, view);

/** Liga, troca ou desliga a lista na seleção. */
export function alternarLista(tipo: TipoLista): Command {
  const no: NodeType = tipo === "numerada" ? N.ordered_list! : N.bullet_list!;
  const feito = tipo === "tarefas" ? false : null;
  return (estado, despachar, view) => {
    const atual = listaAtual(estado);
    if (atual === tipo) return liftListItem(N.list_item!)(estado, despachar);
    const lista = ancestral(estado, ehLista);
    if (lista !== null) {
      if (despachar) {
        const tr = estado.tr.setNodeMarkup(lista.pos, no);
        lista.no.forEach((_, desvio) => tr.setNodeMarkup(lista.pos + 1 + desvio, undefined, { feito }));
        despachar(tr);
      }
      return true;
    }
    if (!wrapInList(no)(estado)) return false;
    if (!despachar) return true;
    return wrapInList(no)(
      estado,
      (tr) => {
        if (feito !== null) {
          tr.doc.nodesBetween(tr.selection.from, tr.selection.to, (n, pos) => {
            if (n.type === N.list_item) tr.setNodeMarkup(pos, undefined, { feito });
          });
        }
        despachar(tr);
      },
      view,
    );
  };
}

export const alternarFeito: Command = (estado, despachar) => {
  const item = ancestral(estado, (no) => no.type === N.list_item);
  if (item === null || item.no.attrs.feito === null) return false;
  despachar?.(estado.tr.setNodeMarkup(item.pos, undefined, { feito: !(item.no.attrs.feito as boolean) }));
  return true;
};

const novoItem: Command = (estado, despachar, view) => {
  const item = ancestral(estado, (no) => no.type === N.list_item);
  const feito = item?.no.attrs.feito === null || item === null ? null : false;
  return splitListItem(N.list_item!, { feito })(estado, despachar, view);
};

const quebra: Command = (estado, despachar) => {
  if (!estado.selection.$from.parent.inlineContent || estado.selection.$from.parent.type.spec.code) return false;
  despachar?.(estado.tr.replaceSelectionWith(N.hard_break!.create()).scrollIntoView());
  return true;
};

const recuarCodigo: Command = (estado, despachar) => {
  if (!estado.selection.$from.parent.type.spec.code) return false;
  despachar?.(estado.tr.insertText("  "));
  return true;
};

/** Na célula, Enter não divide a célula: passa para a linha de baixo do texto. */
const enterNaCelula: Command = (estado, despachar, view) => (isInTable(estado) ? quebra(estado, despachar, view) : false);

export function inserirTabela(linhas = 3, colunas = 3): Command {
  return (estado, despachar) => {
    if (isInTable(estado)) return false;
    const celula = (tipo: NodeType) => tipo.create(null, N.paragraph!.create());
    const linha = (tipo: NodeType) => N.table_row!.create(null, Array.from({ length: colunas }, () => celula(tipo)));
    const tabela = N.table!.create(null, [
      linha(N.table_header!),
      ...Array.from({ length: linhas - 1 }, () => linha(N.table_cell!)),
    ]);
    if (despachar) {
      const tr = estado.tr.replaceSelectionWith(tabela);
      const de = tr.mapping.map(estado.selection.from, -1);
      // Um parágrafo depois da tabela, para dar onde continuar escrevendo.
      tr.setSelection(TextSelection.near(tr.doc.resolve(Math.min(de + 1, tr.doc.content.size))));
      if (tr.doc.lastChild?.type === N.table) tr.insert(tr.doc.content.size, N.paragraph!.create());
      despachar(tr.scrollIntoView());
    }
    return true;
  };
}

export const inserirRegua: Command = (estado, despachar) => {
  if (despachar) {
    const tr = estado.tr.replaceSelectionWith(N.horizontal_rule!.create());
    if (tr.doc.lastChild?.type === N.horizontal_rule) tr.insert(tr.doc.content.size, N.paragraph!.create());
    despachar(tr.setSelection(TextSelection.near(tr.doc.resolve(tr.selection.to))).scrollIntoView());
  }
  return true;
};

export function ligarNota(alvo: string, titulo: string): Command {
  return (estado, despachar) => {
    const { from, to, $from } = estado.selection;
    if ($from.parent.type.spec.code) return false;
    const escolhido = estado.doc.textBetween(from, to, " ").replace(/[[\]|\n]/gu, " ").trim();
    const nome = alvo.split("/").at(-1);
    const rotulo = escolhido !== "" ? escolhido : nome === titulo ? "" : titulo.replace(/[[\]|]/gu, " ");
    despachar?.(estado.tr.replaceSelectionWith(N.nota_link!.create({ alvo, rotulo }), false).scrollIntoView());
    return true;
  };
}

/** O link externo sob o cursor, com onde começa e termina. */
export function linkAtual(estado: EditorState): { de: number; ate: number; href: string } | null {
  const { $from, from, to, empty } = estado.selection;
  let achado: { de: number; ate: number; href: string } | null = null;
  const [de, ate] = empty ? [$from.start(), $from.end()] : [from, to];
  if (!$from.parent.inlineContent) return null;
  estado.doc.nodesBetween(de, ate, (no, pos) => {
    const m = M.link!.isInSet(no.marks);
    if (!m) return;
    const fim = pos + no.nodeSize;
    if (achado !== null && achado.ate === pos && achado.href === m.attrs.href) achado = { ...achado, ate: fim };
    else if (achado === null || (empty && achado.ate < from)) achado = { de: pos, ate: fim, href: String(m.attrs.href) };
  });
  const a = achado as { de: number; ate: number; href: string } | null;
  return a !== null && a.de <= to && a.ate >= from ? a : null;
}

export function ligarSite(href: string): Command {
  return (estado, despachar) => {
    const marca = M.link!.create({ href, titulo: "" });
    const antigo = linkAtual(estado);
    const { from, to, empty } = estado.selection;
    const [de, ate] = antigo ? [antigo.de, antigo.ate] : [from, to];
    const tr = estado.tr;
    if (!antigo && empty) tr.replaceSelectionWith(esquema.text(href, [marca]), false);
    else tr.removeMark(de, ate, M.link).addMark(de, ate, marca);
    despachar?.(tr.scrollIntoView());
    return true;
  };
}

export const tirarLink: Command = (estado, despachar) => {
  const antigo = linkAtual(estado);
  if (antigo === null) return false;
  despachar?.(estado.tr.removeMark(antigo.de, antigo.ate, M.link));
  return true;
};

export const TECLAS: Record<string, Command> = {
  "Mod-z": undo,
  "Mod-y": redo,
  "Mod-Shift-z": redo,
  "Mod-b": toggleMark(M.strong!),
  "Mod-i": toggleMark(M.em!),
  "Mod-e": toggleMark(M.code!),
  "Mod-Shift-x": toggleMark(M.strike!),
  "Mod-Shift-h": toggleMark(M.marca!),
  "Mod-Alt-0": mudarBloco("texto"),
  "Mod-Alt-1": mudarBloco("titulo1"),
  "Mod-Alt-2": mudarBloco("titulo2"),
  "Mod-Alt-3": mudarBloco("titulo3"),
  "Mod-Shift-7": alternarLista("numerada"),
  "Mod-Shift-8": alternarLista("marcadores"),
  "Mod-Shift-9": alternarLista("tarefas"),
  Backspace: undoInputRule,
  "Shift-Enter": chainCommands(exitCode, quebra),
  "Mod-Enter": chainCommands(exitCode, alternarFeito),
  Enter: chainCommands(novoItem, enterNaCelula),
  Tab: chainCommands(goToNextCell(1), sinkListItem(N.list_item!), recuarCodigo),
  "Shift-Tab": chainCommands(goToNextCell(-1), liftListItem(N.list_item!)),
};
export { baseKeymap };

function regraDeMarca(regra: RegExp, marca: MarkType): InputRule {
  return new InputRule(regra, (estado, achado, de, ate) => {
    const texto = achado[2]!;
    const inicio = de + achado[1]!.length;
    if (estado.doc.resolve(de).parent.type.spec.code) return null;
    return estado.tr.replaceWith(inicio, ate, esquema.text(texto, [marca.create()])).removeStoredMark(marca);
  });
}

/** O que se digita em Markdown vira formatação na hora; `[[` abre a busca de notas. */
export function regrasDeDigitacao(aoAbrirNotas: () => void) {
  return inputRules({
    rules: [
      textblockTypeInputRule(/^(#{1,6})\s$/u, N.heading!, (m) => ({ nivel: m[1]!.length })),
      textblockTypeInputRule(/^```([\w+-]*)\s$/u, N.code_block!, (m) => ({ linguagem: m[1] ?? "" })),
      wrappingInputRule(/^\s*>\s$/u, N.blockquote!),
      new InputRule(/^\[([ xX]?)\]\s$/u, (estado, m, de, ate) => {
        const item = ancestral(estado, (no) => no.type === N.list_item);
        const feito = /x/iu.test(m[1]!);
        if (item !== null) return estado.tr.setNodeMarkup(item.pos, undefined, { feito }).delete(de, ate);
        const tr = estado.tr.delete(de, ate);
        const faixa = tr.doc.resolve(tr.selection.from).blockRange();
        return faixa === null ? null : tr.wrap(faixa, [{ type: N.bullet_list! }, { type: N.list_item!, attrs: { feito } }]);
      }),
      wrappingInputRule(/^\s*([-+*])\s$/u, N.bullet_list!),
      wrappingInputRule(
        /^(\d{1,9})[.)]\s$/u,
        N.ordered_list!,
        (m) => ({ inicio: Number(m[1]) }),
        (m, no) => no.childCount + (no.attrs.inicio as number) === Number(m[1]),
      ),
      new InputRule(/^(?:---|\*\*\*)$/u, (estado, _m, de, ate) => {
        const $de = estado.doc.resolve(de);
        if ($de.parent.type !== N.paragraph || ate !== $de.end()) return null;
        return estado.tr.replaceWith($de.before(), $de.after(), [N.horizontal_rule!.create(), N.paragraph!.create()]);
      }),
      regraDeMarca(/(^|[^*])\*\*([^*\s](?:[^*]*[^*\s])?)\*\*$/u, M.strong!),
      regraDeMarca(/(^|[^*\p{L}\p{N}])\*([^*\s](?:[^*]*[^*\s])?)\*$/u, M.em!),
      regraDeMarca(/(^|[^_\p{L}\p{N}])_([^_\s](?:[^_]*[^_\s])?)_$/u, M.em!),
      regraDeMarca(/(^|[^~])~~([^~\s](?:[^~]*[^~\s])?)~~$/u, M.strike!),
      regraDeMarca(/(^|[^=])==([^=\s](?:[^=]*[^=\s])?)==$/u, M.marca!),
      regraDeMarca(/(^|[^`])`([^`]+)`$/u, M.code!),
      new InputRule(/\[\[$/u, (estado, _m, de, ate) => {
        if (estado.doc.resolve(de).parent.type.spec.code) return null;
        queueMicrotask(aoAbrirNotas);
        return estado.tr.delete(de, ate);
      }),
    ],
  });
}
