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

// Uma nota de cada tipo: a lista das órbitas, embaixo, fica do maior tamanho.
const demais = ["julgado", "orgao", "obra", "pessoa", "tag", "url"].map((tipo) => ({
  ...vizinhas[0]!,
  id: `${tipo}:1`,
  tipo,
  titulo: `Nota de ${tipo}`,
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
        ...demais,
      ],
      arestas: vizinhas.map((v) => ({
        origem: "doc:a",
        destino: v.id,
        tipo: "cita_norma",
        ocorrencias: 1,
        intensidade: 1,
      })),
      truncado: false,
      total_nos: LIGACOES + demais.length + 1,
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

test("em nenhuma largura os controles do cosmos encostam uns nos outros ou saem da tela", async ({ page }) => {
  await abrirPainel(page);
  await page.getByRole("button", { name: "Fechar" }).click();
  await expect(page.getByRole("button", { name: "Criar nota" })).toBeVisible();
  const cobertas: string[] = [];
  for (let width = 320; width <= 1360; width += 16) {
    await page.setViewportSize({ width, height: 700 });
    const quais = await page.evaluate(() => {
      const nomes = [
        ".lateral",
        ".universo__busca",
        ".ceu__vistas",
        ".suspenso:nth-of-type(2) .ferramenta",
        ".suspenso:nth-of-type(3) .ferramenta",
        ".criar__botao",
        ".universo__estado",
        ".zoom",
        ".universo__orbitas li:last-child",
      ];
      const caixas = nomes.map((s) => [s, document.querySelector(s)!.getBoundingClientRect()] as const);
      const fora = caixas.filter(([, a]) => a.left < 0 || a.right > window.innerWidth).map(([s]) => `${s} fora da tela`);
      const encostam = caixas.flatMap(([s, a], i) =>
        caixas
          .slice(i + 1)
          .filter(([, b]) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom)
          .map(([o]) => `${s} × ${o}`),
      );
      return [...fora, ...encostam];
    });
    cobertas.push(...quais.map((q) => `${width}: ${q}`));
  }
  expect(cobertas).toEqual([]);
});

test("em tela estreita, o que a busca acha desce por cima dos controles, e o menu de criar também", async ({ page }) => {
  await abrirPainel(page);
  await page.getByRole("button", { name: "Fechar" }).click();
  await page.setViewportSize({ width: 390, height: 700 });
  // O clique do Playwright só passa se nada estiver por cima do alvo.
  await page.getByRole("searchbox").fill("9.999");
  const achadas = page.getByRole("list", { name: "Notas encontradas" });
  await achadas.getByRole("button").first().click({ trial: true });
  await page.getByRole("searchbox").fill("");
  await page.getByRole("button", { name: "Criar nota" }).click();
  await page.getByRole("menuitem", { name: /Nota de texto/ }).click({ trial: true });
  await page.getByRole("menuitem", { name: /Canvas/ }).click({ trial: true });
});

test("o aviso da busca flutua: não empurra os controles nem fica sobre o painel da nota", async ({ page }) => {
  await abrirPainel(page);
  await page.getByRole("button", { name: "Fechar" }).click();
  await page.setViewportSize({ width: 900, height: 700 });
  const criar = page.getByRole("button", { name: "Criar nota" });
  const antes = await criar.boundingBox();
  await page.route("**/api/buscar?**", (rota) => rota.fulfill({ status: 503, json: { codigo: "X", mensagem: "Parado." } }));
  await page.getByRole("searchbox").fill("9.999");
  await expect(page.getByText("A busca no texto falhou. Parado.")).toBeVisible();
  expect(await criar.boundingBox()).toEqual(antes);
  await page.getByRole("searchbox").press("Enter");
  await expect(page.getByText("A busca no texto falhou. Parado.")).toHaveCount(0);
});

test("em nenhuma largura o menu encosta no painel da nota", async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 768 });
  await abrirPainel(page);
  const cobertas: number[] = [];
  for (let width = 320; width <= 1360; width += 8) {
    await page.setViewportSize({ width, height: 768 });
    const encosta = await page.evaluate(() => {
      const [a, b] = [".lateral", ".universo__selecao"].map((s) =>
        document.querySelector(s)!.getBoundingClientRect(),
      ) as [DOMRect, DOMRect];
      return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
    });
    if (encosta) cobertas.push(width);
  }
  expect(cobertas).toEqual([]);
});
