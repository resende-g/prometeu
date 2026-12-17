// Medição manual de quadros com 10 mil nós (I13): `npm run perf:10k`. Não roda no CI.
// Cenário: carga → zoom → pan → hover em 20 pontos → clique em 5 pontos.
// Sem rede: serve dist/ em 127.0.0.1 e responde /api/* com um grafo sintético.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { preview } from "vite";
import { gerarGrafo } from "./grafo10k.mjs";

const AQUI = dirname(fileURLToPath(import.meta.url));
const ORCAMENTO = JSON.parse(readFileSync(join(AQUI, "baseline.json"), "utf8"));
const PORTA = 4174;

const medidor = () => {
  // Contador de quadros por fase, dentro da página.
  const w = window;
  w.__fps = { fase: "carga", fases: {} };
  let ultimo = performance.now();
  const laco = (agora) => {
    const f = w.__fps;
    const dt = agora - ultimo;
    ultimo = agora;
    const fase = (f.fases[f.fase] ??= { quadros: 0, tempo: 0, pior: 0 });
    fase.quadros += 1;
    fase.tempo += dt;
    if (dt > fase.pior) fase.pior = dt;
    requestAnimationFrame(laco);
  };
  requestAnimationFrame(laco);
};

// As entradas são sintéticas e disparadas dentro da página: o Playwright espera o ack de cada
// roda do mouse (~0,5 s por evento) e isso mediria o Playwright, não o app.
async function entradaNaPagina({ acao, cx, cy }) {
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));
  const alvo = (x, y) => document.elementFromPoint(x, y) ?? document.body;
  const mouse = (tipo, x, y, extra = {}) =>
    alvo(x, y).dispatchEvent(
      new MouseEvent(tipo, { clientX: x, clientY: y, bubbles: true, cancelable: true, ...extra }),
    );
  if (acao === "zoom") {
    for (let i = 0; i < 30; i++) {
      alvo(cx, cy).dispatchEvent(
        new WheelEvent("wheel", {
          deltaY: i < 15 ? -120 : 120,
          clientX: cx,
          clientY: cy,
          bubbles: true,
          cancelable: true,
        }),
      );
      await espera(40);
    }
  } else if (acao === "pan") {
    mouse("mousedown", cx, cy, { button: 0, buttons: 1 });
    for (let i = 1; i <= 60; i++) {
      mouse("mousemove", cx + Math.sin(i / 8) * 200, cy + Math.cos(i / 8) * 120, { buttons: 1 });
      await espera(16);
    }
    mouse("mouseup", cx, cy, { button: 0 });
  } else if (acao === "hover") {
    for (let i = 0; i < 20; i++) {
      const ang = (i / 20) * 2 * Math.PI;
      for (let k = 1; k <= 8; k++) {
        const r = k / 8;
        mouse("mousemove", cx + Math.cos(ang) * 150 * r, cy + Math.sin(ang) * 100 * r);
        await espera(8);
      }
      await espera(100);
    }
  } else if (acao === "clique") {
    for (let i = 0; i < 5; i++) {
      const x = cx + (i - 2) * 60;
      const y = cy + (i % 2) * 40;
      mouse("mousemove", x, y);
      mouse("mousedown", x, y, { button: 0, buttons: 1 });
      mouse("mouseup", x, y, { button: 0 });
      mouse("click", x, y, { button: 0 });
      await espera(200);
    }
  }
}

async function fase(page, nome, args) {
  await page.evaluate((n) => {
    window.__fps.fase = n;
  }, nome);
  await page.evaluate(entradaNaPagina, { ...args, acao: nome });
}

async function main() {
  const grafo = gerarGrafo(ORCAMENTO.nos);
  const servidor = await preview({
    root: join(AQUI, ".."),
    preview: { host: "127.0.0.1", port: PORTA, strictPort: true },
    logLevel: "error",
  });
  // GPU real (Direct3D 11); sem isto o Chromium headless cai no SwiftShader (software).
  const navegador = await chromium.launch({
    args: ["--ignore-gpu-blocklist", "--enable-webgl", "--use-angle=d3d11", "--enable-gpu"],
  });
  try {
    const page = await navegador.newPage({ viewport: { width: 1440, height: 900 } });
    const externas = [];
    await page.route("**/*", (rota) => {
      const url = new URL(rota.request().url());
      if (url.hostname !== "127.0.0.1") {
        externas.push(url.href);
        return rota.abort("blockedbyclient");
      }
      if (url.pathname === "/api/grafo") return rota.fulfill({ json: grafo });
      if (url.pathname === "/api/config") {
        return rota.fulfill({ json: { limite_upload_bytes: 52428800 } });
      }
      return rota.continue();
    });
    await page.addInitScript(medidor);
    await page.goto(`http://127.0.0.1:${PORTA}/conhecimento#t=perf`);
    const canvas = page.locator("canvas").first();
    await canvas.waitFor({ timeout: 120_000 });
    const caixa = await canvas.boundingBox();
    if (caixa === null) throw new Error("Canvas do grafo sem área visível.");
    const args = { cx: caixa.x + caixa.width / 2, cy: caixa.y + caixa.height / 2 };

    const gpu = await page.evaluate(() => {
      const gl = document.createElement("canvas").getContext("webgl");
      const info = gl?.getExtension("WEBGL_debug_renderer_info");
      return gl && info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : "indisponível";
    });

    // Carga: o layout (worker) roda e a câmera assenta.
    await page.waitForTimeout(ORCAMENTO.carga_ms);
    for (const nome of ["zoom", "pan", "hover", "clique"]) await fase(page, nome, args);

    const medidas = await page.evaluate(() => window.__fps.fases);
    const fases = {};
    let quadros = 0;
    let tempo = 0;
    for (const [nome, m] of Object.entries(medidas)) {
      fases[nome] = {
        fps: Math.round((m.quadros / (m.tempo / 1000)) * 10) / 10,
        piorQuadroMs: Math.round(m.pior),
      };
      if (nome !== "carga") {
        quadros += m.quadros;
        tempo += m.tempo;
      }
    }
    const avgFps = Math.round((quadros / (tempo / 1000)) * 10) / 10;
    const relatorio = {
      nos: grafo.nos.length,
      arestas: grafo.arestas.length,
      orcamentoFps: ORCAMENTO.orcamento_fps,
      avgFps,
      aprovado: avgFps >= ORCAMENTO.orcamento_fps && externas.length === 0,
      fases,
      requisicoesExternas: externas,
      hardware: { cpu: os.cpus()[0]?.model.trim(), nucleos: os.cpus().length, gpuWebgl: gpu, so: os.release() },
    };
    mkdirSync(join(AQUI, "saida"), { recursive: true });
    writeFileSync(join(AQUI, "saida", "ultimo.json"), `${JSON.stringify(relatorio, null, 2)}\n`);
    console.log(JSON.stringify(relatorio, null, 2));
    process.exitCode = relatorio.aprovado ? 0 : 1;
  } finally {
    await navegador.close();
    await servidor.close();
  }
}

main().catch((erro) => {
  console.error(erro);
  process.exit(2);
});
