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
const CURTA = "Só uma linha.";
const LONGA = Array.from(
  { length: 40 },
  (_, i) => `Parágrafo ${i + 1} de uma nota inventada, comprida o bastante para rolar no painel.`,
).join("\n\n");

async function abrirNota(page: Page, texto: string): Promise<void> {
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
    const nota = { id: "doc:a", tipo: "documento", titulo: "Vício do produto", texto, resumo: null };
    return rota.fulfill({ json: corpos[caminho] ?? (caminho.startsWith("/api/no") ? nota : {}) });
  });
  await page.goto("/#t=token-de-teste");
  await page.getByRole("searchbox").fill("vício");
  await page.getByRole("searchbox").press("Enter");
  await page.getByRole("button", { name: "Ler nota" }).click();
  await expect(page.locator(".painel-md__corpo")).toBeAttached();
}

/** Altura do texto da nota que aparece de fato, cortada pelo painel e pela janela. */
const textoVisivel = (page: Page) =>
  page.locator(".painel-md__corpo").evaluate((corpo) => {
    let { top, bottom } = corpo.getBoundingClientRect();
    for (let e = corpo.parentElement; e !== null; e = e.parentElement) {
      if (getComputedStyle(e).overflowY === "visible") continue;
      const caixa = e.getBoundingClientRect();
      top = Math.max(top, caixa.top);
      bottom = Math.min(bottom, caixa.bottom);
    }
    return Math.max(0, bottom - top);
  });

// Largura, altura e o mínimo de texto à vista sem rolar. No celular deitado cabem duas linhas.
const TELAS = [
  [320, 568, 90],
  [390, 664, 90],
  [720, 900, 90],
  [721, 600, 90],
  [844, 390, 48],
  [1024, 768, 90],
  [1180, 700, 90],
  [1360, 768, 90],
] as const;

for (const [width, height, minimo] of TELAS) {
  test(`${width} × ${height}: a nota abre legível e o painel fecha com um clique`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await abrirNota(page, LONGA);
    expect(await textoVisivel(page)).toBeGreaterThanOrEqual(minimo);
    const ultimaLigacao = page.getByRole("button", { name: `art. ${LIGACOES}` });
    await ultimaLigacao.click({ timeout: 3000 });
    await page.keyboard.press("Escape");
    await expect(page.locator(".universo__selecao")).toHaveCount(0);

    await abrirNota(page, LONGA);
    // O clique do Playwright só passa se nada estiver por cima do botão.
    await page.getByRole("button", { name: "Fechar" }).click({ timeout: 3000 });
    await expect(page.locator(".universo__selecao")).toHaveCount(0);
  });
}

test("em nenhuma largura a dock encosta no painel da nota", async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 768 });
  await abrirNota(page, LONGA);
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

test("nota curta não deixa um vão antes das ligações", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 664 });
  await abrirNota(page, CURTA);
  expect(await textoVisivel(page)).toBeGreaterThan(10);
  const painel = await page.locator(".painel-md").boundingBox();
  expect(painel!.height).toBeLessThan(80);
});
