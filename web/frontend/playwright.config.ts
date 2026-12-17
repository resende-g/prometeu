import { defineConfig } from "@playwright/test";

// Playwright é só para desenvolvimento local (não roda no CI): `npx playwright test`.
// Serve o build em 127.0.0.1; nenhuma requisição fora dele é aceita (ver e2e/rede.ts).
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:4173" },
  webServer: {
    command: "npm run build && npx vite preview --host 127.0.0.1 --port 4173 --strictPort",
    url: "http://127.0.0.1:4173",
    reuseExistingServer: true,
    timeout: 120_000,
  },
});
