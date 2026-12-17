// @vitest-environment node
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PainelMarkdown } from "./PainelMarkdown";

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
  "aside", "header", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "strong", "em",
  "code", "pre", "a", "blockquote", "br", "hr", "div", "section", "span",
]);
const ATRIBUTOS_PERMITIDOS = new Set(["href", "target", "rel", "class", "aria-label", "role"]);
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
