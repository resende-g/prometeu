import { expect, test } from "@playwright/test";

// Percurso inteiro num navegador, com a API simulada: conectar, receber e ver o resultado.

const VAZIO = { conectado: false, problema: null, versao: null, coletas: [], recebendo: null, ultimo: null };
const coleta = (id: number, rota: string) => ({
  id, rota, fonte: "Tribunal de exemplo", criada_em: "2026-12-01T10:00:00Z",
  registros: 12, por_baixar: 3, coletando: false, recebida: null,
});
const CONECTADO = {
  ...VAZIO, conectado: true, versao: "0.0.11",
  coletas: [coleta(2, "um-nome-de-bot-bem-comprido-para-caber-na-tela-estreita"), coleta(1, "leis")],
};
const NUMEROS = { lidos: 12, criadas: 12, existentes: 0, completadas: 0, invalidos: 0, falhas: 0 };

test("conectar ao Acetes, receber uma coleta e ver as notas criadas", async ({ page }) => {
  const erros: string[] = [];
  page.on("pageerror", (e) => erros.push(e.message));
  let estado: object = VAZIO;
  await page.route("**/api/**", (rota) => {
    const caminho = new URL(rota.request().url()).pathname;
    if (caminho === "/api/acetes/conectar") estado = CONECTADO;
    if (caminho === "/api/acetes/receber/1") {
      estado = { ...CONECTADO, coletas: [], recebendo: { ...NUMEROS, lidos: 4, criadas: 4, nome: "leis", total: 12, vez: 1, vezes: 1 } };
    }
    if (caminho.startsWith("/api/acetes")) return rota.fulfill({ json: estado });
    const corpos: Record<string, unknown> = {
      "/api/config": { vault: "/x/Notas", watch: true, limite_upload_bytes: 52428800, versao: "0.0.0" },
      "/api/grafo": { centro: null, nos: [], arestas: [], truncado: false, total_nos: 0, total_arestas: 0, geracao: 1, limite_aplicado: 1000 },
    };
    return rota.fulfill({ json: corpos[caminho] ?? {} });
  });
  await page.goto("/#t=token-de-teste");
  await page.getByRole("button", { name: "Acetes", exact: true }).click();
  await page.getByRole("button", { name: "Conectar ao Acetes" }).click();

  // Nome comprido não empurra a página para os lados, nem no celular.
  for (const width of [320, 700, 900, 1360]) {
    await page.setViewportSize({ width, height: 700 });
    expect(await page.evaluate(() => document.querySelector("main")!.scrollWidth <= document.querySelector("main")!.clientWidth)).toBe(true);
  }
  await page.getByRole("button", { name: "Receber: leis, coleta 1" }).click();
  await expect(page.getByText("4 de 12 registros lidos, 4 notas criadas")).toBeVisible();
  estado = {
    ...CONECTADO,
    ultimo: { ...NUMEROS, nome: "leis", pasta: "prometeu/notas/Acetes", problema: null, interrompido: false, ha_mais: false },
  };
  await expect(page.getByText("Coleta leis recebida")).toBeVisible();
  await page.getByRole("link", { name: "Ver no Universo" }).click();
  await expect(page.locator(".universo")).toBeVisible();
  expect(erros).toEqual([]);
});
