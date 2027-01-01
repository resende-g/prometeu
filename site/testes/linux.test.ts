// O que a página diz do Linux: o pacote existe na release antes de o site ser publicado.

import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const caminho = (relativo: string) => fileURLToPath(new URL(relativo, import.meta.url));
const pagina = readFileSync(caminho("../index.html"), "utf8");
const LATEST = "https://github.com/resende-g/prometeu/releases/latest";
const JS_UNSAFE_CHAR_MAP: Record<string, string> = {
  "<": "\\u003C",
  ">": "\\u003E",
  "/": "\\u002F",
  "\u2028": "\\u2028",
  "\u2029": "\\u2029",
};
const escaparUnsafeJs = (valor: string) => valor.replace(/[<>/\u2028\u2029]/g, (c) => JS_UNSAFE_CHAR_MAP[c] ?? c);

describe("Linux na página", () => {
  it("oferece o pacote, com o comando de instalar", () => {
    const instalar = pagina.slice(pagina.indexOf('id="instalar"'), pagina.indexOf('id="instalar-codigo"'));
    expect(instalar).toContain(`href="${LATEST}"`);
    expect(instalar).toContain("_amd64.deb");
    expect(pagina).toContain("sudo apt install ./prometeu_");
  });
  it("a abertura leva à seção do pacote", () => {
    expect(pagina).toContain('href="#instalar-linux">Baixar para Linux</a>');
    expect(pagina).toContain('id="instalar-linux"');
  });
});

describe("antes de publicar", () => {
  // O código trocado é fixo; só a resposta muda, e ela vai por variável de ambiente.
  const FALSO = "data:text/javascript,globalThis.fetch=async()=>new Response(process.env.RESPOSTA)";
  /** Roda o script de verdade, com a resposta do GitHub trocada por ``arquivos``. */
  const conferir = (...arquivos: string[]) => {
    const RESPOSTA = escaparUnsafeJs(
      JSON.stringify({ tag_name: "v9.9.9", assets: arquivos.map((name) => ({ name })) }),
    );
    return spawnSync(process.execPath, ["--import", FALSO, caminho("../scripts/conferir-instalador.mjs")], {
      encoding: "utf8",
      env: { ...process.env, RESPOSTA },
    });
  };
  const EXE = "Prometeu-Setup-9.9.9.exe";
  const DEB = "prometeu_9.9.9_amd64.deb";

  it("aceita a release com os dois arquivos", () => {
    const { status, stdout } = conferir(EXE, DEB, "SHA256SUMS.txt");
    expect(status).toBe(0);
    expect(stdout).toContain(EXE);
    expect(stdout).toContain(DEB);
  });
  it.each([
    ["o .deb", [EXE, "SHA256SUMS.txt"], "prometeu_<versão>_amd64.deb"],
    ["o instalador do Windows", [DEB], "Prometeu-Setup-<versão>.exe"],
  ])("recusa a release sem %s", (_nome, arquivos, falta) => {
    const { status, stderr } = conferir(...arquivos);
    expect(status).toBe(1);
    expect(stderr).toContain(falta);
  });
});
