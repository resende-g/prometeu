// @vitest-environment node
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PainelMarkdown, lerMarkdown, type LinkDaNota } from "./PainelMarkdown";

interface Payload {
  nome: string;
  texto: string;
}

const CORPUS: Payload[] = (
  JSON.parse(
    readFileSync(
      fileURLToPath(new URL("../../../../tests/fixtures/xss/corpus.json", import.meta.url)),
      "utf-8",
    ),
  ) as { payloads: Payload[] }
).payloads;

const TAGS_PERMITIDAS = new Set([
  "article", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "strong", "em",
  "code", "pre", "a", "blockquote", "br", "hr", "div", "section", "span",
  "del", "mark", "sup", "table", "thead", "tbody", "tr", "th", "td",
]);
const ATRIBUTOS_PERMITIDOS = new Set([
  "href", "target", "rel", "class", "aria-label", "role", "id", "scope", "colspan", "rowspan", "start",
]);
// Controles bidi: LRE..RLO, LRI..PDI, LRM, RLM, ALM.
const BIDI = /[\u202A-\u202E\u2066-\u2069\u200E\u200F\u061C]/u;

function renderizar(texto: string, titulo = "Nota"): string {
  return renderToStaticMarkup(<PainelMarkdown titulo={titulo} texto={texto} />);
}

function tags(html: string): { nome: string; atributos: string[] }[] {
  const achadas: { nome: string; atributos: string[] }[] = [];
  for (const m of html.matchAll(/<\/?([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^\s=>/]+(?:="[^"]*")?)*)\s*\/?>/g)) {
    const atributos = [...m[2]!.replace(/="[^"]*"/g, "").matchAll(/\s+([^\s=>/]+)/g)].map((a) => a[1]!.toLowerCase());
    achadas.push({ nome: m[1]!.toLowerCase(), atributos });
  }
  return achadas;
}

describe("PainelMarkdown — corpus XSS", () => {
  it("o corpus existe e é não trivial", () => {
    expect(CORPUS.length).toBeGreaterThanOrEqual(20);
  });

  for (const { nome, texto } of CORPUS) {
    it(`não executa nem emite marcação perigosa: ${nome}`, () => {
      const html = renderizar(texto, texto);
      for (const t of tags(html)) {
        expect(TAGS_PERMITIDAS.has(t.nome), `tag proibida <${t.nome}>`).toBe(true);
        for (const a of t.atributos) {
          expect(ATRIBUTOS_PERMITIDOS.has(a), `atributo proibido ${a}`).toBe(true);
        }
      }
      expect(html).not.toMatch(/href="\s*(javascript|data|vbscript):/i);
      // src= e style= como TEXTO escapado são inofensivos; o que importa é não haver atributo
      // (verificado acima pela lista de atributos permitidos de cada tag).
      expect(html).not.toMatch(/<\s*(script|img|svg|iframe|meta|object|embed|style)/i);
      expect(BIDI.test(html)).toBe(false);
    });
  }
});

describe("PainelMarkdown — HTML bruto desligado", () => {
  it("exibe HTML do documento como texto escapado", () => {
    const html = renderizar("<script>alert(1)</script>");
    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(html).not.toContain("<script");
  });

  it("escapa o HTML de atributo de evento como texto", () => {
    const html = renderizar("<img src=x onerror=alert(1)>");
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;");
    expect(tags(html).some((t) => t.nome === "img")).toBe(false);
  });

  it("o título é texto, nunca marcação", () => {
    const html = renderizar("corpo", "<script>alert(1)</script>");
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script");
  });

  it("código em bloco mantém o HTML como texto", () => {
    const html = renderizar("```\n<b>x</b>\n```");
    expect(html).toContain("<pre");
    expect(html).toContain("&lt;b&gt;x&lt;/b&gt;");
  });
});

describe("PainelMarkdown — Markdown básico", () => {
  it("renderiza título, ênfase, listas e código inline", () => {
    const html = renderizar("# Título\n\num **forte** e *ênfase* e `cod`\n\n- a\n- b\n\n1. um\n2. dois");
    expect(html).toContain("<strong>forte</strong>");
    expect(html).toContain("<em>ênfase</em>");
    expect(html).toContain("<code>cod</code>");
    expect(html).toContain("<ul");
    expect(html).toContain("<ol");
    expect((html.match(/<li/g) ?? []).length).toBe(4);
    expect(html).toContain("<h3");
  });

  it("cada nível de título guarda o seu tamanho e o repetido do alto sai", () => {
    const html = renderizar("# Nota\n\n## Um\n\n#### Dois ^h-1");
    expect((html.match(/>Nota</g) ?? []).length).toBe(1);
    expect(html).toContain('<h4 id="secao-1" class="nivel-2">Um</h4>');
    expect(html).toContain('<h6 id="secao-2" class="nivel-4">Dois</h6>');
  });

  it("listas aninhadas, tarefas e numeração que não começa em 1", () => {
    const html = renderizar("- a\n  - filho\n    - neto\n- [x] feito\n- [ ] falta\n\n3. três\n4. quatro");
    expect(html).toMatch(/<li>a<ul><li>filho<ul><li>neto<\/li><\/ul><\/li><\/ul><\/li>/);
    expect(html).toContain('aria-label="Feito"');
    expect(html).toContain('aria-label="A fazer"');
    expect(html).toContain('<ol start="3"><li>três</li><li>quatro</li></ol>');
  });

  it("tabela com alinhamento, barra escapada e marcas na célula", () => {
    const html = renderizar("| A | B |\n|---|--:|\n| **x** | y \\| z |");
    expect(html).toContain('<th scope="col" class="a-direita">B</th>');
    expect(html).toContain("<td><strong>x</strong></td>");
    expect(html).toContain('<td class="a-direita">y | z</td>');
  });

  it("realce, riscado, aviso, citação e régua", () => {
    const html = renderizar("==a== ~~b~~ ***c***\n\n> [!warning]\n> Cuide\n\n> cita\n\n---");
    expect(html).toContain("<mark>a</mark> <del>b</del> <strong><em>c</em></strong>");
    expect(html).toContain('<div class="destaque destaque--alerta" role="note"><p class="destaque__titulo">Atenção</p><p>Cuide</p></div>');
    expect(html).toContain("<blockquote><p>cita</p></blockquote>");
    expect(html).toContain("<hr/>");
  });

  it("nota de rodapé vai para o fim, com link de ida", () => {
    const html = renderizar("Texto[^a] e https://exemplo.invalid/b[^a].\n\n[^a]: Fonte.");
    expect(html).toContain('Texto<sup><a href="#rodape-1"');
    expect(html).toContain('href="https://exemplo.invalid/b"');
    expect(html).toContain('<li id="rodape-1">Fonte.</li>');
    expect(html).not.toContain("[^a]");
  });

  it("preço, sublinhado em nome e asterisco solto não viram ênfase", () => {
    expect(renderizar("R$ 10 e R$ 20, nome_do_arquivo e 2 * 3 * 4")).toContain(
      "<p>R$ 10 e R$ 20, nome_do_arquivo e 2 * 3 * 4</p>",
    );
  });

  it("texto vazio mostra aviso de nota vazia", () => {
    expect(renderizar("")).toContain("Nota sem conteúdo");
  });
});

describe("PainelMarkdown — links", () => {
  it("link externo abre em outra aba com rel seguro", () => {
    const html = renderizar("[site](https://exemplo.invalid/a)");
    expect(html).toContain('href="https://exemplo.invalid/a"');
    expect(html).toContain('target="_blank"');
    expect(html).toContain('rel="noopener noreferrer"');
  });

  it("link http também é externo", () => {
    const html = renderizar("[site](http://exemplo.invalid/a)");
    expect(html).toContain('target="_blank"');
    expect(html).toContain('rel="noopener noreferrer"');
  });

  it("link interno é preservado sem target nem rel", () => {
    const html = renderizar("[nó](/api/no/doc-123)");
    expect(html).toContain('href="/api/no/doc-123"');
    expect(html).toContain("nó</a>");
    expect(html).not.toContain("target=");
    expect(html).not.toContain("rel=");
  });

  it("esquema perigoso vira texto sem link", () => {
    const html = renderizar("[clique](javascript:alert(1))");
    expect(html).not.toContain("<a ");
    expect(html).toContain("clique");
  });

  it("remove controles bidi do texto e do título", () => {
    const html = renderizar("a\u202Eb", "t\u2066x");
    expect(BIDI.test(html)).toBe(false);
  });
});

describe("PainelMarkdown — notas do Prometeu", () => {
  it("escapes, âncoras, comentários e marcas do exportador não aparecem", () => {
    const html = renderizar(
      "R\\$ 10\\*2 \\<b\\> <strong>«forte»</strong> <em>x</em> ^p-0001\n\n%% prometeu:usuario %%\n\n%%\noculto\n%%\n\n- item ^i-0001\n\n^t-0001",
    );
    expect(html).toContain("<p>R$ 10*2 &lt;b&gt; <strong>«forte»</strong> <em>x</em></p>");
    expect(html).toContain("<li>item</li>");
    expect(html).not.toMatch(/\^|%%|oculto|prometeu:usuario/);
  });

  it("tabela com mescla do exportador vira tabela, com texto e link seguros", () => {
    const html = renderizar(
      '<table>\n<tbody>\n<tr><td colspan="2">a_b_c &#35;x &#60;script&#62;</td></tr>\n<tr><td><a href="https://exemplo.invalid/a_b?x=1&amp;y=2">fonte</a></td><td><a href="javascript:alert(1)">mau</a></td></tr>\n</tbody>\n</table>',
    );
    expect(html).toContain('<td colSpan="2">a_b_c #x &lt;script&gt;</td>');
    expect(html).toContain('href="https://exemplo.invalid/a_b?x=1&amp;y=2"');
    expect(html).toContain("<td><span>mau</span></td>");
  });

  it("tabela HTML fora do formato do exportador continua texto", () => {
    const html = renderizar('<table>\n<tr onclick="alert(1)"><td>x</td></tr>\n</table>');
    expect(html).not.toContain("<table");
    expect(html).toContain("&lt;table&gt;");
  });

  it("link entre notas só vira link quando o servidor o resolveu", () => {
    const links: LinkDaNota[] = [{ alvo: "Alvo", id: "nota-0123456789abcdef", titulo: "Alvo" }];
    const { corpo } = lerMarkdown("Nota", "[[Alvo#Prazo|o prazo]] e [[Outra]] e [[Alvo|nota-0123456789abcdef (b-0002)]]", {
      links,
      aoAbrir: () => undefined,
    });
    const html = renderToStaticMarkup(<>{corpo}</>);
    expect(html).toContain('<a class="elo" href="#nota-0123456789abcdef">o prazo</a>');
    expect(html).toContain('<span class="elo elo--ausente">Outra</span>');
    expect(html).toContain('<a class="elo" href="#nota-0123456789abcdef">Alvo</a>');
  });

  it("os títulos viram sumário, sem as marcas", () => {
    expect(lerMarkdown("Nota", "# Nota\n\n## Um **dois**\n\n```\n# código\n```\n\n### `três`").titulos).toEqual([
      { id: "secao-1", nivel: 2, texto: "Um dois" },
      { id: "secao-2", nivel: 3, texto: "três" },
    ]);
  });

  it("o bloco excalidraw aparece como desenho; danificado, avisa sem mostrar o JSON", () => {
    const cena = '{"elements":[{"id":"a","type":"rectangle","x":0,"y":0,"width":9,"height":9}]}';
    const html = renderizar(`\`\`\`excalidraw\n${cena}\n\`\`\``);
    expect(html).toContain('aria-label="Desenho com 1 elemento"');
    expect(html).not.toContain("elements");
    expect(renderizar("```excalidraw\n{x\n```")).toContain("danificado");
  });

  it("entrada hostil não trava nem estoura a pilha", () => {
    const inicio = performance.now();
    for (const t of ["*a ", "**a", "[", "[[", "![", "`a``", "==a", "%%", "> ", "<strong>", "_a", "- ", "|a", "[^1]"]) {
      renderizar(t.repeat(5_000));
      renderizar(`${t}\n`.repeat(2_000));
    }
    renderizar(`${">".repeat(5000)} x`);
    renderizar(Array.from({ length: 300 }, (_, i) => `${"  ".repeat(i)}- x`).join("\n"));
    expect(performance.now() - inicio).toBeLessThan(15_000);
  }, 30_000);
});
