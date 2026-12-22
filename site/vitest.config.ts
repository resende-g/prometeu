import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: { dedupe: ["graphology"] },
  test: { include: ["testes/**/*.test.ts"], environment: "node" },
});
