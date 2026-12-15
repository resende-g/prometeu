# Prometeu — Design tokens

**Versão:** 1.0 (tokens iniciais)
**Status:** paleta definida e compartilhada com o d-BMO; tipografia e medidas ainda em validação

## 1. Cores

São os mesmos tokens do [d-BMO](https://github.com/resende-g/d-BMO/blob/main/docs/brand/DESIGN_TOKENS.md): os dois projetos formam uma família visual única.

| Token | Nome | HEX | Uso |
|---|---|---|---|
| `color.black` | Black | `#090A0C` | fundo principal |
| `color.graphite` | Graphite | `#24272B` | superfícies, painéis, cartões e a roupa do herói |
| `color.offwhite` | Off-White | `#F2F0EB` | texto, logotipo e o brilho da chama preta |
| `color.silver.metallic` | Metallic Silver | `#D5D7D9` | hierarquia, texto secundário forte e o metal da balança |
| `color.silver.industrial` | Industrial Silver | `#AEB3B8` | texto de apoio, contornos e setas |
| `color.red.signal` | Signal Red | `#D92332` | destaque, estado ativo, a chama vermelha e os nós do grafo |
| `color.red.dark` | Dark Red | `#8F1722` | arestas do grafo, sombras e o contorno da chama vermelha |

### Contraste medido (WCAG 2.x)

| Texto | Sobre `#090A0C` | Sobre `#24272B` |
|---|---:|---:|
| Off-White `#F2F0EB` | 17,39:1 | 13,17:1 |
| Metallic Silver `#D5D7D9` | 13,72:1 | 10,39:1 |
| Industrial Silver `#AEB3B8` | 9,37:1 | 7,10:1 |
| Signal Red `#D92332` | 4,00:1 | 3,03:1 |
| Dark Red `#8F1722` | 2,18:1 | 1,65:1 |

Cálculo pela luminância relativa da WCAG, sem arredondar os canais.

### Regras

- Vermelho é cor de sinal: use com parcimônia, em marcadores, linhas, ícones e estados.
- **Vermelho não serve para texto pequeno** sobre preto ou grafite (fica abaixo de 4,5:1). Só para texto grande (24 px, ou 18,66 px em negrito) sobre preto, ou como elemento gráfico (3:1).
- Vermelho escuro nunca carrega informação sozinho: é profundidade, não texto.
- Nenhuma outra cor central. Azul, verde, ciano, roxo, amarelo e dourado não entram na marca sem revisão explícita desta tabela.
- Não dependa só da cor para comunicar estado: combine com texto, ícone ou forma (o diagrama usa marcador cheio, meio cheio e tracejado, além do texto).

## 2. Tons da ilustração do herói

O herói é um homem negro. A pele dele usa dois tons próprios, que **não são cores da marca** e não podem ser usados em interface, texto, fundo ou destaque:

| Token | HEX | Uso |
|---|---|---|
| `illustration.skin` | `#5A3A2C` | pele, área iluminada |
| `illustration.skin.shade` | `#3A2519` | pele em sombra, pescoço e orelha |

Regras: não clarear, acinzentar nem trocar esses tons por cores da paleta; não usar o vermelho nem o grafite como cor de pele. A luz das chamas sobre o rosto é feita com contorno vermelho translúcido, nunca recolorindo a pele. Ver [CHARACTER_SPECIFICATION.md](CHARACTER_SPECIFICATION.md) §4.

## 3. Tipografia

Sem fonte externa, sem CDN e sem download. A família definitiva ainda não foi escolhida; até lá valem as pilhas do sistema, as mesmas de `docs/design/ui-ux.md` §8.2:

| Token | Valor |
|---|---|
| `font.sans` | `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif` |
| `font.mono` | `ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, "Liberation Mono", monospace` |
| `font.blocks` | letras 5 × 7 em blocos, desenhadas por código (`gerar_svgs_readme.py`, `FONTE`) |

- Logotipo e títulos de imagem: **blocos** 5 × 7, sem acento (as letras em blocos não têm diacríticos).
- Corpo: sans do sistema.
- Caminhos, comandos, códigos de erro e estados: mono.
- Não declarar uma família como oficial sem verificar licença, pesos e suporte a português.

## 4. Espaçamento

Convenção inicial, igual à do d-BMO e à de `ui-ux.md` §8.3:

| Token | Valor |
|---|---:|
| `space.1` | 4 px |
| `space.2` | 8 px |
| `space.3` | 12 px |
| `space.4` | 16 px |
| `space.6` | 24 px |
| `space.8` | 32 px |
| `space.12` | 48 px |

## 5. Forma e profundidade

- Cantos arredondados moderados (14 px nos cartões, 18 px nas molduras das imagens).
- Contornos discretos: prata industrial com opacidade de 30 % a 45 %.
- Coisa planejada ou ainda não feita: contorno **tracejado** e preenchimento mais transparente.
- Fundo com grade de pontos grafite ou grafo de nós em vermelho, sempre atrás de um véu escuro onde houver texto.

## 6. Movimento

- Movimento só onde ele diz algo: a chama que tremula, o pulso que corre por uma sinapse.
- Ciclos lentos (1,7 s a 5 s), sem piscar.
- Toda animação tem estado parado com `prefers-reduced-motion: reduce`: as chamas param na forma de repouso e os pulsos somem.
- Nada de animação que sugira atividade que o sistema não está fazendo.

## 7. Fonte única

Os valores desta página vivem em código em `docs/brand/gerar_svgs_readme.py` (constantes no topo). Ao mudar um token, mude os dois, gere as imagens de novo e registre o motivo no [CHANGELOG](../../CHANGELOG.md).
