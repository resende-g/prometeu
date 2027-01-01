import { describe, expect, it } from "vitest";
import { motivoDaFalha } from "./useFilaEnvio";

describe("motivoDaFalha", () => {
  it("explica os casos comuns e mostra o código dos demais", () => {
    expect(motivoDaFalha("PDF_VISUAL_ONLY_CONTENT")).toContain("digitalizado");
    expect(motivoDaFalha("PDF_ENCRYPTED")).toContain("senha");
    expect(motivoDaFalha("INPUT_FORMAT_UNKNOWN")).toContain("nem Markdown (texto em UTF-8)");
    expect(motivoDaFalha("INPUT_TOO_LARGE")).toContain("grande demais");
    expect(motivoDaFalha("ZIP_LIMIT")).toBe("Não foi possível ler (ZIP_LIMIT).");
    expect(motivoDaFalha()).toContain("INGEST_FAILED");
  });
});
