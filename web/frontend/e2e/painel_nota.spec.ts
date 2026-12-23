import { type Page, expect, test } from "@playwright/test";

// O painel da nota precisa de layout de verdade: o jsdom dos testes unitários não mede nada.

const LIGACOES = 9;
const vizinhas = Array.from({ length: LIGACOES }, (_, i) => ({
  id: `norma:${i}`,
  tipo: "norma",
  titulo: `Lei 9.999/2099, art. ${i + 1}`,
  distancia: 1,
  grau: 1,
  peso: 1,
  pasta: null,
}));

async function abrirPainel(page: Page): Promise<void> {
  const corpos: Record<string, unknown> = {
    "/api/estatisticas": { nos_por_tipo: {}, arestas_por_tipo: {}, arquivos: 1 },
    "/api/config": { vault: "v", watch: false, limite_upload_bytes: 52428800, versao: "0.0.0" },
    "/api/grafo": {
      centro: null,
      nos: [
        {
          id: "doc:a",
          tipo: "documento",
          titulo: "Vício do produto e prazo para reclamar",
          distancia: 0,
          grau: LIGACOES,
          peso: 1,
          pasta: "prometeu/documentos/Direito do consumidor",
        },
        ...vizinhas,
      ],
      arestas: vizinhas.map((v) => ({
        origem: "doc:a",
        destino: v.id,
        tipo: "cita_norma",
        ocorrencias: 1,
        intensidade: 1,
      })),
      truncado: false,
      total_nos: LIGACOES + 1,
      total_arestas: LIGACOES,
      geracao: 1,
      limite_aplicado: 1000,
    },
  };
  await page.route("**/api/**", (rota) => {
    const caminho = new URL(rota.request().url()).pathname;
    return rota.fulfill({ json: corpos[caminho] ?? {} });
  });
  await page.goto("/#t=token-de-teste");
  await page.getByRole("searchbox").fill("vício");
  await page.getByRole("searchbox").press("Enter");
  await expect(page.locator(".universo__selecao")).toBeVisible();
}

for (const [width, height] of [[320, 568], [721, 600], [844, 390], [1024, 768], [1180, 700]] as const) {
  test(`${width} × ${height}: o painel da nota fecha com um clique`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await abrirPainel(page);
    // O clique do Playwright só passa se nada estiver por cima do botão.
    await page.getByRole("button", { name: "Fechar" }).click({ timeout: 3000 });
    await expect(page.locator(".universo__selecao")).toHaveCount(0);
  });
}

test("em nenhuma largura o busto do canto encosta na dock, na busca ou no estado do índice", async ({ page }) => {
  await abrirPainel(page);
  await page.getByRole("button", { name: "Fechar" }).click();
  const busto = page.locator(".universo__busto");
  await expect(busto).toBeVisible();
  // Imagem de verdade, não o ícone de arquivo quebrado.
  expect(await busto.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(192);
  const cobertas: number[] = [];
  for (let width = 320; width <= 1360; width += 8) {
    await page.setViewportSize({ width, height: 768 });
    const encosta = await page.evaluate(() => {
      const caixa = (s: string) => document.querySelector(s)!.getBoundingClientRect();
      const a = caixa(".universo__busto");
      return [".dock", ".universo__busca", ".universo__estado"].map(caixa).some(
        (b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom,
      );
    });
    if (encosta) cobertas.push(width);
  }
  expect(cobertas).toEqual([]);
});

test("em nenhuma largura o lápis e o zoom ficam embaixo de outra coisa", async ({ page }) => {
  await abrirPainel(page);
  await page.getByRole("button", { name: "Fechar" }).click();
  await expect(page.getByRole("button", { name: "Criar nota" })).toBeVisible();
  const cobertas: string[] = [];
  for (let width = 320; width <= 1360; width += 16) {
    await page.setViewportSize({ width, height: 700 });
    const quais = await page.evaluate(() => {
      const caixa = (s: string) => document.querySelector(s)!.getBoundingClientRect();
      const outros = [".dock", ".universo__busca", ".universo__estado", ".universo__busto", ".universo__orbitas li:last-child"];
      return [".criar__botao", ".zoom"].flatMap((s) => {
        const a = caixa(s);
        return outros
          .filter((o) => {
            const b = caixa(o);
            return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
          })
          .map((o) => `${s} × ${o}`);
      });
    });
    cobertas.push(...quais.map((q) => `${width}: ${q}`));
  }
  expect(cobertas).toEqual([]);
});

test("no celular, o lápis não cobre o que a busca acha, e o menu dele abre por cima", async ({ page }) => {
  await abrirPainel(page);
  await page.getByRole("button", { name: "Fechar" }).click();
  await page.setViewportSize({ width: 390, height: 700 });
  const lapis = page.getByRole("button", { name: "Criar nota" });
  const noMeio = () =>
    lapis.evaluate((b) => {
      const c = b.getBoundingClientRect();
      return b.contains(document.elementFromPoint(c.x + c.width / 2, c.y + c.height / 2));
    });
  expect(await noMeio()).toBe(true);
  await page.getByRole("searchbox").fill("9.999");
  await expect(page.getByRole("list", { name: "Notas encontradas" })).toBeVisible();
  expect(await noMeio()).toBe(false);
  await page.getByRole("searchbox").fill("");
  await lapis.click();
  await page.getByRole("menuitem", { name: /Canvas/ }).click({ trial: true });
});

test("em nenhuma largura a dock encosta no painel da nota", async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 768 });
  await abrirPainel(page);
  const cobertas: number[] = [];
  for (let width = 320; width <= 1360; width += 8) {
    await page.setViewportSize({ width, height: 768 });
    const encosta = await page.evaluate(() => {
      const [a, b] = [".dock", ".universo__selecao"].map((s) =>
        document.querySelector(s)!.getBoundingClientRect(),
      ) as [DOMRect, DOMRect];
      return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
    });
    if (encosta) cobertas.push(width);
  }
  expect(cobertas).toEqual([]);
});
