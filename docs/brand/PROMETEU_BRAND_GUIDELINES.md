# Prometeu — Diretrizes de identidade visual

**Versão:** 1.0 (documentação inicial)
**Projeto:** Prometeu
**Status:** direção visual de referência; vistas adicionais do herói e tipografia definitiva pendentes

## 1. Propósito

O Prometeu transforma documentos locais (PDF, EPUB, DOCX) em Markdown com proveniência e, a partir dele, num grafo determinístico. A identidade visual precisa comunicar isso sem prometer mais do que existe: um motor **local**, **auditável** e **sem rede**.

Assinatura verbal:

> **PROMETEU — CONHECIMENTO LOCAL**
> Seus documentos viram Markdown e um grafo. Nada sai da máquina.

A assinatura descreve a intenção do projeto e o que já vale para a ingestão. Não garante, por si só, que uma parte planejada (MCP, interface web) já exista; o estado verificável está em [STATUS.md](../../STATUS.md).

## 2. Família visual com o d-BMO

O Prometeu é o submódulo `stomach/prometeu` do [d-BMO](https://github.com/resende-g/d-BMO) (BMO Knowledge) e usa **os mesmos tokens de cor**: preto, grafite, off-white, prata e vermelho. Os dois projetos devem ser reconhecidos como da mesma família:

- mesma paleta e mesmas regras de contraste;
- logotipo em blocos 5 × 7 desenhado por código;
- imagens do README geradas por um script Python só com biblioteca padrão.

O que os diferencia: o d-BMO tem o aparelho com rosto em pixels; o Prometeu tem o **herói com a balança em chamas** e o **grafo de nós** ao fundo.

## 3. Posicionamento visual

A linguagem combina:

- ilustração chapada e angular, com luz de contorno;
- fundo escuro, grafo de nós e arestas em vermelho;
- tipografia em blocos para o nome e mono para caminhos e comandos;
- calma: pouco movimento, nenhum brilho excessivo.

Evitar: estética de tribunal real, martelo de juiz, colunas gregas, chamas realistas, fotografia, ilustração gerada por IA e qualquer símbolo político.

## 4. Elementos centrais

### 4.1 Herói

Homem negro, digno e sereno, caminhando com a balança da justiça equilibrada. Especificação completa em [CHARACTER_SPECIFICATION.md](CHARACTER_SPECIFICATION.md).

### 4.2 Símbolo

A **balança em chamas**: viga equilibrada, chama vermelha no prato esquerdo, chama preta com brilho off-white no direito. É o símbolo em tamanhos pequenos e quando o herói não cabe. Arquivo: [`assets/prometeu-marca.svg`](assets/prometeu-marca.svg).

### 4.3 Logotipo

Grafia: `PROMETEU`, em maiúsculas, em blocos 5 × 7 off-white, com uma barra vermelha da largura da palavra logo abaixo. Complemento opcional: `CONHECIMENTO LOCAL` em blocos menores, prata industrial.

Não distorcer, não aplicar contorno nem sombra colorida, não trocar a cor do logotipo por vermelho (vermelho é sinal, não preenchimento).

### 4.4 Grafo

Nós vermelhos e arestas em vermelho escuro, gerados de forma determinística. Alguns pulsos percorrem as arestas como sinapses. O grafo é fundo: fica sempre atrás de um véu escuro onde houver texto.

## 5. Paleta

Normativa em [DESIGN_TOKENS.md](DESIGN_TOKENS.md). Os tons de pele do herói são exclusivos da ilustração e não são cores da marca.

## 6. Composição

- Herói à esquerda, caminhando para dentro da peça (para a direita, na direção do texto).
- Logotipo e texto à direita, sobre o véu escuro.
- Vermelho como acento (chama, barra do logotipo, nós do grafo, luz de contorno), nunca em grandes áreas de preenchimento.
- As imagens têm fundo próprio e moldura arredondada: são legíveis no tema escuro e no claro do GitHub.

## 7. Aplicações

- README e documentação (capa, diagrama de arquitetura).
- Ícone e favicon: só a balança.
- CLI: sem cor por padrão; ver [UI_GUIDELINES.md](UI_GUIDELINES.md).
- Futura interface web: em aberto; ver a proposta em [UI_GUIDELINES.md](UI_GUIDELINES.md) §4.

## 8. Governança dos ativos

Ativos ficam em `docs/brand/assets/`, gerados por [`gerar_svgs_readme.py`](gerar_svgs_readme.py). Para cada ativo registrar nome, origem, data e estado (rascunho, aprovado, obsoleto) em [README.md](README.md). Não editar um SVG gerado à mão: mude o gerador e gere de novo. Não publicar imagem de terceiros sem verificar direitos. Não usar saída de IA como ativo da marca.

## 9. Critérios de aprovação

Uma peça está alinhada quando:

1. usa só os tokens (mais os tons de pele, só no herói);
2. mantém a balança equilibrada e as chamas nos lados certos;
3. retrata o herói com dignidade (CHARACTER_SPECIFICATION §7);
4. passa no contraste AA para todo texto;
5. tem estado parado com `prefers-reduced-motion`;
6. não sugere funcionalidade que não existe.

## 10. Pendências

- aprovação visual final do herói pelo mantenedor;
- vistas frontal, três-quartos e em repouso;
- família tipográfica definitiva (com licença verificada);
- favicon e ícone em tamanhos reduzidos, testados em 16 e 32 px;
- decisão sobre a identidade da interface web (ver UI_GUIDELINES §4).
