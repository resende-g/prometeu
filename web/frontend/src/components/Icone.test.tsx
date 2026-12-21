import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ICONES, Icone, type NomeIcone } from "./Icone";
import { ICONES_KIT } from "./iconesKit";

describe("Icone (folha de ícones do Prometeu)", () => {
  it("todo nome de uso aponta para um desenho da folha", () => {
    for (const desenho of Object.values(ICONES)) expect(ICONES_KIT[desenho]).toBeDefined();
  });

  it.each(Object.keys(ICONES) as NomeIcone[])("%s vira SVG decorativo em currentColor", (nome) => {
    const html = renderToStaticMarkup(<Icone nome={nome} />);
    expect(html.startsWith("<svg")).toBe(true);
    expect(html).toContain('aria-hidden="true"');
    expect(html).toContain(`data-icone="${nome}"`);
    expect(html).toContain("currentColor");
    expect(html).not.toContain("#717171");
  });

  it("recorta a célula 24 × 24 da folha e repassa tamanho e classe", () => {
    const html = renderToStaticMarkup(<Icone nome="buscar" size={32} className="extra" />);
    const { x, y } = ICONES_KIT.buscar;
    expect(html).toContain(`viewBox="${x} ${y} 24 24"`);
    expect(html).toContain('width="32"');
    expect(html).toContain("extra");
  });
});
