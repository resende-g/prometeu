import { useState } from "react";
import { acionar } from "../../api/cliente";
import { mensagemDeErro } from "../../hooks/useApi";
import { nomeDaPasta } from "../../pages/estado";
import { Icone } from "../Icone";
import { Situacao, type Acao } from "./Situacao";

/** Configurações: mostra a pasta de notas aberta e troca por outra. */
export function SecaoVault({
  vault,
  podeTrocar,
  movel = false,
}: {
  vault: string;
  podeTrocar: boolean;
  /** No celular o caminho inteiro é interno do sistema: só o nome da pasta diz algo. */
  movel?: boolean;
}) {
  const [acao, setAcao] = useState<Acao>({ tipo: "ocioso" });
  const trocar = () => {
    setAcao({ tipo: "trabalhando", texto: "Escolha a pasta na janela que abriu…" });
    acionar("/api/vault/trocar", { silenciosa: true })
      .then((d) =>
        // Quando troca, o aplicativo recarrega a janela inteira no vault novo.
        setAcao(
          (d as { trocou: boolean }).trocou
            ? { tipo: "trabalhando", texto: "Abrindo o outro vault…" }
            : { tipo: "ok", texto: "O vault continua o mesmo." },
        ),
      )
      .catch((e: unknown) => setAcao({ tipo: "erro", texto: mensagemDeErro(e) }));
  };
  return (
    <section aria-labelledby="cfg-vault">
      <h2 id="cfg-vault">
        <Icone nome="pasta" size={18} /> Vault
      </h2>
      <p className="painel__caminho">{movel ? nomeDaPasta(vault) : vault}</p>
      {podeTrocar ? (
        <div className="painel__linha">
          <button type="button" className="painel__acao" onClick={trocar} disabled={acao.tipo === "trabalhando"}>
            <Icone nome="pasta" size={16} /> Mudar de vault
          </button>
          <Situacao acao={acao} />
        </div>
      ) : (
        <p className="painel__dica">
          No navegador, o vault é escolhido ao abrir: <code>prometeu graph serve --vault &lt;pasta&gt;</code>. No
          aplicativo do Windows, o botão de mudar fica aqui.
        </p>
      )}
    </section>
  );
}
