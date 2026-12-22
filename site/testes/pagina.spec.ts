import { type Page, expect, test } from "@playwright/test";

const SITE = "/prometeu/";
const LARGURAS = [1360, 768, 390, 320];

/** Erros do console e pedidos que saem do subcaminho do site (a lista cresce com a página). */
function vigiar(page: Page) {
  const erros: string[] = [];
  const fora: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" || m.type() === "warning") erros.push(m.text());
  });
  page.on("pageerror", (e) => erros.push(e.message));
  page.on("response", (r) => {
    if (r.status() >= 400) erros.push(`${r.status()} ${r.url()}`);
  });
  page.on("request", (r) => {
    if (!r.url().startsWith(`http://127.0.0.1:4180${SITE}`)) fora.push(r.url());
  });
  return { erros, fora };
}

/** Desce a página inteira, para as imagens preguiçosas carregarem. */
async function percorrer(page: Page) {
  await page.evaluate(async () => {
    for (const img of document.images) {
      img.scrollIntoView({ behavior: "instant" });
      await img.decode();
    }
    window.scrollTo({ top: 0, behavior: "instant" });
  });
}

for (const width of LARGURAS) {
  test(`${width} px: sem erro, sem rolagem lateral e sem pedido a outro domínio`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const { erros, fora } = vigiar(page);
    await page.goto(SITE);
    await percorrer(page);
    await page.getByRole("button", { name: "Cérebro" }).click();
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    expect(erros).toEqual([]);
    expect(fora).toEqual([]);
  });
}

test("os dois botões da abertura aparecem sem rolar, no computador e no celular", async ({ page }) => {
  for (const tela of [{ width: 1360, height: 768 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(tela);
    await page.goto(SITE);
    const abertura = page.locator(".abertura");
    await expect(abertura.getByRole("link", { name: "Baixar para Windows" })).toBeInViewport({ ratio: 1 });
    await expect(abertura.getByRole("link", { name: "Ver o código no GitHub" })).toBeInViewport({ ratio: 1 });
  }
});

/** O canvas da abertura em bytes: igual em dois instantes quer dizer céu parado. */
const pintura = (page: Page) =>
  page.locator("#ceu-abertura").evaluate((c) => (c as HTMLCanvasElement).toDataURL());

test("o céu se move, e o botão pausa e retoma", async ({ page }) => {
  await page.goto(SITE);
  const antes = await pintura(page);
  await expect.poll(() => pintura(page)).not.toBe(antes);
  await page.getByRole("button", { name: "Pausar movimento" }).click();
  const parado = await pintura(page);
  await page.waitForTimeout(400);
  expect(await pintura(page)).toBe(parado);
  await page.getByRole("button", { name: "Retomar movimento" }).click();
  await expect.poll(() => pintura(page)).not.toBe(parado);
});

test("com movimento reduzido o céu é desenhado e fica parado", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(SITE);
  await page.waitForTimeout(300);
  const parado = await pintura(page);
  await page.waitForTimeout(500);
  expect(await pintura(page)).toBe(parado);
  const acesos = await page.locator("#ceu-abertura").evaluate((c) => {
    const canvas = c as HTMLCanvasElement;
    const dados = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height).data;
    return dados.filter((v, i) => i % 4 === 0 && v > 200).length;
  });
  expect(acesos).toBeGreaterThan(100);
  await expect(page.locator("#movimento")).toBeHidden();
});

test("passar o mouse numa estrela mostra o nome e as ligações", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(SITE);
  const ceu = page.locator("#ceu-interface");
  await ceu.scrollIntoViewIfNeeded();
  const caixa = (await ceu.boundingBox())!;
  const cartao = page.locator("#cartao");
  // Varre a faixa das órbitas até achar uma estrela.
  for (let x = 0.2; x < 0.8 && !(await cartao.isVisible()); x += 0.012) {
    await page.mouse.move(caixa.x + caixa.width * x, caixa.y + caixa.height * 0.5);
  }
  await expect(cartao).toBeVisible();
  await expect(cartao).toContainText(/ligaç(ão|ões)/);
});

test.describe("sem JavaScript", () => {
  test.use({ javaScriptEnabled: false });
  test("o texto, os comandos e as capturas continuam na página", async ({ page }) => {
    await page.goto(SITE);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Conhecimento é fogo. Guarde o seu.");
    await expect(page.getByText("claude mcp add")).toBeVisible();
    await expect(page.locator(".tela img")).toHaveCount(3);
    await expect(page.locator("#ceu")).toBeHidden();
    await expect(page.locator("#movimento")).toBeHidden();
  });
});

test("o teclado começa por pular para o conteúdo", async ({ page }) => {
  await page.goto(SITE);
  await page.keyboard.press("Tab");
  const pular = page.getByRole("link", { name: "Pular para o conteúdo" });
  await expect(pular).toBeFocused();
  await expect(pular).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.locator("#conteudo")).toBeFocused();
});

test("a página 404 usa os arquivos do site e leva ao início", async ({ page }) => {
  const { erros, fora } = vigiar(page);
  await page.goto(`${SITE}404.html`);
  await page.getByRole("link", { name: "Voltar ao início" }).click();
  await expect(page).toHaveURL(new RegExp(`${SITE}$`));
  expect(erros).toEqual([]);
  expect(fora).toEqual([]);
});
