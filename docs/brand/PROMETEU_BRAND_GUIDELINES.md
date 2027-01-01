# Prometeu — Diretrizes de identidade visual

**Versão:** 2.0 (2026-12-21)
**Projeto:** Prometeu
**Status:** identidade adotada a partir da arte-mestra fornecida pelo mantenedor; teste da marca em 16 e 32 px e família tipográfica própria pendentes

## 1. Propósito

O Prometeu transforma documentos locais (PDF, EPUB, DOCX) em Markdown com proveniência e, a partir dele, num grafo determinístico. A identidade visual precisa comunicar isso sem prometer mais do que existe: um motor **local**, **auditável** e **sem rede**, com atitude.

Assinatura verbal:

> **PROMETEU — CONHECIMENTO LOCAL**
> Seus documentos viram Markdown e um grafo. Nada sai da máquina.

A assinatura descreve o projeto; o estado verificável de cada parte está em [STATUS.md](../../STATUS.md).

## 2. Posicionamento visual

A linguagem é de **cartaz de rua sobre metal**:

- preto absoluto como fundo, sem degradê;
- chapa de **aço escovado** como superfície;
- **gravura** na figura;
- **osso** como cor de texto e do logotipo, nunca branco puro;
- **brasa** como único acento quente;
- logotipo em **grafite escorrido**.

Evitar: tema claro, degradês coloridos, vidro translúcido branco, sombras coloridas, cantos muito arredondados, mais de um acento saturado por tela, estética de tribunal (martelo de juiz, colunas gregas) e qualquer símbolo político.

O Prometeu continua sendo o submódulo `stomach/prometeu` do [d-BMO](https://github.com/resende-g/d-BMO). Desde 2026-12-21 as duas identidades se separaram: o Prometeu não usa mais a paleta grafite e prata do d-BMO.

## 3. Elementos centrais

### 3.1 Arte-mestra e herói

O retrato em gravura com o cabelo em chamas, sobre a chapa de aço. Especificação em [CHARACTER_SPECIFICATION.md](CHARACTER_SPECIFICATION.md).

### 3.2 Logotipo

`PRO / ME / TEU`, empilhado em três linhas, em grafite cor de osso com a tinta escorrendo. É sempre o recorte da arte ([`assets/prometeu-logotipo.png`](assets/prometeu-logotipo.png)), nunca redigitado numa fonte.

- Sobre preto ou carvão. Nunca sobre o aço (osso sobre aço não tem contraste) nem sobre a foto.
- Não distorcer, não girar, não aplicar contorno, sombra ou brilho, não trocar a cor.
- Complemento opcional: `CONHECIMENTO LOCAL` em mono, maiúsculas espaçadas, aço claro.
- Área de respiro: no mínimo a altura de uma linha do logotipo (um terço da altura total) em volta.

### 3.3 Marca

A **chama vermelha sobre a chapa de aço**, rompendo a borda de cima como o cabelo rompe a moldura. É um símbolo de apoio, para quando o retrato da arte não cabe; o ícone e o favicon são o busto (§6). Arquivo: [`assets/prometeu-marca.svg`](assets/prometeu-marca.svg).

### 3.4 Escorridos

Pingos de tinta no pé das letras. Assinatura do logotipo, aplicada com parcimônia nos títulos em blocos dos SVGs. Nunca em texto corrido nem em interface interativa.

## 4. Paleta

Normativa em [DESIGN_TOKENS.md](DESIGN_TOKENS.md): tinta, carvão, aço (três tons), osso (dois tons) e brasa (dois tons).

## 5. Composição

- Retrato ou chapa à esquerda; texto e logotipo à direita, sobre preto.
- Brasa como acento (item ativo, foco, traço sob o título, marcadores), nunca como fundo de área grande.
- Superfícies de aço levam texto em tinta preta; superfícies de carvão levam texto em osso.
- Muito preto em volta. O preto é a moldura.

## 6. Aplicações

- README e prévia de link do site: a capa (`prometeu-capa.jpg`), com o busto do ícone em cima do nome em serifada itálica, tudo centralizado sobre preto. Sem o logotipo em grafite.
- Documentação: o diagrama da arquitetura.
- Favicon e ícone do aplicativo (web, desktop e Windows): o busto, `assets/icone-fonte.webp`, com fundo transparente. Preto e branco; a brasa fica só nos olhos.
- Interface web e desktop: [UI_GUIDELINES.md](UI_GUIDELINES.md).
- CLI: sem cor por padrão; ver [UI_GUIDELINES.md](UI_GUIDELINES.md).

## 7. Governança dos ativos

A fonte da verdade é a arte-mestra em `docs/brand/fonte/`. Todos os ativos em `docs/brand/assets/` e as cópias no front e no desktop saem dos dois geradores ([README](README.md)). Para cada ativo registrar nome, origem, data e estado no [README](README.md). Não editar um ativo gerado à mão. Não publicar imagem de terceiros sem verificar direitos. Uma arte-mestra nova só entra por decisão do mantenedor, registrada no CHANGELOG.

## 8. Critérios de aprovação

Uma peça está alinhada quando:

1. usa só os tokens (e os tons do grafo, só no grafo);
2. tem o fundo preto e no máximo um acento de brasa por área de atenção;
3. põe texto em osso sobre preto ou carvão, e tinta sobre aço;
4. passa no contraste AA para todo texto;
5. retrata o herói com dignidade (CHARACTER_SPECIFICATION §5);
6. tem estado parado com `prefers-reduced-motion`;
7. não sugere funcionalidade que não existe.

## 9. Pendências

- teste da marca em 16 e 32 px;
- família tipográfica própria para títulos, com licença verificada (hoje: Poppins na interface web e pilha condensada do sistema no desktop);
- versão vetorial do logotipo, se for preciso imprimir grande.
