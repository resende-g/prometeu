import { Carregando, Erro } from "../components/Aviso";
import { formatarBytes, type Estado } from "./estado";

export interface ConfigServidor {
  vault: string;
  watch: boolean;
  limite_upload_bytes: number;
  versao: string;
  pode_trocar_vault?: boolean;
  /** Aplicativo de celular: não lê documentos, não conecta IA e não se atualiza sozinho. */
  movel?: boolean;
}

interface Props {
  estado: Estado<ConfigServidor>;
  reduzirTransparencia: boolean;
  aoAlternar: (valor: boolean) => void;
}

export function Configuracoes({ estado, reduzirTransparencia, aoAlternar }: Props) {
  return (
    <section className="chapa pagina" aria-labelledby="t-config">
      <h1 id="t-config">Configurações</h1>
      {estado.tipo === "carregando" && <Carregando />}
      {estado.tipo === "erro" && <Erro mensagem={estado.mensagem} />}
      {estado.tipo === "pronto" && (
        <dl>
          <dt>Vault (somente exibição)</dt>
          <dd>
            <code>{estado.dados.vault}</code>
          </dd>
          <dt>Indexação contínua (--watch)</dt>
          <dd>{estado.dados.watch ? "Ligada" : "Desligada"}</dd>
          <dt>Limite de upload</dt>
          <dd>{formatarBytes(estado.dados.limite_upload_bytes)}</dd>
          <dt>Versão</dt>
          <dd>{estado.dados.versao}</dd>
        </dl>
      )}
      <label>
        <input
          type="checkbox"
          checked={reduzirTransparencia}
          onChange={(e) => aoAlternar(e.target.checked)}
        />{" "}
        Reduzir transparência
      </label>
    </section>
  );
}
