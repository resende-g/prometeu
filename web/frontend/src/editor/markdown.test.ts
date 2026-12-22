import type { Mark, Node as No } from "prosemirror-model";
import { describe, expect, it } from "vitest";
import { aleatorio } from "../universo/cena";
import { esquema } from "./esquema";
import { escreverMarkdown, lerMarkdown, linksDoDocumento } from "./markdown";

const N = esquema.nodes;
const M = esquema.marks;
const ida = (texto: string) => escreverMarkdown(lerMarkdown(texto));

describe("Markdown que volta igual", () => {
  it.each([
    "Um parágrafo simples.\n",
    "# Título\n\n## Outro\n\nTexto com **negrito**, _itálico_, ~~riscado~~, ==marca== e `código`.\n",
    "- um\n- dois\n  - dentro\n  - mais\n- três\n",
    "3. três\n4. quatro\n",
    "- [ ] por fazer\n- [x] feito\n",
    "> citação\n>\n> segunda parte\n",
    "```python\nx = 1\n\n# não é título\n```\n",
    "| A | B |\n| --- | --- |\n| 1 | [[nota\\|rótulo]] |\n| a \\| b | <br> |\n",
    "Veja [[Minha nota]] e [[pasta/Outra#Seção|a outra]].\n",
    "[site](https://exemplo.test/a?b=c) e https://exemplo.test/solto.\n",
    "linha um\nlinha dois  \nlinha três\n",
    "a\n\n---\n\nb\n",
    "Parágrafo com âncora ^p-0001\n",
    "Rodapé[^1] e imagem ![x](y.png) e ![[anexo.png|300]].\n\n[^1]: a nota\n",
    "Conta $a_b*c$ e comentário %%some daqui%% e <u>html</u>.\n",
    "R$ 10 e R$ 20, a_b_c, 2 * 3, #tag e #outra/tag.\n",
    "**a _b_** e _c **d**_\n",
    "- item\n\n  segundo parágrafo\n\n  ```\n  código\n  ```\n- outro\n",
  ])("%j", (texto) => {
    expect(ida(texto)).toBe(texto);
  });

  it("o que o editor não desenha fica em Markdown puro, sem perder nada", () => {
    for (const texto of [
      "> [!warning] Cuidado\n> texto do destaque\n",
      "<table>\n<tr><td colspan=\"2\">x</td></tr>\n</table>\n",
      "| a | b |\n| :-- | --: |\n| 1 | 2 |\n",
      "$$\n\\int_a^b x\n$$\n",
      "%%\ncomentário\nlongo\n%%\n",
      "Título\n===\n",
      "    código recuado\n",
    ]) {
      expect(lerMarkdown(texto).firstChild!.type.name).toBe("bruto");
      expect(ida(texto)).toBe(texto);
    }
  });

  it("texto digitado que parece sintaxe continua sendo texto", () => {
    for (const texto of [
      "# não é título", "- não é lista", "1. nem esta", "> nem citação", "*asteriscos*", "a **b", "[x](y)", "[[x]]",
      "`crase`", "---", "```", "~~~", "<b>", "&amp;", "\\*", "%%x%%", "$x$", "fim ^abc", "==", "+ a", "[^1]", "- [ ] x", "===", "^so",
      "_a_", "snake_case e __init__", "https://a.test/b_c_",
    ]) {
      const doc = N.doc!.create(null, N.paragraph!.create(null, esquema.text(texto)));
      const volta = lerMarkdown(escreverMarkdown(doc));
      expect(volta.childCount, texto).toBe(1);
      expect(volta.firstChild!.type.name, texto).toBe("paragraph");
      expect(volta.textContent, texto).toBe(texto);
      volta.descendants((no) => {
        expect(no.isText ? no.marks.filter((m) => m.type !== M.link).length : 0, texto).toBe(0);
      });
    }
  });

  it("links do documento, sem repetir e sem a seção", () => {
    expect(linksDoDocumento(lerMarkdown("[[a/B#x]] [[a/B]] [[C|c]]"))).toEqual([
      { alvo: "a/B", nome: "B" },
      { alvo: "C", nome: "C" },
    ]);
  });
});

// --- documentos sorteados: escrever e ler devolve o mesmo documento --------------------------------

function sortear(semente: number): No {
  const r = aleatorio(semente);
  const um = <T,>(lista: readonly T[]): T => lista[Math.floor(r() * lista.length)]!;
  const PEDACOS = [
    "casa", " ", "a b", "*", "_", "**", "x_y", "#tag", "# ", "- ", "1. ", ">", "[", "]", "(z)", "|", "`", "\\", "~", "==",
    "$", "%", "&", "<", "ção", "!", "2", ".", "^z", "fim", ":", "…", " e ", "[[", "]]", "/",
  ];
  const texto = () => Array.from({ length: 1 + Math.floor(r() * 4) }, () => um(PEDACOS)).join("");
  const marcas = (): Mark[] => {
    let conjunto: readonly Mark[] = [];
    if (r() < 0.12) return [M.code!.create()];
    for (const m of [M.strong!, M.em!, M.strike!, M.marca!]) if (r() < 0.2) conjunto = m.create().addToSet(conjunto);
    if (r() < 0.1) conjunto = M.link!.create({ href: "https://a.test/x", titulo: "" }).addToSet(conjunto);
    return [...conjunto];
  };
  const linha = (): No[] => {
    const nos = Array.from({ length: 1 + Math.floor(r() * 4) }, (): No => {
      const s = r();
      if (s < 0.08) return N.nota_link!.create({ alvo: "pasta/nota", rotulo: um(["", "rótulo"]) });
      return esquema.text(texto(), marcas());
    });
    return [esquema.text("a"), ...nos, esquema.text("z")];
  };
  const bloco = (fundo: number): No => {
    const s = r();
    if (s < 0.4 || fundo > 2) return N.paragraph!.create(null, linha());
    if (s < 0.5) return N.heading!.create({ nivel: 1 + Math.floor(r() * 6) }, linha());
    if (s < 0.6) return N.blockquote!.create(null, blocos(fundo + 1));
    if (s < 0.68) return N.code_block!.create({ linguagem: um(["", "js"]) }, esquema.text(um(["a\nb", "```\nx", "  z", "# t\n\n- i"])));
    if (s < 0.74) return N.horizontal_rule!.create();
    if (s < 0.82) {
      const cel = (t: string) => N[t]!.create(null, N.paragraph!.create(null, linha()));
      return N.table!.create(null, [
        N.table_row!.create(null, [cel("table_header"), cel("table_header")]),
        N.table_row!.create(null, [cel("table_cell"), cel("table_cell")]),
      ]);
    }
    const tarefa = r() < 0.4;
    const item = () =>
      N.list_item!.create({ feito: tarefa ? r() < 0.5 : null }, [
        N.paragraph!.create(null, linha()),
        ...(r() < 0.35 ? blocos(fundo + 1) : []),
      ]);
    return r() < 0.5
      ? N.bullet_list!.create(null, [item(), item()])
      : N.ordered_list!.create({ inicio: um([1, 1, 7]) }, [item(), item()]);
  };
  // Duas listas do mesmo tipo em seguida são uma só em Markdown.
  const blocos = (fundo: number): No[] => {
    const saida: No[] = [];
    for (let i = 0; i < 1 + Math.floor(r() * 3); i++) {
      const b = bloco(fundo);
      if (saida.at(-1)?.type.name.endsWith("_list") && b.type === saida.at(-1)!.type) continue;
      saida.push(b);
    }
    return saida;
  };
  return N.doc!.create(null, blocos(0));
}

/** Espaço na borda de ênfase muda de lado (é a regra do Markdown): compara o que se vê. */
function visto(doc: No): string {
  const linhas: string[] = [];
  doc.descendants((no, _p, pai) => {
    if (no.isTextblock) linhas.push(`${pai?.type.name}/${no.type.name}:`);
    if (no.isText || no.isLeaf) {
      for (const c of no.isText ? no.text! : no.type.name + JSON.stringify(no.attrs)) {
        const m = /\s/u.test(c) ? "" : no.marks.map((x) => x.type.name).sort().join("+");
        linhas[linhas.length - 1] = `${linhas.at(-1) ?? ""}${c}${m && `{${m}}`}`;
      }
    }
  });
  return linhas.join("\n").replace(/[ \t]+/gu, " ");
}

describe("comentário e título de link", () => {
  const volta = (t: string) => escreverMarkdown(lerMarkdown(t)).trimEnd();

  it("comentário HTML de várias linhas no meio do parágrafo continua comentário", () => {
    for (const t of ["a <!-- **x**\ny --> b", "> a <!-- x\n> y --> b", "- a <!-- x\n  y --> b"]) expect(volta(t)).toBe(t);
    expect(lerMarkdown("a <!-- x\ny --> b").firstChild!.child(1).type.name).toBe("cru");
  });

  it("título entre aspas simples ou parênteses vira aspas duplas, sem desfazer o link", () => {
    expect(volta("[a](http://x.y 'di\"z')")).toBe('[a](http://x.y "di\\"z")');
    expect(volta("[a](http://x.y (diz))")).toBe('[a](http://x.y "diz")');
  });
});

describe("entrada hostil", () => {
  it("não trava nem estoura a pilha, e não perde texto", () => {
    const inicio = performance.now();
    for (const t of ["*a ", "**a", "[", "[[", "![", "`a``", "==a", "%%", "> ", "<b>", "_a", "- ", "|a", "[^1]", "[a](", "<!-- a", "[a](b (", "$a", "a*"]) {
      for (const texto of [t.repeat(3_000), `${t}\n`.repeat(1_000)]) {
        const volta = escreverMarkdown(lerMarkdown(texto));
        expect(volta.match(/a/gu)?.length ?? 0).toBeGreaterThanOrEqual(texto.match(/a/gu)?.length ?? 0);
      }
    }
    lerMarkdown(`${">".repeat(3000)} x`);
    lerMarkdown(Array.from({ length: 300 }, (_, i) => `${"  ".repeat(i)}- x`).join("\n"));
    expect(performance.now() - inicio).toBeLessThan(15_000);
  }, 30_000);
});

describe("documentos sorteados", () => {
  it("nenhum caractere se perde e a gravação é estável", () => {
    let iguais = 0;
    const perdas: string[] = [];
    const total = 1500;
    for (let s = 1; s <= total; s++) {
      const doc = sortear(s);
      const texto = escreverMarkdown(doc);
      const volta = lerMarkdown(texto);
      const letras = (t: string) => t.replace(/\s+/gu, "");
      const [antes, depois] = [doc, volta].map((d) => letras(d.textBetween(0, d.content.size, " ")));
      if (antes !== depois) perdas.push(`semente ${s}\n${texto}\nera  ${antes}\nleu  ${depois}`);
      if (visto(volta) === visto(doc)) iguais++;
    }
    expect(perdas.sort((a, b) => a.length - b.length).slice(0, 4)).toEqual([]);
    expect(iguais / total).toBeGreaterThan(0.97);
  });
});
