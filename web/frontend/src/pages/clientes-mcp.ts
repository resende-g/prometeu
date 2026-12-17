// Trechos copiados do README (seção "Conectar com IA (MCP)", gate H).
export const MARCADOR_VAULT = "<caminho-do-vault>";

export interface ClienteMcp {
  nome: string;
  instrucao: string;
  trecho: string;
}

export const CLIENTES_MCP: readonly ClienteMcp[] = [
  {
    nome: "Claude Code",
    instrucao: "Pela linha de comando.",
    trecho: `claude mcp add --transport stdio prometeu -- prometeu mcp serve --vault ${MARCADOR_VAULT}`,
  },
  {
    nome: "Claude Desktop",
    instrucao: "Edite claude_desktop_config.json e reinicie o Claude Desktop.",
    trecho: `{
  "mcpServers": {
    "prometeu": {
      "command": "prometeu",
      "args": ["mcp", "serve", "--vault", "${MARCADOR_VAULT}"]
    }
  }
}`,
  },
  {
    nome: "Codex",
    instrucao: "Edite ~/.codex/config.toml.",
    trecho: `[mcp_servers.prometeu]
command = "prometeu"
args = ["mcp", "serve", "--vault", "${MARCADOR_VAULT}"]`,
  },
  {
    nome: "Hermes",
    instrucao: "Edite ~/.hermes/config.yaml.",
    trecho: `mcp_servers:
  prometeu:
    command: "prometeu"
    args: ["mcp", "serve", "--vault", "${MARCADOR_VAULT}"]`,
  },
];
