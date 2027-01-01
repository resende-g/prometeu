export type Estado<T> =
  | { tipo: "carregando" }
  | { tipo: "erro"; mensagem: string }
  | { tipo: "pronto"; dados: T };

/** Resposta de `/api/config`. */
export interface ConfigServidor {
  vault: string;
  watch: boolean;
  limite_upload_bytes: number;
  versao: string;
  pode_trocar_vault?: boolean;
  /** Aplicativo de celular: não lê documentos, não conecta IA e não se atualiza sozinho. */
  movel?: boolean;
}

export function formatarBytes(n: number): string {
  const mib = n / (1024 * 1024);
  return Number.isInteger(mib) ? `${mib} MiB` : `${mib.toFixed(1)} MiB`;
}

/** `C:\Users\ana\Notas` e `/home/ana/Notas` → `Notas`. */
export function nomeDaPasta(caminho: string): string {
  return caminho.split(/[\\/]/).filter(Boolean).at(-1) ?? caminho;
}

/** `1234, "nota", "notas"` → `1.234 notas`. */
export function plural(n: number, um: string, varios: string): string {
  return `${n.toLocaleString("pt-BR")} ${n === 1 ? um : varios}`;
}
