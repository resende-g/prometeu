import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { licencas } from "./licencas.ts";

export default defineConfig({
  plugins: [react(), licencas(import.meta.dirname)],
  base: "./",
  build: { outDir: "dist", sourcemap: false },
});
