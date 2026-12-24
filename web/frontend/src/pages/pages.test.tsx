import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { mudarAjustes } from "../universo/estado";
import { Conhecimento } from "./Conhecimento";
import { ConectarIA } from "./ConectarIA";
import { Configuracoes } from "./Configuracoes";
import { ErroAuth } from "./ErroAuth";
import { Inicio } from "./Inicio";
import { Termos } from "./Termos";
import type { ItemEnvio } from "../hooks/useFilaEnvio";
import { Upload } from "./Upload";
import { Navegacao } from "../components/Navegacao";
import { GRAFO_EXEMPLO } from "../grafo/exemplo";

const html = (el: React.ReactElement): string => renderToStaticMarkup(el);
const CONFIG = {
  vault: "C:\\cofre\\secreto",
  watch: true,
  limite_upload_bytes: 52428800,
  versao: "0.3.0",
};

describe("Navegação", () => {
  it("a dock só tem ícones com nome, sem logotipo nem barra", () => {
    const m = html(<Navegacao atual="inicio" fila={{ itens: [], limiteBytes: 1024, adicionar: () => {} }} />);
    expect(m).not.toContain("<img");
    expect(m).not.toContain("Conhecimento local");
    expect(m).toContain('aria-expanded="false"');
    expect(m).toContain('aria-label="Enviar documentos"');
    expect(m).not.toContain("aria-current");
    expect(html(<Navegacao atual="conhecimento" fila={{ itens: [], limiteBytes: 1024, adicionar: () => {} }} />)).toContain(
      'aria-current="page"',
    );
  });
});

describe("Início (Universo)", () => {
  it("carregando", () => {
    expect(html(<Inicio estado={{ tipo: "carregando" }} />)).toContain("Carregando");
  });
  it("erro mostra mensagem e papel alert", () => {
    const m = html(<Inicio estado={{ tipo: "erro", mensagem: "Falhou." }} />);
    expect(m).toContain("Falhou.");
    expect(m).toContain('role="alert"');
  });
  it("vazio orienta a enviar um documento", () => {
    const vazio = { ...GRAFO_EXEMPLO, nos: [], arestas: [], total_nos: 0, total_arestas: 0 };
    const m = html(<Inicio estado={{ tipo: "pronto", dados: vazio }} />);
    expect(m).toContain("Nenhum documento");
    expect(m).toContain('href="/upload"');
  });
  it("com dados mostra o céu, as órbitas e as contagens", () => {
    const m = html(<Inicio estado={{ tipo: "pronto", dados: GRAFO_EXEMPLO }} />);
    expect(m).toContain("Prometeu");
    expect(m).toContain("12 notas em");
    expect(m).toContain("Documentos");
    expect(m).toContain("Cada nota, uma estrela.");
  });
});

describe("Conhecimento", () => {
  it("carregando e erro", () => {
    expect(html(<Conhecimento estado={{ tipo: "carregando" }} />)).toContain("Carregando");
    expect(html(<Conhecimento estado={{ tipo: "erro", mensagem: "Sem índice." }} />)).toContain(
      "Sem índice.",
    );
  });
  it("vazio", () => {
    const vazio = { ...GRAFO_EXEMPLO, nos: [], arestas: [], total_nos: 0, total_arestas: 0 };
    const m = html(<Conhecimento estado={{ tipo: "pronto", dados: vazio }} />);
    expect(m).toContain("grafo está vazio");
  });
  it("pronto monta o grafo", () => {
    const m = html(<Conhecimento estado={{ tipo: "pronto", dados: GRAFO_EXEMPLO }} />);
    expect(m).toContain("grafo");
  });
  it("abre como árvore quando o cosmos está na vista Árvore, e como rede nas outras", () => {
    const marcada = () =>
      /<input type="radio"[^>]*checked=""[^>]*\/>\s*([^<]+)/.exec(
        html(<Conhecimento estado={{ tipo: "pronto", dados: GRAFO_EXEMPLO }} />),
      )?.[1];
    expect(marcada()).toBe("Rede");
    mudarAjustes({ vista: "arvore" });
    expect(marcada()).toBe("Árvore");
    mudarAjustes({ vista: "universo" });
  });
});

describe("Upload", () => {
  const fila = (itens: ItemEnvio[]) => ({ itens, limiteBytes: 52428800, adicionar: () => {} });
  it("estado inicial indica o limite e formatos, e aceita vários arquivos", () => {
    const m = html(<Upload fila={fila([])} />);
    expect(m).toContain("50 MiB");
    expect(m).toContain("PDF");
    expect(m).toContain('type="file"');
    expect(m).toContain("multiple");
    expect(m).not.toContain('role="status"');
  });
  it("mostra o andamento de cada arquivo e o resumo", () => {
    const m = html(
      <Upload
        fila={fila([
          { id: 1, nome: "a.pdf", estado: { tipo: "concluida" } },
          { id: 2, nome: "b.epub", estado: { tipo: "erro", mensagem: "Formato não reconhecido." } },
          { id: 3, nome: "c.docx", estado: { tipo: "enviando" } },
          { id: 4, nome: "d.pdf", estado: { tipo: "na-fila" } },
        ])}
      />,
    );
    expect(m).toContain("1 de 4 prontos, 1 com erro");
    for (const t of ["a.pdf", "virou nota", "Formato não reconhecido.", "Enviando", "Na fila"]) {
      expect(m).toContain(t);
    }
    expect(m).toContain('role="alert"');
  });
});

describe("Conectar com IA", () => {
  it("traz um trecho por cliente do README (4 clientes)", () => {
    const m = html(<ConectarIA />);
    for (const nome of ["Claude Code", "Claude Desktop", "Codex", "Hermes"]) {
      expect(m).toContain(nome);
    }
    expect(m).toContain("prometeu mcp serve");
    expect(m).toContain("mcpServers");
    expect(m).toContain("mcp_servers");
  });
  it("usa marcador no lugar do caminho do vault", () => {
    expect(html(<ConectarIA />)).toContain("&lt;caminho-do-vault&gt;");
  });
});

describe("Configurações", () => {
  it("mostra vault, watch e limite só para leitura", () => {
    const m = html(
      <Configuracoes estado={{ tipo: "pronto", dados: CONFIG }} reduzirTransparencia={false} aoAlternar={() => {}} />,
    );
    expect(m).toContain("C:\\cofre\\secreto");
    expect(m).toContain("--watch");
    expect(m).toContain("50 MiB");
    expect(m).not.toMatch(/<input[^>]*name="vault"/);
    expect(m).toContain("Reduzir transparência");
  });
  it("carregando e erro", () => {
    const p = { reduzirTransparencia: false, aoAlternar: () => {} };
    expect(html(<Configuracoes {...p} estado={{ tipo: "carregando" }} />)).toContain("Carregando");
    expect(html(<Configuracoes {...p} estado={{ tipo: "erro", mensagem: "Ops." }} />)).toContain("Ops.");
  });
});

describe("Termos", () => {
  it("diz local, sem conta/telemetria/cookies, LGPD, sem alegar ISO", () => {
    const m = html(<Termos />);
    expect(m).toContain("local");
    expect(m).toContain("conta");
    expect(m).toContain("telemetria");
    expect(m).toContain("cookies");
    expect(m).toContain("LGPD");
    expect(m).not.toMatch(/certificad[oa]/i);
    expect(m).toContain("não alega");
  });
});

describe("Erro de autenticação", () => {
  it("mensagem curta e botão Fechar janela", () => {
    const m = html(<ErroAuth aoFechar={() => {}} />);
    expect(m).toContain("Fechar janela");
    expect(m).toContain("<button");
    expect(m.length).toBeLessThan(1500);
  });
});

describe("vazamentos", () => {
  it("caminho do vault só aparece em Configurações", () => {
    const outras = [
      html(<Inicio estado={{ tipo: "carregando" }} />),
      html(<Termos />),
      html(<ConectarIA />),
      html(<ErroAuth aoFechar={() => {}} />),
    ].join("");
    expect(outras).not.toContain("cofre");
  });
});
