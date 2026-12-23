// O documento do editor de texto: só o que existe em Markdown.
//
// O que o editor não sabe desenhar não some: um bloco vira `bruto` (o Markdown aparece e pode ser
// mudado como texto) e um pedaço de linha vira `cru`, os dois gravados de volta como estavam.
// Nenhum nó copia atributo de HTML colado nem cria `style`: a CSP o recusaria.

import { Schema, type DOMOutputSpec, type MarkSpec, type NodeSpec } from "prosemirror-model";
import { tableNodes } from "prosemirror-tables";

const tabela = tableNodes({ tableGroup: "block", cellContent: "paragraph", cellAttributes: {} });

const nodes: Record<string, NodeSpec> = {
  doc: { content: "block+" },
  paragraph: {
    content: "inline*",
    group: "block",
    parseDOM: [{ tag: "p" }],
    toDOM: () => ["p", 0],
  },
  heading: {
    attrs: { nivel: { default: 1 } },
    content: "inline*",
    group: "block",
    defining: true,
    parseDOM: [1, 2, 3, 4, 5, 6].map((nivel) => ({ tag: `h${nivel}`, attrs: { nivel } })),
    toDOM: (no) => [`h${no.attrs.nivel as number}`, 0],
  },
  blockquote: {
    content: "block+",
    group: "block",
    defining: true,
    parseDOM: [{ tag: "blockquote" }],
    toDOM: () => ["blockquote", 0],
  },
  bullet_list: {
    content: "list_item+",
    group: "block",
    parseDOM: [{ tag: "ul" }],
    toDOM: () => ["ul", 0],
  },
  ordered_list: {
    attrs: { inicio: { default: 1 } },
    content: "list_item+",
    group: "block",
    parseDOM: [{ tag: "ol", getAttrs: (dom) => ({ inicio: Number(dom.getAttribute("start") ?? 1) || 1 }) }],
    toDOM: (no) => (no.attrs.inicio === 1 ? ["ol", 0] : ["ol", { start: String(no.attrs.inicio) }, 0]),
  },
  list_item: {
    // `null`: item comum; `true`/`false`: tarefa feita ou por fazer.
    attrs: { feito: { default: null } },
    content: "paragraph block*",
    defining: true,
    parseDOM: [
      {
        tag: "li",
        getAttrs: (dom) => {
          const feito = dom.getAttribute("data-feito");
          return { feito: feito === null ? null : feito === "true" };
        },
      },
    ],
    toDOM: (no): DOMOutputSpec => {
      const feito = no.attrs.feito as boolean | null;
      if (feito === null) return ["li", 0];
      return [
        "li",
        { "data-feito": String(feito) },
        [
          "span",
          { class: "ed-caixa", contenteditable: "false", role: "checkbox", "aria-checked": String(feito), "aria-label": "Tarefa feita" },
        ],
        ["div", { class: "ed-tarefa" }, 0],
      ];
    },
  },
  code_block: {
    attrs: { linguagem: { default: "" } },
    content: "text*",
    marks: "",
    group: "block",
    code: true,
    defining: true,
    parseDOM: [{ tag: "pre", preserveWhitespace: "full" }],
    toDOM: (no) => ["pre", no.attrs.linguagem ? { "data-linguagem": String(no.attrs.linguagem) } : {}, ["code", 0]],
  },
  bruto: {
    content: "text*",
    marks: "",
    group: "block",
    code: true,
    defining: true,
    parseDOM: [{ tag: "pre[data-bruto]", preserveWhitespace: "full", priority: 60 }],
    toDOM: () => ["pre", { "data-bruto": "", class: "ed-bruto", title: "Trecho em Markdown puro" }, ["code", 0]],
  },
  horizontal_rule: {
    group: "block",
    parseDOM: [{ tag: "hr" }],
    toDOM: () => ["hr"],
  },
  ...tabela,
  text: { group: "inline" },
  hard_break: {
    // `suave`: quebra simples do arquivo, sem os dois espaços; volta como estava.
    attrs: { suave: { default: false } },
    inline: true,
    group: "inline",
    selectable: false,
    parseDOM: [{ tag: "br" }],
    toDOM: () => ["br"],
  },
  nota_link: {
    attrs: { alvo: {}, rotulo: { default: "" } },
    inline: true,
    group: "inline",
    atom: true,
    parseDOM: [
      {
        tag: "span[data-alvo]",
        getAttrs: (dom) => ({ alvo: dom.getAttribute("data-alvo") ?? "", rotulo: dom.getAttribute("data-rotulo") ?? "" }),
      },
    ],
    toDOM: (no) => [
      "span",
      { class: "ed-nota", "data-alvo": String(no.attrs.alvo), "data-rotulo": String(no.attrs.rotulo) },
      nomeDoLink(String(no.attrs.alvo), String(no.attrs.rotulo)),
    ],
    leafText: (no) => nomeDoLink(String(no.attrs.alvo), String(no.attrs.rotulo)),
  },
  cru: {
    attrs: { texto: {} },
    inline: true,
    group: "inline",
    atom: true,
    parseDOM: [{ tag: "code[data-cru]", getAttrs: (dom) => ({ texto: dom.getAttribute("data-cru") ?? "" }), priority: 60 }],
    toDOM: (no) => ["code", { class: "ed-cru", "data-cru": String(no.attrs.texto) }, String(no.attrs.texto)],
    leafText: (no) => String(no.attrs.texto),
  },
};

const marks: Record<string, MarkSpec> = {
  link: {
    attrs: { href: {}, titulo: { default: "" } },
    inclusive: false,
    parseDOM: [
      {
        tag: "a[href]",
        getAttrs: (dom) => {
          const href = dom.getAttribute("href") ?? "";
          return /^(?:https?:\/\/|mailto:)/iu.test(href) ? { href, titulo: "" } : false;
        },
      },
    ],
    // Sem `href` no DOM: clicar num link dentro do editor posiciona o cursor, não navega.
    toDOM: (m) => ["span", { class: "ed-link", title: String(m.attrs.href) }, 0],
  },
  strong: {
    parseDOM: [{ tag: "strong" }, { tag: "b" }, { style: "font-weight", getAttrs: (v) => /^(?:bold|[6-9]00)$/u.test(v) && null }],
    toDOM: () => ["strong", 0],
  },
  em: { parseDOM: [{ tag: "em" }, { tag: "i" }, { style: "font-style=italic" }], toDOM: () => ["em", 0] },
  strike: {
    parseDOM: [{ tag: "s" }, { tag: "del" }, { style: "text-decoration=line-through" }],
    toDOM: () => ["s", 0],
  },
  marca: { parseDOM: [{ tag: "mark" }], toDOM: () => ["mark", 0] },
  code: { code: true, excludes: "strong em strike marca code", parseDOM: [{ tag: "code" }], toDOM: () => ["code", 0] },
};

/** O que se lê num link entre notas: o rótulo ou, sem ele, o nome da nota sem a pasta. */
export function nomeDoLink(alvo: string, rotulo: string): string {
  if (rotulo !== "") return rotulo;
  const [nota = "", ...secao] = alvo.split("#");
  const nome = nota.split("/").at(-1) ?? nota;
  return [nome, ...secao].filter((p) => p !== "").join(" › ");
}

export const esquema = new Schema({ nodes, marks });
