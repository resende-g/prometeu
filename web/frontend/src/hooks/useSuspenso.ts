import { useEffect, type RefObject } from "react";

/**
 * Painel ou menu aberto por um botão: fecha ao clicar fora de `caixa` ou com Esc. O Esc devolve o
 * foco ao `botao` e para aqui, sem limpar também a busca ou a seleção do cosmos.
 */
export function useSuspenso(
  aberto: boolean,
  fechar: () => void,
  caixa: RefObject<HTMLElement | null>,
  botao: RefObject<HTMLElement | null>,
): void {
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: PointerEvent) => {
      if (!caixa.current?.contains(e.target as Node)) fechar();
    };
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopImmediatePropagation();
      fechar();
      botao.current?.focus();
    };
    document.addEventListener("pointerdown", fora);
    window.addEventListener("keydown", tecla, true);
    return () => {
      document.removeEventListener("pointerdown", fora);
      window.removeEventListener("keydown", tecla, true);
    };
  }, [aberto, fechar, caixa, botao]);
}
