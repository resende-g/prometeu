# Prometeu — Diretrizes de interface

**Versão:** 2.0 (2026-12-21)
**Status:** CLI e notas do Obsidian descrevem o que existe; a interface web (gate I) e o desktop usam a identidade da arte-mestra desde 2026-12-21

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

## 4. Interface web (gate I, aplicada em 2026-12-21)

A interface web segue a identidade da arte-mestra. Desde 2026-12-31, a pedido do mantenedor, ela tem menu lateral com nomes, no lugar da dock de ícones de 2026-12-22; o vidro escuro continua sobre o cosmos. Isto substitui o tema claro, o verde e o vidro branco de [`docs/design/ui-ux.md`](../design/ui-ux.md) §8; telas, fluxos, segurança e acessibilidade daquele documento continuam valendo.

Tokens em `web/frontend/src/styles/tokens.css`, conferidos por `tokens.test.ts` (existência, contraste AA e sincronia com as cores do grafo):

| Token | Valor | Observação |
|---|---|---|
| `--bg` | `#000000` | tinta: o fundo da arte |
| `--bg-elevated` | `#121110` | carvão |
| `--chapa-bg` | `rgba(20,18,17,0.36)` | vidro: carvão translúcido sobre o cosmos |
| `--chapa-blur` | `blur(18px) saturate(170%) brightness(0.55)` | o que passa por trás; o `brightness` mantém o texto legível (≥ 4,5:1) até sobre o núcleo aceso |
| `--vidro-fio` / `--vidro-brilho` | osso a 20% / gradiente de osso | contorno e reflexo do vidro |
| `--chapa-borda` | `#5F5A54` | aço escuro |
| `--text` | `#EBD5B3` | osso, 14,70:1 sobre o fundo |
| `--text-muted` | `#B5AEA6` | aço claro, 8,60:1 sobre o carvão |
| `--primary` / `--primary-on` | `#EBD5B3` / `#000000` | botão: tinta osso, letra preta |
| `--brasa` | `#EC2024` | ícone da seção atual no menu, sublinhado dos links, foco |
| `--accent` | `#F23A3A` | brasa de texto (4,89:1 sobre o carvão) |
| `--focus-ring` | `#EC2024` | gráfico: 4,31:1 sobre o carvão; sobre o aço, o anel é tinta preta |
| `--danger` | `#FF5A55` + ícone e texto | nunca só a cor |
| `--warning` | `#F0B45E` + ícone e texto | o tom do miolo da chama |
| `--node-*` | DESIGN_TOKENS §2 | dez tons de osso, fogo, brasa e aço |

Componentes:

- **Menu** (`components/Navegacao.tsx`): coluna preta de 16rem à esquerda, com ícone e nome de cada seção; a atual fica numa placa clara, com o ícone em brasa. Em cima, o busto e o nome do aplicativo; embaixo, o nome da pasta de notas, sem o caminho. Até 860 px, vira uma barra embaixo, com o nome sob o ícone.
- **Controles do cosmos** (`components/ControlesDoCeu.tsx`): busca, vistas, Ajustes, Filtrar e Criar nota no alto do Universo. Os painéis abrem sob o botão, um por vez, e fecham com Esc ou com um clique fora. No telefone, Ajustes e Filtrar mostram só o ícone, com o nome no `aria-label`.
- **Painéis, busca e cartões:** `.chapa`, vidro escuro com fio de luz no topo, cantos de 16 px. No CSS, `-webkit-backdrop-filter` vem **antes** de `backdrop-filter`: na ordem inversa o minificador apaga a segunda e o desfoque some.
- **Páginas** (`components/Pagina.tsx`): título em Poppins 600, uma linha que diz para que a página serve e, à direita, as ações. Só a primeira letra maiúscula, sem rótulos em caixa alta.
- **Botões:** sempre com texto. O principal é osso cheio, um por tela; os outros têm contorno. O botão diz o que acontece ("Receber todas") e o resultado usa a mesma palavra ("Coletas recebidas").
- **Grafo:** fundo preto, rótulos em osso, arestas em aço apagado; o filtro mostra a amostra de cor ao lado do nome de cada tipo.
- **Reduzir transparência** (`prefers-reduced-transparency` ou a opção em Configurações): painéis em carvão sólido.

Tema escuro só. Um tema claro exigiria um segundo conjunto de tokens e não está previsto.

## 5. Desktop (`apps/desktop`)

O desktop alpha usa os mesmos tokens em `apps/desktop/src/styles.css`: barra lateral em carvão com o logotipo, item ativo em placa de aço, botão primário em osso que vira brasa no hover, busto na tela inicial e no ícone (`src-tauri/icons/icon.png`).

## 6. Critérios de revisão

Uma superfície está alinhada quando:

1. usa os tokens de uma fonte única;
2. mostra estado verdadeiro;
3. não sugere funcionalidade inexistente;
4. passa no contraste AA;
5. funciona com `prefers-reduced-motion` e sem depender só de cor.
