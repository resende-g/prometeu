# Prometeu — Design tokens

**Versão:** 2.0 (2026-12-21)
**Status:** paleta medida na arte-mestra (`fonte/prometeu-arte.png`); tipografia de títulos ainda pela pilha do sistema

## 1. Cores

Os valores foram amostrados na arte-mestra (moda dos pixels de cada região, em passos de 8) e arredondados para um tom limpo.

| Token | Nome | HEX | De onde vem na arte | Uso |
|---|---|---|---|---|
| `color.tinta` | Tinta | `#000000` | a moldura | fundo principal; texto sobre aço |
| `color.carvao` | Carvão | `#121110` | o preto da figura, com um pouco de luz | superfícies, painéis e cartões |
| `color.aco.claro` | Aço claro | `#B5AEA6` | a chapa na luz | texto de apoio, placas de aço |
| `color.aco` | Aço | `#8A837B` | a chapa, tom médio | placas de aço, contornos |
| `color.aco.escuro` | Aço escuro | `#5F5A54` | a chapa na sombra | bordas e setas (só gráfico) |
| `color.osso` | Osso | `#EBD5B3` | o logotipo | texto principal, títulos, logotipo, botão primário |
| `color.osso.claro` | Osso claro | `#F6EAD5` | o brilho do cabelo em chamas | brilho, luz da chama |
| `color.brasa` | Brasa | `#EC2024` | a chama vermelha | sinal: estado ativo, foco, marcadores, nós do grafo |
| `color.brasa.escura` | Brasa escura | `#9C1015` | o miolo da chama | profundidade da chama (só gráfico) |

Na interface web, a brasa usada como **texto** é um tom acima, `#F23A3A` (`--accent`), porque `#EC2024` fica em 4,31:1 sobre o carvão.

### Contraste medido (WCAG 2.x)

| Cor | Sobre tinta `#000000` | Sobre carvão `#121110` | Tinta preta sobre ela |
|---|---:|---:|---:|
| Osso `#EBD5B3` | 14,70:1 | 13,20:1 | 14,70:1 |
| Aço claro `#B5AEA6` | 9,57:1 | 8,60:1 | 9,57:1 |
| Aço `#8A837B` | 5,61:1 | 5,04:1 | 5,61:1 |
| Aço escuro `#5F5A54` | 3,08:1 | 2,76:1 | 3,08:1 |
| Brasa `#EC2024` | 4,80:1 | 4,31:1 | 4,80:1 |
| Brasa de texto `#F23A3A` | 5,44:1 | 4,89:1 | 5,44:1 |
| Brasa escura `#9C1015` | 2,50:1 | 2,24:1 | 2,50:1 |

Cálculo pela luminância relativa da WCAG, sem arredondar os canais. O teste `web/frontend/src/styles/tokens.test.ts` confere os pares usados na interface.

### Regras

- **Osso é a cor da voz:** texto, títulos e logotipo. Não use branco puro.
- **Brasa é sinal:** estado ativo, foco, marcadores, um traço sob o título. Nunca em grandes áreas, exceto o item ativo da navegação.
- **Aço é superfície, não texto:** sobre aço, o texto é sempre tinta preta (contraste de 5,6:1 a 9,6:1). Osso sobre aço não passa (2,6:1).
- Aço escuro e brasa escura nunca carregam informação sozinhos.
- Nenhuma cor nova sem revisão desta tabela. Os tons do grafo (§2) são a exceção documentada.
- Não dependa só da cor para comunicar estado: combine com texto, ícone ou forma.

## 2. Tipos de nó do grafo

Dez tipos não cabem em quatro cores. Os nós usam tons derivados da arte (osso, fogo, brasa e aço), todos com pelo menos 3:1 sobre o fundo; o filtro mostra a amostra da cor ao lado do nome escrito do tipo.

| Tipo | Token | HEX |
|---|---|---|
| documento | `--node-doc` | `#EBD5B3` |
| seção | `--node-secao` | `#B8A486` |
| trecho | `--node-trecho` | `#8F8170` |
| norma | `--node-norma` | `#F23A3A` |
| julgado | `--node-julgado` | `#FF7A66` |
| órgão | `--node-orgao` | `#E8915A` |
| obra | `--node-obra` | `#D9A15B` |
| pessoa | `--node-pessoa` | `#C9472F` |
| tag | `--node-tag` | `#A39B93` |
| URL | `--node-url` | `#77716A` |

Os mesmos valores estão em `web/frontend/src/grafo/modelo.ts` (o sigma desenha em WebGL e não lê CSS); um teste falha se os dois divergirem.

## 3. Textura

- **Aço escovado:** riscos horizontais finos sobre um gradiente diagonal de aço claro para aço. No CSS, `repeating-linear-gradient` de 1 a 2 px; no SVG, `feTurbulence` esticado na horizontal (`gerar_svgs_readme.py`, `defs_aco`).
- **Escorrido:** pingos de tinta que descem do pé das letras, como no logotipo. Só em títulos grandes, nunca em texto corrido.
- **Gravura:** a pele e o cabelo da arte são gravura; não imite com filtro em outros elementos.

## 4. Tipografia

Sem CDN e sem download. Na interface web, as fontes vão dentro do aplicativo (`web/frontend/public/fontes/`), com a licença OFL 1.1 ao lado; a página não pede nada a outro endereço.

| Token | Valor | Uso |
|---|---|---|
| `font.ui` | `Poppins, var(--font-sans)`, pesos 400 e 600 | textos e títulos da interface web |
| `font.marca` | `"Archivo Black", Poppins, sans-serif` | só o nome "Prometeu" no menu da interface web |
| `font.titulo` | `Impact, Haettenschweiler, "Arial Narrow Bold", "Roboto Condensed", sans-serif` | títulos do desktop alpha, em maiúsculas |
| `font.sans` | `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif` | corpo do desktop e do site; reserva da interface web |
| `font.mono` | `ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, "Liberation Mono", monospace` | caminhos, comandos, códigos e contagens |
| `font.blocos` | letras 5 × 7 em blocos, com escorridos (`gerar_svgs_readme.py`) | títulos dentro dos SVGs |

- O logotipo é sempre o recorte da arte (`prometeu-logotipo.png`), nunca texto digitado numa fonte. O nome ao lado do busto, no menu da interface web, é só texto: em três linhas e com escorridos, o logotipo não se lê naquele tamanho.
- Não declarar uma família como oficial sem verificar licença, pesos e suporte a português.

## 5. Espaçamento

| Token | Valor |
|---:|---:|
| `space.1` | 4 px |
| `space.2` | 8 px |
| `space.3` | 16 px |
| `space.4` | 24 px |

## 6. Forma e profundidade

- Cantos quase retos: 3 px em botões e campos, 6 px em painéis, 10 px nos cartões dos SVGs. A arte é uma chapa, não uma bolha.
- Na interface web, a pedido do mantenedor (2026-12-22), os painéis são **vidro**: 16 px de raio, desfoque do cosmos por trás e um fio de luz no topo. Vale só ali; a arte, os SVGs e o desktop seguem a chapa.
- Contorno em aço escuro (`#5F5A54`); sombra preta funda, sem cor.
- Coisa planejada ou ainda não feita: contorno **tracejado**.

## 7. Movimento

- Só onde diz algo: a chama que tremula.
- Ciclos lentos (2 s ou mais), sem piscar.
- Toda animação para com `prefers-reduced-motion: reduce`.

## 8. Fonte única

Os valores desta página vivem em código em três lugares: `docs/brand/gerar_svgs_readme.py` (constantes no topo), `web/frontend/src/styles/tokens.css` e `apps/desktop/src/styles.css` (`:root`). Ao mudar um token, mude os três, gere as imagens de novo e registre o motivo no [CHANGELOG](../../CHANGELOG.md).
