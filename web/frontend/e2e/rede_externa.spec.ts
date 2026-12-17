import { expect, test } from "@playwright/test";
import { ehLocal, vigiarRedeExterna } from "./rede";

// Respostas fixas da API local: o teste não depende do servidor Python.
async function simularApi(page: import("@playwright/test").Page): Promise<void> {
  await page.route("**/api/**", (rota) => {
    const caminho = new URL(rota.request().url()).pathname;
    const corpos: Record<string, unknown> = {
      "/api/estatisticas": { nos_por_tipo: {}, arestas_por_tipo: {}, arquivos: 0 },
      "/api/config": {
        vault: "cofre-de-teste",
        watch: false,
        limite_upload_bytes: 52428800,
        versao: "0.0.0",
      },
      "/api/grafo": {
        centro: null,
        nos: [],
        arestas: [],
        truncado: false,
        total_nos: 0,
        total_arestas: 0,
        geracao: 1,
        limite_aplicado: 1000,
      },
    };
    return rota.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(corpos[caminho] ?? {}),
    });
  });
}

test("a interface não faz nenhuma requisição fora de 127.0.0.1", async ({ page }) => {
  const externas = await vigiarRedeExterna(page);
  await simularApi(page);
  await page.goto("/#t=token-de-teste");
  await page.waitForLoadState("networkidle");
  await expect(page.locator("#raiz")).not.toBeEmpty();
  expect(externas, `Requisições externas detectadas: ${externas.join(", ")}`).toEqual([]);
});

test("o vigia detecta uma requisição externa (o teste realmente falharia)", async ({ page }) => {
  const externas = await vigiarRedeExterna(page);
  await page.goto("/");
  await page.evaluate(() => fetch("https://exemplo.invalid/rastreador").catch(() => null));
  expect(externas).toEqual(["https://exemplo.invalid/rastreador"]);
});

test("ehLocal só aceita 127.0.0.1", () => {
  expect(ehLocal("http://127.0.0.1:4173/api/config")).toBe(true);
  expect(ehLocal("http://localhost:4173/")).toBe(false);
  expect(ehLocal("https://fonts.googleapis.com/css")).toBe(false);
  expect(ehLocal("http://127.0.0.1.evil.com/")).toBe(false);
});
