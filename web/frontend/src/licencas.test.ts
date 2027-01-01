// @vitest-environment node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { licencas, textoDasLicencas } from "../licencas.ts";

const raiz = process.cwd();
const { dependencies } = JSON.parse(readFileSync("package.json", "utf8")) as { dependencies: Record<string, string> };

describe("avisos de licença da interface", () => {
  const texto = textoDasLicencas(raiz);

  it("traz o nome e o texto de cada biblioteca, inclusive a que só roda no worker", () => {
    expect(Object.keys(dependencies)).toContain("graphology-layout-forceatlas2");
    for (const nome of Object.keys(dependencies)) {
      const trecho = texto.split(`\n${nome} ${dependencies[nome]}\n`)[1]?.split("\n====")[0] ?? "";
      expect(trecho, nome).toMatch(/copyright/i);
      expect(trecho, nome).toMatch(/permission is hereby granted/i);
    }
  });
  it("não traz ferramenta de desenvolvimento", () => {
    expect(texto).not.toMatch(/^(vite|vitest|typescript|eslint) /m);
  });
  it("entra na pasta compilada como licencas.txt", () => {
    const arquivos: unknown[] = [];
    const { generateBundle } = licencas(raiz);
    generateBundle.call({ emitFile: (arquivo: unknown) => arquivos.push(arquivo) });
    expect(arquivos).toEqual([{ type: "asset", fileName: "licencas.txt", source: texto }]);
  });
});
