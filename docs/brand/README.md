# Identidade visual do Prometeu

Esta pasta reúne a documentação normativa da identidade visual do Prometeu: arte-mestra, paleta, herói, logotipo, marca e aplicação em interface.

Desde 2026-12-21 a identidade parte de uma **arte-mestra** fornecida pelo mantenedor: um homem negro em gravura sobre uma chapa de aço escovado, com o cabelo em chamas cor de osso rompendo a moldura e uma chama vermelha; ao lado, o logotipo **PRO / ME / TEU** em grafite cor de osso, com a tinta escorrendo, tudo sobre preto. Ela substitui a direção de 2026-12-15 (herói caminhando com a balança em chamas, logotipo em blocos, paleta compartilhada com o d-BMO).

<p align="center"><img src="fonte/prometeu-arte.png" alt="A arte-mestra do Prometeu: retrato em gravura sobre chapa de aço, cabelo em chamas cor de osso, chama vermelha e o logotipo PRO ME TEU em grafite escorrido" width="100%"></p>

## Documentos

- [Diretrizes da marca](PROMETEU_BRAND_GUIDELINES.md): propósito, elementos, composição e regras de uso.
- [Design tokens](DESIGN_TOKENS.md): cores medidas na arte, contraste, tipografia, medidas e movimento.
- [Especificação do herói](CHARACTER_SPECIFICATION.md): o retrato, o que é fixo nele e como usá-lo.
- [Diretrizes de interface](UI_GUIDELINES.md): CLI, notas do Obsidian, interface web e desktop.

## Fonte e geradores

| Arquivo | O que é |
|---|---|
| [`fonte/prometeu-arte.png`](fonte/prometeu-arte.png) | Arte-mestra, 1536 × 1024, sem perdas. Fornecida pelo mantenedor em 2026-12-21. É a fonte da verdade: não edite as saídas, mude a arte ou os scripts. |
| [`fonte/prometeu-nome.png`](fonte/prometeu-nome.png) | O nome da capa, em serifada itálica cor de osso, como no centro do Universo. Desenhado com a Liberation Serif Italic (licença SIL OFL) e guardado em bitmap; na interface, a letra varia com as fontes de cada sistema. |
| [`gerar_ativos_raster.py`](gerar_ativos_raster.py) | Monta a capa (o busto do ícone em cima do nome) e recorta da arte o retrato e o logotipo (cor de osso sobre transparente); copia versões menores para o front web e o desktop. Usa Pillow, que já vem como dependência do pdfplumber. |
| [`gerar_svgs_readme.py`](gerar_svgs_readme.py) | Desenha por código o diagrama da arquitetura e a marca (a chama sobre a chapa de aço). Só biblioteca padrão. |

Para gerar tudo de novo, na raiz do repositório:

```sh
python docs/brand/gerar_ativos_raster.py
python docs/brand/gerar_svgs_readme.py
```

Os dois scripts são determinísticos (rodar duas vezes dá os mesmos bytes), não usam rede nem fonte externa e gravam em UTF-8 com fim de linha LF.

## Ativos

| Arquivo | O que é | Origem | Estado |
|---|---|---|---|
| [`assets/prometeu-capa.jpg`](assets/prometeu-capa.jpg) | O busto do ícone em cima do nome, sobre preto, 1600 × 840 | `gerar_ativos_raster.py`, 2026-12-22, por decisão do mantenedor | em uso no README e na prévia de link do site |
| [`assets/prometeu-social.jpg`](assets/prometeu-social.jpg) | A capa em 1280 × 640 | `gerar_ativos_raster.py`, 2026-12-22 | para o social preview do repositório, enviado à mão em Settings → General |
| [`assets/prometeu-retrato.jpg`](assets/prometeu-retrato.jpg) | Só o retrato na chapa de aço | `gerar_ativos_raster.py`, 2026-12-21 | disponível; saiu da tela inicial do desktop em 2026-12-22 |
| [`assets/prometeu-logotipo.png`](assets/prometeu-logotipo.png) | Logotipo PRO/ME/TEU, osso sobre transparente | `gerar_ativos_raster.py`, 2026-12-21 | em uso (desktop) |
| [`assets/prometeu-marca.svg`](assets/prometeu-marca.svg) | A chama vermelha sobre a chapa de aço, marca em tamanhos pequenos | `gerar_svgs_readme.py`, 2026-12-21 | disponível; o favicon passou a ser o ícone do aplicativo |
| [`assets/readme-arquitetura.svg`](assets/readme-arquitetura.svg) | Diagrama da arquitetura com o estado de cada parte | `gerar_svgs_readme.py`, 2026-12-21 | em uso no README |
| [`assets/icone-fonte.webp`](assets/icone-fonte.webp) | Ícone do aplicativo: busto de um homem negro em pedra preta, com black power branco e olhos vermelhos, fundo transparente. Pessoa fictícia | Imagem gerada por IA em 2026-12-22 (Figma, modelo de imagem `gpt-image-2.5-flare`), sob direção do mantenedor; depois espelhada, recortada, levada a preto e branco e com os olhos pintados de brasa | em uso: favicon, ícones da web e do desktop, ícone, atalhos e telas do instalador do Windows, capa, canto do Universo e tela inicial do protótipo Tauri |

Os tamanhos do ícone (`web/frontend/public/` e `apps/desktop/src-tauri/icons/`, inclusive `icon.ico`) saem de [`gerar_icones.py`](gerar_icones.py), que redimensiona `assets/icone-fonte.webp` com o fundo transparente. Até 48 px, o rosto clareia, os olhos crescem e a silhueta ganha um fio cinza, para o busto não sumir nem em fundo branco nem na barra de tarefas escura do Windows. O `apple-touch-icon.png` é a exceção: tem fundo preto, porque o iOS não aceita transparência. Para trocar o ícone, substitua essa imagem (quadrada, fundo transparente) e rode `gerar_icones.py` e `gerar_ativos_raster.py`, que monta a capa com ela.

O logotipo é um recorte em bitmap da arte, não um vetor. Para tamanhos muito grandes (impressão, banner), gere um recorte maior da arte-mestra em vez de ampliar o PNG.

## Estado e autoridade

Esta documentação registra a direção visual adotada em 2026-12-21 por decisão do mantenedor. Ela vale para o README, a documentação, a interface web (gate I) e o desktop. Para a interface web, ela substitui o tema claro e verde de [`docs/design/ui-ux.md`](../design/ui-ux.md) §8; a estrutura de telas, fluxos e acessibilidade daquele documento continua valendo.

- Paleta: definida, medida na arte (DESIGN_TOKENS §1).
- Logotipo: recortado da arte.
- Herói: o retrato da arte; outras poses não existem.
- Marca (chama): desenhada por código; teste em 16 e 32 px pendente.
- Tipografia: Poppins na interface web ([DESIGN_TOKENS §4](DESIGN_TOKENS.md#4-tipografia)); no desktop, pilha do sistema com fontes condensadas.
- Interface web e desktop: aplicadas.

## Direção anterior

De 2026-12-15 a 2026-12-21 a identidade era desenhada só por código: um herói caminhando com a balança da justiça em chamas, logotipo em blocos 5 × 7 e a paleta preto, grafite, off-white, prata e vermelho do d-BMO. O SVG da capa (`readme-hero.svg`) saiu do repositório nesta troca e continua no histórico do Git. Antes disso, o README mostrava um logotipo enviado como anexo do GitHub, e o desktop alpha usava um logotipo próprio (`apps/desktop/src/assets/prometeu-logo.png`, uma figura com tocha); os dois foram substituídos pelo logotipo e pelo retrato da arte-mestra.

## Licença

Os scripts seguem a licença do repositório (Apache-2.0). A licença não concede direitos sobre o nome Prometeu, o logotipo, a marca nem o herói como identificação do projeto (Apache-2.0, §6). A arte-mestra foi fornecida pelo mantenedor; quem redistribuir o projeto deve tratá-la como marca, não como ativo livre.
