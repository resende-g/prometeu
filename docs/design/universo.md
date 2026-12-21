# Gate J — Universo: céu do conhecimento, mapa para agentes e integração

**Data:** 2026-12-21. **Origem:** pedido do Gabriel: interface semelhante à referência em vídeo (tema de céu do Obsidian, com as notas como estrelas), sem copiar o Obsidian; incorporar as skills de [obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills); o Prometeu como complemento do Obsidian, do Hermes, do Claude e do que mais houver na máquina; e um caminho mapeado para o agente conectado por MCP achar as notas mais rápido do que só com o Obsidian.

## 1. O que o gate entrega

| Tarefa | Entrega | Onde |
|---|---|---|
| J1 | Mapa do vault: pastas, documentos centrais com caminho, entidades e tags de topo; ferramenta MCP `mapa`; `/api/mapa`; pasta de cada nó no subgrafo | `graph/consultas.py`, `mcp/tools/mapa.py`, `web/api.py` |
| J2 | Skills do Obsidian (MIT) e skill do Prometeu empacotadas; `prometeu integrar` detecta Obsidian, Claude Code, Claude Desktop, Hermes, Codex e `~/.agents` e instala as skills | `skills/`, `application/integracao.py`, `cli/integrar.py` |
| J3 | Tela inicial Universo e identidade escura na interface toda | `web/frontend/src/components/Universo.tsx`, `src/universo/` |

## 2. A rota mapeada (J1)

Só com o Obsidian, um agente precisa listar pastas, abrir notas e seguir links para se orientar, e cada passo custa uma chamada e contexto. O Prometeu já mantém o índice SQLite (`.prometeu/indice.sqlite`, com FTS5 e sinapses); o `mapa` transforma isso numa primeira resposta pequena (teto de 32 KiB):

- `pastas`: cada pasta com o número de notas (até 60, mais `total_pastas`);
- `documentos_centrais`: os documentos com mais ligações, com `caminho` do arquivo, prontos para abrir sem busca (12 por padrão, até 40);
- `entidades_centrais`: até 10 por tipo (normas, julgados, órgãos, obras, pessoas, URLs);
- `tags`: as 15 mais usadas;
- `roteiro`: qual ferramenta usar depois (`buscar` → `vizinhanca` → `caminho` → `ler_nota`).

A skill `prometeu` (J2) diz ao agente para chamar `mapa` antes de qualquer varredura. Nada muda no esquema do índice: o mapa é SQL literal com parâmetros sobre as tabelas que já existem.

## 3. Integração (J2)

- **Detecção sem rede e sem executar nada:** pastas de configuração (`~/.claude`, `~/.hermes`, `~/.codex`, `~/.agents`, a do Claude Desktop) e executáveis no `PATH`; o `obsidian.json` do Obsidian é só lido, com teto de 1 MiB, para saber se o vault está registrado.
- **Skills:** copiadas para `<pasta de skills do agente>/<nome>/` com o marcador `.prometeu-skill`. Skill com o mesmo nome sem o marcador (por exemplo, o plugin oficial do Obsidian já instalado) é mantida intacta. A cópia vai para um temporário ao lado e troca de uma vez.
- **MCP:** a configuração de cada cliente **não** é editada; o comando ou trecho é impresso (os mesmos do README).
- **Skills do Obsidian incorporadas:** `obsidian-markdown`, `obsidian-bases`, `json-canvas`, `obsidian-cli` e `defuddle`, sem alteração, do commit `43d0e1f` (licença MIT em `src/prometeu/skills/obsidian/LICENSE`, atribuição em `NOTICE`). `obsidian-headless` e `knap` ficaram de fora: sincronização em nuvem e geração de modelos não são do escopo local do Prometeu.

## 4. Universo (J3)

Inspirado na referência, sem copiá-la:

| Referência | Universo |
|---|---|
| Nebulosa roxa | Fumaça e brasa na paleta do Prometeu (`--ceu-fumaca`, `--ceu-brasa`) |
| Globo aramado no centro | Brasa dentro de uma esfera armilar (instrumento de navegação: o mapa) |
| Anéis de estrelas | Órbitas por tipo de nota ou por pasta do vault, com poeira decorativa |
| Linhas brancas ao passar o mouse | Feixes de fogo do nó em foco para cada vizinho |
| "Every note a node. Every link a line." | "Cada nota, uma estrela. Cada ligação, um feixe." |

Decisões:

- **Posição determinística:** o ângulo de cada estrela vem do hash FNV-1a do id; a mesma nota fica sempre no mesmo lugar. Nebulosa e poeira usam semente fixa.
- **Sem dependência nova:** canvas 2D; a geometria é pura (`universo/cena.ts`) e testada; o desenho está em `universo/desenho.ts`.
- **Estado verdadeiro:** "Ao vivo" só quando o servidor roda com `--watch`; senão "Índice parado". Resultado parcial do `/api/grafo` é dito no rodapé.
- **Acessibilidade:** o canvas tem descrição; busca, lista de órbitas, cartão, painel e ajustes são HTML; `/` foca a busca, Esc limpa; `prefers-reduced-motion` para o giro e o pulso; nomes sobrepostos são omitidos no quadro em vez de empilhados.
- **Identidade escura na interface toda:** a proposta pendente de `docs/brand/UI_GUIDELINES.md` §4 foi aplicada (tokens em `tokens.css`, contraste AA conferido em `tokens.test.ts`). Ver `ui-ux.md` §8.6.

## 5. Fora deste gate

- Organizar documentos ingeridos em subpastas por assunto: hoje a organização é por tipo (`prometeu/documentos`, `normas`, `julgados`…), e o céu por pasta já mostra as pastas do usuário. Classificar por assunto sem LLM pede regra própria e decisão de design.
- Gerar `.base` e `.canvas` no vault a partir do mapa (as skills já ensinam o agente a fazê-lo).
- Modo "cérebro" 3D da referência.
- Smoke test manual no Obsidian e CI hospedado deste gate.
