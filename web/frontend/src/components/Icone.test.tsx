import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ICONES, Icone, type NomeIcone } from "./Icone";

// Classe que o lucide-react põe em cada SVG: "lucide lucide-<nome-kebab>".
const ESPERADO: Record<NomeIcone, string> = {
  upload: "lucide-file-plus",
  conhecimento: "lucide-layers",
  "conectar-ia": "lucide-link",
  configuracoes: "lucide-settings",
  termos: "lucide-lock-keyhole",
  buscar: "lucide-search",
  filtrar: "lucide-filter",
  mostrar: "lucide-eye",
  ocultar: "lucide-eye-off",
  expandir: "lucide-expand",
  erro: "lucide-triangle-alert",
  carregando: "lucide-loader-circle",
  confirmar: "lucide-check",
};

describe("Icone (lucide-react)", () => {
  it("mapeia exatamente os usos da tabela de grafo-mcp.md", () => {
    expect(Object.keys(ICONES).sort()).toEqual(Object.keys(ESPERADO).sort());
  });

  it.each(Object.keys(ESPERADO) as NomeIcone[])(
    "renderiza %s como SVG decorativo com a classe lucide esperada",
    (nome) => {
      const html = renderToStaticMarkup(<Icone nome={nome} />);
      expect(html.startsWith("<svg")).toBe(true);
      expect(html).toContain(ESPERADO[nome]);
      expect(html).toContain('aria-hidden="true"');
    },
  );

  it("repassa tamanho e classe ao SVG", () => {
    const html = renderToStaticMarkup(
      <Icone nome="buscar" size={32} className="extra" />,
    );
    expect(html).toContain('width="32"');
    expect(html).toContain("extra");
  });
});
