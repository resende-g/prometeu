import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";

const daqui = (caminho: string) => fileURLToPath(new URL(caminho, import.meta.url));

/** A capa da marca com nome fixo: o Open Graph precisa de um endereço que não mude a cada build. */
function capa(): Plugin {
  return {
    name: "prometeu-capa",
    apply: "build",
    generateBundle() {
      this.emitFile({
        type: "asset",
        fileName: "prometeu-capa.jpg",
        source: readFileSync(daqui("../docs/brand/assets/prometeu-capa.jpg")),
      });
    },
  };
}

export default defineConfig({
  // O GitHub Pages serve o projeto neste subcaminho.
  base: "/prometeu/",
  plugins: [capa()],
  // O código do cosmos vem de web/frontend/src e importa o graphology; vale o instalado aqui.
  resolve: { dedupe: ["graphology"] },
  server: { fs: { allow: [".."] } },
  build: {
    outDir: "dist",
    // Nada embutido como data: na página; a política de conteúdo só aceita arquivos do site.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    rollupOptions: { input: { inicio: daqui("index.html"), perdida: daqui("404.html") } },
  },
});
