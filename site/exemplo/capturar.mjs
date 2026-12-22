// Capturas de tela e céu de exemplo, tirados do aplicativo real sobre o vault fictício.
//
// Uso (ver site/README.md):
//   npm run capturas -- <pasta criada por gerar_vault.py> [python com o Prometeu instalado]
//
// Grava site/capturas/*.jpg e site/src/ceu-exemplo.json. Nada sai de 127.0.0.1.

import { spawn } from "node:child_process";
import { readdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const SITE = fileURLToPath(new URL("..", import.meta.url));
const [pasta, python = "python"] = process.argv.slice(2);
if (pasta === undefined) throw new Error("Diga a pasta criada por gerar_vault.py.");
const vault = resolve(pasta, "Acervo de exemplo");
const documentos = resolve(pasta, "documentos");

const servidor = spawn(python, ["-u", "-m", "prometeu", "graph", "serve", "--vault", vault, "--porta", "0", "--nao-abrir"]);
process.on("exit", () => servidor.kill());
const endereco = await new Promise((pronto, falhou) => {
  let saida = "";
  servidor.stdout.on("data", (d) => {
    saida += d;
    const achado = /http:\/\/127\.0\.0\.1:\d+\/#t=\S+/.exec(saida);
    if (achado) pronto(achado[0]);
  });
  servidor.on("exit", () => falhou(new Error(`O servidor não subiu:\n${saida}`)));
});

// Leitura e envio aparecem lado a lado no site: um recorte da janela, para o texto ficar legível.
const JANELA_ALTA = { width: 1200, height: 860 };
const RECORTE = {
  leitura: { x: 0, y: 0, width: 800, height: 860 },
  envio: { x: 200, y: 0, width: 800, height: 860 },
};

/** Só o que o desenho usa, sem as notas de entidade soltas (sem nenhuma ligação). */
function resumir(grafo) {
  const nos = grafo.nos
    .filter((n) => n.grau > 0)
    .map(({ id, tipo, titulo, distancia, grau, peso, pasta: p }) => ({ id, tipo, titulo, distancia, grau, peso, pasta: p }));
  return { ...grafo, nos, total_nos: nos.length };
}

const navegador = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
try {
  const [origem, token] = endereco.split("/#t=");
  for (const [sufixo, viewport] of [
    ["", { width: 1200, height: 760 }],
    ["-celular", { width: 390, height: 700 }],
  ]) {
    const pagina = await navegador.newPage({ viewport, deviceScaleFactor: 2, reducedMotion: "reduce" });
    const capturar = (nome) =>
      pagina.screenshot({ path: join(SITE, "capturas", `${nome}${sufixo}.jpg`), type: "jpeg", quality: 80, clip: sufixo === "" ? RECORTE[nome] : undefined });
    if (sufixo === "") {
      const resposta = await pagina.request.get(`${origem}/api/grafo`, { headers: { "X-Prometeu-Token": token } });
      writeFileSync(join(SITE, "src", "ceu-exemplo.json"), `${JSON.stringify(resumir(await resposta.json()), null, 1)}\n`);
    }
    await pagina.goto(endereco);
    const busca = pagina.getByRole("searchbox");
    await busca.fill("contrat");
    await pagina.getByRole("list", { name: "Notas encontradas" }).waitFor();
    await pagina.waitForTimeout(500);
    await capturar("busca");

    await busca.fill("vício");
    await pagina.getByRole("button", { name: /Vício do produto/ }).first().click();
    await busca.fill("");
    // Mais altura para o texto da nota caber acima da lista de ligações.
    await pagina.setViewportSize(sufixo === "" ? JANELA_ALTA : { width: 390, height: 1000 });
    await pagina.getByRole("button", { name: "Ler nota" }).click();
    await pagina.getByText("Pelo art. 18 do CDC").waitFor();
    await pagina.waitForTimeout(500);
    await capturar("leitura");
    await pagina.getByRole("button", { name: "Fechar" }).click();

    await pagina.setViewportSize(sufixo === "" ? JANELA_ALTA : viewport);
    await pagina.getByRole("button", { name: "Enviar documentos" }).click();
    const arquivos = readdirSync(documentos).sort().slice(0, 3).map((a) => join(documentos, a));
    await pagina.locator("input[type=file]").setInputFiles(arquivos);
    await pagina.waitForTimeout(9000);
    await pagina.mouse.move(5, 600);
    await pagina.waitForTimeout(400);
    await capturar("envio");
    await pagina.close();
  }
} finally {
  await navegador.close();
  servidor.kill();
}
