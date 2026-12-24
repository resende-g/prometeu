import { type Page, expect, test } from "@playwright/test";

// O sigma desenha em WebGL: só um navegador de verdade mostra que a árvore monta e troca com a rede.

const PASTAS = ["", "Direito", "Direito/Civil", "Receitas"];
const nos = PASTAS.flatMap((pasta, p) =>
  [0, 1, 2].map((i) => ({
    id: `doc:${p}-${i}`, tipo: "documento", titulo: `Nota ${p}.${i}`, distancia: 0, grau: 1, peso: 1, pasta,
  })),
);

async function abrirGrafo(page: Page): Promise<string[]> {
  const erros: string[] = [];
  page.on("pageerror", (e) => erros.push(e.message));
  const corpos: Record<string, unknown> = {
    "/api/estatisticas": { nos_por_tipo: {}, arestas_por_tipo: {}, arquivos: 1 },
    "/api/config": { vault: "v", watch: false, limite_upload_bytes: 52428800, versao: "0.0.0" },
    "/api/grafo": {
      centro: null, nos,
      arestas: [{ origem: "doc:1-0", destino: "doc:3-0", tipo: "linka", ocorrencias: 1, intensidade: 1 }],
      truncado: false, total_nos: nos.length, total_arestas: 1, geracao: 1, limite_aplicado: 1000,
    },
  };
  await page.route("**/api/**", (rota) =>
    rota.fulfill({ json: corpos[new URL(rota.request().url()).pathname] ?? {} }),
  );
  await page.goto("/#t=token-de-teste");
  await page.getByRole("button", { name: "Grafo detalhado" }).click();
  await expect(page.getByTestId("grafo-canvas").locator("canvas").first()).toBeVisible();
  return erros;
}

test("a árvore aparece no próprio grafo detalhado e volta para a rede", async ({ page }) => {
  const erros = await abrirGrafo(page);
  const canvas = page.getByTestId("grafo-canvas");
  await expect(page.getByRole("radio", { name: "Rede" })).toBeChecked();
  await page.getByRole("radio", { name: "Árvore" }).check();
  await expect(page.getByText("Cada pasta é um galho")).toBeVisible();
  await expect(canvas.locator("canvas").first()).toBeVisible();
  await page.getByPlaceholder("Buscar no grafo").fill("civil");
  await page.getByRole("radio", { name: "Rede" }).check();
  await expect(canvas.locator("canvas").first()).toBeVisible();
  await expect(page.getByText("Cada pasta é um galho")).toBeHidden();
  expect(erros).toEqual([]);
});

test("no celular o grafo fica abaixo do painel, não atrás dele", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await abrirGrafo(page);
  const painel = (await page.locator(".grafo__painel").boundingBox())!;
  const canvas = (await page.getByTestId("grafo-canvas").boundingBox())!;
  expect(canvas.y).toBeGreaterThanOrEqual(painel.y + painel.height);
  expect(canvas.height).toBeGreaterThan(400);
});
