import { CLIENTES_MCP, MARCADOR_VAULT } from "./clientes-mcp";

export function ConectarIA() {
  return (
    <section className="chapa pagina" aria-labelledby="t-conectar">
      <h1 id="t-conectar">Conectar com IA</h1>
      <p>
        <code>prometeu mcp serve</code> expõe o grafo, somente leitura, a um cliente de IA por
        stdio, sem rede. Troque <code>{MARCADOR_VAULT}</code> pelo caminho absoluto do seu vault.
        O cliente de IA que você configurar decide o que envia ao provedor dele.
      </p>
      {CLIENTES_MCP.map((c) => (
        <article key={c.nome}>
          <h2>{c.nome}</h2>
          <p>{c.instrucao}</p>
          <pre>
            <code>{c.trecho}</code>
          </pre>
        </article>
      ))}
    </section>
  );
}
