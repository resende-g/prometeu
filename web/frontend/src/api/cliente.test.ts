import { describe, expect, it, vi } from "vitest";
import { ErroApi, extrairToken, requisitar } from "./cliente";

describe("token", () => {
  it("extrai o token do fragmento #t=", () => {
    expect(extrairToken("#t=abc123")).toBe("abc123");
  });
  it("sem fragmento válido não há token", () => {
    expect(extrairToken("")).toBeNull();
    expect(extrairToken("#outro=1")).toBeNull();
    expect(extrairToken("#t=")).toBeNull();
  });
});

describe("requisitar", () => {
  it("manda o token no cabeçalho X-Prometeu-Token e devolve o JSON", async () => {
    const f = vi.fn(async () => new Response('{"ok":true}', { status: 200 }));
    const dados = await requisitar("/api/config", { token: "tk", buscar: f });
    expect(dados).toEqual({ ok: true });
    const init = (f.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect((init.headers as Record<string, string>)["X-Prometeu-Token"]).toBe("tk");
  });

  it("401 vira ErroApi de autenticação", async () => {
    const f = vi.fn(
      async () =>
        new Response('{"codigo":"WEB_TOKEN_INVALID","mensagem":"Token inválido."}', {
          status: 401,
        }),
    );
    await expect(requisitar("/api/config", { token: "x", buscar: f })).rejects.toMatchObject({
      status: 401,
      codigo: "WEB_TOKEN_INVALID",
    });
  });

  it("falha de rede vira ErroApi com mensagem em português, sem expor o token", async () => {
    const f = vi.fn(async () => {
      throw new TypeError("rede");
    });
    const erro = await requisitar("/api/config", { token: "segredo", buscar: f }).catch(
      (e: unknown) => e,
    );
    expect(erro).toBeInstanceOf(ErroApi);
    expect((erro as ErroApi).message).not.toContain("segredo");
  });
});
