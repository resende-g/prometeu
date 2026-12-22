import { defineConfig } from "@playwright/test";

// Confere o site montado, no mesmo subcaminho do GitHub Pages.
// CHROMIUM aponta para um navegador já instalado; sem ele, vale o Chrome do sistema.
const executavel = process.env.CHROMIUM;

export default defineConfig({
  testDir: "./testes",
  testMatch: "**/*.spec.ts",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:4180",
    ...(executavel ? { launchOptions: { executablePath: executavel } } : { channel: "chrome" }),
  },
  webServer: {
    command: "npm run preview",
    url: "http://127.0.0.1:4180/prometeu/",
    reuseExistingServer: !process.env.CI,
  },
});
