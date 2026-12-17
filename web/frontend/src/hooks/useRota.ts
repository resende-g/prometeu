import { useSyncExternalStore } from "react";
import { EVENTO_ROTA, resolverRota, type IdRota } from "../rotas";

function assinar(aviso: () => void): () => void {
  window.addEventListener("popstate", aviso);
  window.addEventListener(EVENTO_ROTA, aviso);
  return () => {
    window.removeEventListener("popstate", aviso);
    window.removeEventListener(EVENTO_ROTA, aviso);
  };
}

export function useRota(): IdRota {
  const caminho = useSyncExternalStore(assinar, () => window.location.pathname);
  return resolverRota(caminho);
}
