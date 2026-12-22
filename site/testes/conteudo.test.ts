// O texto do site não pode divergir do repositório: comandos, endereços e dados de exemplo.

import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { montarCena } from "../../web/frontend/src/universo/cena";
import type { RespostaGrafo } from "../../web/frontend/src/grafo/tipos";
import exemplo from "../src/ceu-exemplo.json";

const ler = (caminho: string) => readFileSync(fileURLToPath(new URL(caminho, import.meta.url)), "utf8");
const pagina = ler("../index.html");
const perdida = ler("../404.html");
const readme = ler("../../README.md");
const desfazer = (html: string) => html.replaceAll("&lt;", "<").replaceAll("&gt;", ">");

describe("comandos", () => {
  const blocos = [...pagina.matchAll(/<div class="comando[^>]*>\s*<pre[^>]*><code>([\s\S]*?)<\/code>/g)];
  const linhas = blocos.flatMap((b) => desfazer(b[1] ?? "").trim().split("\n"));

  it("todos os blocos foram encontrados", () => expect(blocos).toHaveLength(4));
  it.each(linhas.filter((l) => /^(python|\.|claude|prometeu)/.test(l)))("está igual no README: %s", (linha) => {
    expect(readme).toContain(linha);
  });
  it("a interface é compilada por um script que existe em web/frontend", () => {
    const scripts = JSON.parse(ler("../../web/frontend/package.json")).scripts as Record<string, string>;
    const rodados = linhas.flatMap((l) => l.split("npm run ")[1] ?? []);
    expect(rodados).toEqual(["build:prod"]);
    for (const r of rodados) expect(scripts).toHaveProperty([r]);
  });
});

describe("endereços", () => {
  const REPO = "https://github.com/resende-g/prometeu";
  const links = [...pagina.matchAll(/<a\s[^>]*?href="([^"]+)"/g)].map((m) => m[1] ?? "");

  it("só saem para o repositório, e as âncoras existem", () => {
    for (const link of links) {
      if (link.startsWith("#")) expect(pagina).toContain(`id="${link.slice(1)}"`);
      else expect(link === REPO || link.startsWith(`${REPO}/`) || link.startsWith(`${REPO}#`), link).toBe(true);
    }
  });

  it("os arquivos citados existem no repositório", () => {
    const arquivos = links.flatMap((l) => l.split(`${REPO}/blob/main/`)[1] ?? []);
    expect(arquivos.length).toBeGreaterThan(0);
    for (const a of arquivos) {
      expect(existsSync(fileURLToPath(new URL(`../../${a}`, import.meta.url))), a).toBe(true);
    }
  });

  it("as seções do README citadas existem", () => {
    const ancoras = readme
      .split("\n")
      .filter((l) => /^#{1,6} /.test(l))
      .map((l) => l.replace(/^#+ /, "").toLowerCase().replace(/[^\p{L}\p{N} -]/gu, "").replaceAll(" ", "-"));
    const citadas = links.flatMap((l) => (l.startsWith(`${REPO}#`) ? [l.slice(REPO.length + 1)] : []));
    expect(citadas.length).toBeGreaterThan(0);
    for (const c of citadas) expect(ancoras).toContain(c);
  });

  it("o download aponta para a release mais recente", () => {
    expect(links.filter((l) => l === `${REPO}/releases/latest`)).toHaveLength(2);
  });
});

describe("página", () => {
  it("a política de conteúdo não deixa pedir nada a outro domínio", () => {
    for (const html of [pagina, perdida]) {
      const politica = /content="(default-src [^"]+)"/.exec(html)?.[1] ?? "";
      expect(politica).toContain("default-src 'none'");
      expect(politica).not.toMatch(/https?:|\*|data:|unsafe/);
    }
  });

  it("a prévia de link declara o tamanho real da capa", () => {
    const capa = readFileSync(fileURLToPath(new URL("../../docs/brand/assets/prometeu-capa.jpg", import.meta.url)));
    // JPEG progressivo: o marcador FF C2 traz altura e largura depois de 5 bytes.
    const inicio = capa.indexOf(Buffer.from([0xff, 0xc2]));
    const declarado = (lado: string) => Number(new RegExp(`og:image:${lado}" content="(\\d+)"`).exec(pagina)?.[1]);
    expect(declarado("height")).toBe(capa.readUInt16BE(inicio + 5));
    expect(declarado("width")).toBe(capa.readUInt16BE(inicio + 7));
  });

  it("toda captura avisa que os dados são fictícios", () => {
    const capturas = [...pagina.matchAll(/<figcaption>([\s\S]*?)<\/figcaption>/g)].map((m) => m[1] ?? "");
    expect(capturas).toHaveLength(4);
    for (const c of capturas) expect(c).toMatch(/fictíci/);
  });
});

describe("céu de exemplo", () => {
  const dados = exemplo as unknown as RespostaGrafo;
  it("é pequeno e vira cena no código do aplicativo", () => {
    const cena = montarCena(dados, "tipo");
    expect(cena.estrelas.length).toBe(dados.nos.length);
    expect(cena.estrelas.length).toBeLessThan(100);
    expect(cena.orbitas.map((o) => o.nome)).toContain("Julgados");
  });
  it("só tem julgados inventados (números da série 9.999.9xx)", () => {
    const julgados = dados.nos.filter((n) => n.tipo === "julgado");
    expect(julgados.length).toBeGreaterThan(0);
    for (const j of julgados) expect(j.titulo).toContain("9.999.9");
  });
});
