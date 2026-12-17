import { useEffect, useState } from "react";
import { ErroApi, requisitar } from "../api/cliente";
import type { Estado } from "../pages/estado";

export function mensagemDeErro(e: unknown): string {
  return e instanceof ErroApi ? e.message : "Algo deu errado. Tente de novo.";
}

/** GET numa rota da API local, com estados carregando/erro/pronto. */
export function useApi<T>(caminho: string, aoNegar?: () => void): Estado<T> {
  const [estado, setEstado] = useState<Estado<T>>({ tipo: "carregando" });
  useEffect(() => {
    let vivo = true;
    requisitar(caminho)
      .then((dados) => vivo && setEstado({ tipo: "pronto", dados: dados as T }))
      .catch((e: unknown) => {
        if (!vivo) return;
        if (e instanceof ErroApi && e.status === 401) aoNegar?.();
        setEstado({ tipo: "erro", mensagem: mensagemDeErro(e) });
      });
    return () => {
      vivo = false;
    };
  }, [caminho, aoNegar]);
  return estado;
}
