# Prometeu — Diretrizes de interface

**Versão:** 1.0
**Status:** CLI e notas do Obsidian descrevem o que existe na `main` (0.2.1); a interface web (gate I, 0.3.0) já tem código nesta branch e tem design aprovado próprio em `docs/design/ui-ux.md`

## 1. Princípios

- Estado verdadeiro: nenhuma tela, saída ou imagem sugere funcionalidade que não existe.
- Local visível: o usuário sabe que nada sai da máquina e o que cada comando escreve.
- Erro com código estável, nunca só com cor ou texto vago.
- Texto de documento nunca aparece em log.
- Acessibilidade: contraste AA, estado não dependente só de cor, movimento reduzido respeitado.

## 2. CLI (existe)

O que vale hoje, conferido em `prometeu --help` na `main`:

- Dois comandos: `prometeu convert` (PDF textual → EPUB 3) e `prometeu ingest` (PDF, EPUB, DOCX → notas no vault).
- Mensagens e ajuda em português.
- Diagnósticos com código estável (por exemplo `VAULT_NOTE_EDITED`, `VAULT_BACKUP_SAVED`) e código de saída por categoria (ver `docs/architecture.md`, "Erros").
- Saída sem cor obrigatória; se cor for acrescentada no futuro, ela segue os tokens e **sempre** acompanha um texto ou código (vermelho só para erro, nunca como único sinal), e é desligada fora de terminal interativo e com `NO_COLOR`.
- Logs mostram etapas, contagens e códigos; nunca o texto integral do documento nem caracteres de controle de terminal.

## 3. Obsidian (existe)

O Prometeu escreve só dentro de `prometeu/` e `.prometeu/` do vault; a identidade visual **não** entra nas notas:

- nada de CSS, snippet, tema, ícone ou cor injetados no vault;
- a nota gerada é Markdown simples: frontmatter de proveniência, âncoras `^p-…` e a linha-sentinela que separa a parte gerada da parte do usuário;
- a aparência é a do tema que o usuário escolheu no Obsidian.

Se um dia houver um snippet CSS opcional com a paleta do Prometeu, ele será um arquivo à parte, instalado só por decisão explícita do usuário.

## 4. Interface web (planejada, gate I)

A interface web ainda não existe. O design aprovado está em [`docs/design/ui-ux.md`](../design/ui-ux.md), que define tema **claro**, verde de destaque e vidro branco (§8, com valores marcados como provisórios até a conferência no kit Figma). **Este documento não altera aquela decisão.**

### Proposta: interface web na identidade d-BMO (não aprovada)

> **Aplicada em 2026-12-21** (gate J, `docs/design/ui-ux.md` §8.6), com ajustes conferidos por teste: primária `#B51D2A`, anel de foco `#FF4D5A` e perigo `#FF6B74` (o `#D92332` não passava 3:1 sobre o grafite), e cores de nó claras por tipo em vez de forma.

A proposta é a interface usar a mesma família visual do README e do d-BMO: escura, com vermelho de sinal. Mudanças nos tokens do `ui-ux.md` §8.1:

| Token (`ui-ux.md` §8.1) | Hoje (provisório) | Proposta | Observação |
|---|---|---|---|
| `--bg` | `#f5f7f6` | `#090A0C` | preto da marca |
| `--bg-elevated` | `#ffffff` | `#24272B` | grafite |
| `--glass-bg` | `rgba(255,255,255,0.7)` | `rgba(36,39,43,0.72)` | vidro grafite |
| `--glass-border` | `rgba(0,0,0,0.1)` | `rgba(213,215,217,0.16)` | borda prata translúcida |
| `--text` | `#1a1d1b` | `#F2F0EB` | 17,39:1 sobre o fundo |
| `--text-muted` | `#5a645d` | `#AEB3B8` | 9,37:1 sobre o fundo, 7,10:1 sobre grafite |
| `--accent` | `#1e7a4a` | `#D5D7D9` | links e foco em prata (vermelho não passa AA em texto pequeno) |
| `--accent-hover` | `#2aa85e` | `#F2F0EB` | |
| `--focus-ring` | `#1e7a4a` | `#D92332` | anel de foco é gráfico (3:1 basta: 4,00:1 sobre o fundo) |
| `--danger` | `#c0392b` | `#D92332` + ícone e texto | nunca só a cor |
| `--warning` | `#b8860b` | `#F2F0EB` com contorno tracejado e ícone | amarelo não é cor da marca |
| `--success` | `#1e7a4a` | `#D5D7D9` com ícone de confirmação | verde não é cor da marca |

Cores dos nós do grafo (`--node-*`, hoje dez cores, entre elas azul, roxo, laranja e verde): a proposta é trocar por **forma + rótulo + tom** dentro da paleta, porque dez matizes não cabem nela:

| Grupo | Tom | Forma |
|---|---|---|
| documento | off-white `#F2F0EB` | quadrado |
| seção, trecho | prata `#D5D7D9` / `#AEB3B8` | círculo pequeno |
| norma, julgado | vermelho `#D92332` | losango / triângulo |
| órgão, obra, pessoa | vermelho escuro `#8F1722` com contorno vermelho | hexágono / livro / círculo com anel |
| tag, URL | prata industrial com contorno tracejado | círculo vazado |

E nos demais itens do §8:

- **§8.3 sombras:** em fundo escuro, sombra quase não aparece; trocar por contorno prata translúcido e diferença de tom (grafite sobre preto).
- **§8.4 vidro:** mantido, mas grafite em vez de branco; o modo "reduzir transparência" (§8.5) continua igual, caindo para `#24272B` sólido.
- **§8.2 tipografia:** sem mudança (mesmas pilhas do sistema); o logotipo em blocos entraria como SVG.
- **Kit Figma:** a licença e a atribuição continuam necessárias se ícones do kit forem usados; as cores do kit deixariam de valer.

Prós: uma identidade só (README, d-BMO e interface), grafo vermelho sobre preto como na capa, menos cores para manter. Contras: contraria o `ui-ux.md` aprovado e o kit escolhido; o grafo com 10⁴ nós perde a distinção por matiz e passa a depender de forma e filtro; tema escuro só (um tema claro exigiria um segundo conjunto de tokens).

## 5. Critérios de revisão

Uma superfície está alinhada quando:

1. usa os tokens de uma fonte única;
2. mostra estado verdadeiro;
3. não sugere funcionalidade inexistente;
4. passa no contraste AA;
5. funciona com `prefers-reduced-motion` e sem depender só de cor.
