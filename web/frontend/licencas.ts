// Junta os avisos de licença das bibliotecas da interface em licencas.txt, na pasta compilada. Assim
// eles vão aonde a interface for: o wheel, o instalador do Windows, o .deb e o iPhone.
// O build.license do Vite não serve: deixa de fora o que só é usado dentro do worker do grafo.

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const LINHA = "=".repeat(80);

export function textoDasLicencas(raiz: string): string {
  const trava = JSON.parse(readFileSync(join(raiz, "package-lock.json"), "utf8")) as {
    packages: Record<string, { version?: string; dev?: boolean }>;
  };
  const partes = ["Licenças das bibliotecas que vão na interface web do Prometeu.\n"];
  for (const [pasta, { version, dev }] of Object.entries(trava.packages)) {
    if (pasta === "" || dev) continue;
    const arquivo = readdirSync(join(raiz, pasta)).find((a) => /^licen[cs]e/i.test(a));
    if (arquivo === undefined) throw new Error(`Biblioteca sem arquivo de licença: ${pasta}`);
    const nome = pasta.split("node_modules/").at(-1);
    const licenca = readFileSync(join(raiz, pasta, arquivo), "utf8").replaceAll("\r\n", "\n").trim();
    partes.push(`${LINHA}\n${nome} ${version}\n${LINHA}\n\n${licenca}\n`);
  }
  return partes.join("\n");
}

/** Plugin do Vite. */
export function licencas(raiz: string) {
  return {
    name: "licencas",
    apply: "build" as const,
    generateBundle(this: { emitFile(arquivo: { type: "asset"; fileName: string; source: string }): unknown }) {
      this.emitFile({ type: "asset", fileName: "licencas.txt", source: textoDasLicencas(raiz) });
    },
  };
}
