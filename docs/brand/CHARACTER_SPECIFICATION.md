# Prometeu — Especificação do herói

**Versão:** 2.0 (2026-12-21)
**Status:** o retrato da arte-mestra é o herói; não há outras poses

## 1. Conceito

O herói do Prometeu é um homem negro em retrato de três-quartos, olhando para a esquerda, com o **cabelo em chamas** cor de osso que rompe a moldura da chapa de aço. Da boca sai um cigarro aceso, e dele sobe uma **chama vermelha**, a única cor quente da peça.

A leitura pretendida:

- **o cabelo em chamas** é o fogo que o mito de Prometeu rouba e entrega: o conhecimento arde na cabeça de quem o carrega, não num servidor distante;
- **romper a moldura** é o conhecimento que não cabe na chapa: a chama passa da borda de cima, como o Prometeu tira o texto preso no PDF e o põe no vault;
- **a chama vermelha** é o sinal: pequena, precisa, a única brasa da peça. Por isso a brasa é a cor de sinal da interface;
- **a chapa de aço escovado** é a máquina: fria, industrial, local;
- **a gravura** é o trabalho minucioso, traço a traço, como a proveniência de cada parágrafo.

Não é mascote, não fala e não representa uma IA. Não carrega símbolo político, religioso, partidário nem de instituição real.

## 2. Linguagem

- Figura e roupa em **preto com gravura** (textura de traços finos), sem cor de pele chapada.
- Cabelo em **chamas cor de osso**, com brilho em osso claro; pontas que sobem e saem da chapa.
- Fundo: **chapa de aço escovado**, com riscos horizontais, sobre preto.
- Um único acento quente: a **chama vermelha**, com miolo em brasa escura.
- Logotipo ao lado, em grafite cor de osso com escorridos, empilhado em três linhas: `PRO`, `ME`, `TEU`.

## 3. O que é fixo

- A composição: retrato à esquerda na chapa, logotipo à direita, tudo sobre preto.
- O cabelo em chamas rompendo a borda de cima da chapa.
- A chama vermelha como a única cor saturada.
- A paleta da arte (DESIGN_TOKENS §1); não recolorir a figura nem o cabelo.

## 4. Recortes oficiais

| Recorte | Arquivo | Uso |
|---|---|---|
| Arte inteira | `fonte/prometeu-arte.png` | apresentações e esta documentação |
| Retrato | `assets/prometeu-retrato.jpg` | apresentações e documentação |
| Busto em pedra preta, black power branco e olhos vermelhos, fundo transparente | `docs/brand/assets/icone-fonte.webp` | ícone do app, canto do Universo, capa do README e tela inicial do protótipo Tauri (imagem própria, não é recorte da arte) |
| Logotipo | `assets/prometeu-logotipo.png` | barra lateral do desktop |

Todos saem de `gerar_ativos_raster.py`. Um recorte novo entra lá, com a região medida na arte-mestra, não num editor de imagem.

Em tamanho muito pequeno (favicon, 16 a 32 px) o retrato não se lê: use a **marca**, a chama vermelha sobre a chapa de aço ([`assets/prometeu-marca.svg`](assets/prometeu-marca.svg)).

## 5. Regras de uso

- Retratar com **dignidade**: não cortar o rosto, não distorcer, não espelhar, não recolorir.
- Não caricaturar, não infantilizar, não usar em situação humilhante, cômica ou de servidão.
- Não colocar armas, correntes, uniforme, bandeira, logotipo de terceiros ou símbolo político sobre o retrato.
- Não fazê-lo falar em balões nem apresentá-lo como a voz de uma IA.
- Não pôr texto sobre o rosto. Texto vai ao lado, sobre preto ou carvão.
- O cigarro faz parte da arte; não o destaque nem o use sozinho como símbolo.

## 6. Origem e autoria

| Campo | Registro |
|---|---|
| Arte-mestra | [`docs/brand/fonte/prometeu-arte.png`](fonte/prometeu-arte.png), 1536 × 1024 |
| Origem | fornecida pelo mantenedor em 2026-12-21 |
| Recortes | [`gerar_ativos_raster.py`](gerar_ativos_raster.py) |
| Estado | adotada como identidade do projeto |

O código segue a licença do repositório (Apache-2.0). A licença **não** concede direitos sobre o nome Prometeu, o logotipo, a marca nem o herói como identificação do projeto (Apache-2.0, §6). Ver o [README](../../README.md#licença).
