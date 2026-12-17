import type { Page } from "@playwright/test";

/** Origens locais permitidas: nada fora de 127.0.0.1 pode ser pedido. */
export function ehLocal(url: string): boolean {
  if (url.startsWith("data:") || url.startsWith("blob:") || url.startsWith("about:")) {
    return true;
  }
  try {
    return new URL(url).hostname === "127.0.0.1";
  } catch {
    return false;
  }
}

/**
 * Observa toda requisição da página e devolve a lista (viva) das que saem de 127.0.0.1.
 * Requisições externas também são abortadas para a página não vazar nada durante o teste.
 */
export async function vigiarRedeExterna(page: Page): Promise<string[]> {
  const externas: string[] = [];
  page.on("request", (req) => {
    if (!ehLocal(req.url())) externas.push(req.url());
  });
  await page.route(
    (url) => !ehLocal(url.href),
    (rota) => rota.abort("blockedbyclient"),
  );
  return externas;
}
