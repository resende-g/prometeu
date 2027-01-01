import { Pagina } from "../components/Pagina";
import { PainelIA } from "../components/paineis/PainelIA";
import { ROTAS } from "../rotas";
import { CLIENTES_MCP, MARCADOR_VAULT } from "./clientes-mcp";

export function ConectarIA() {
  return (
    <Pagina
      titulo={ROTAS["conectar-ia"].rotulo}
      apoio="Deixe a sua IA consultar as notas. Ela só lê: não cria nem altera nada no vault."
    >
      <PainelIA />
      <details className="a-mao">
        <summary>Configurar à mão</summary>
        <p>
          <code>prometeu mcp serve</code> expõe o grafo, somente leitura, a um cliente de IA por stdio, sem rede. Troque{" "}
          <code>{MARCADOR_VAULT}</code> pelo caminho absoluto do seu vault. O cliente de IA que você configurar decide o
          que envia ao provedor dele.
        </p>
        {CLIENTES_MCP.map((c) => (
          <article key={c.nome}>
            <h3>{c.nome}</h3>
            <p>{c.instrucao}</p>
            <pre>
              <code>{c.trecho}</code>
            </pre>
          </article>
        ))}
      </details>
    </Pagina>
  );
}
