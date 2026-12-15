# Prometeu — Especificação do herói

**Versão:** 1.0
**Status:** vista lateral definida e desenhada por código em 2026-12-15; demais vistas pendentes

## 1. Conceito

O herói do Prometeu é um homem negro, digno e sereno, que caminha carregando uma **balança da justiça equilibrada**. Num prato arde uma chama vermelha; no outro, uma chama preta com brilho off-white.

A leitura pretendida:

- **o fogo** é o conhecimento que o mito de Prometeu leva às pessoas; aqui ele fica com quem o carrega, na máquina de quem usa;
- **a balança** é o cuidado com a prova: o Prometeu guarda de onde veio cada trecho (proveniência) e liga normas, julgados, obras e pessoas citadas sem inventar nada;
- **as duas chamas em equilíbrio** são o vermelho e o preto da paleta, em pesos iguais: nenhum lado decide sozinho;
- **o caminhar** é o trabalho em andamento, sem pressa.

Não é mascote, não fala e não representa uma IA. Não carrega símbolo político, religioso, partidário nem de instituição real.

## 2. Inspiração estética

Traço **chapado e angular**: polígonos de cor lisa, poucas sombras duras, luz de contorno, fundo escuro. A inspiração é o curta "Zima Blue" (série *Love, Death & Robots*), **sem copiar** personagem, cena, enquadramento, paleta ou qualquer elemento dele. A paleta é a do Prometeu (ver [DESIGN_TOKENS.md](DESIGN_TOKENS.md)); o azul do curta não entra.

## 3. Proporções (vista lateral)

Medidas no sistema de coordenadas do gerador (`heroi()` em [`gerar_svgs_readme.py`](gerar_svgs_readme.py)), com o chão em y = 400:

| Parte | Medida |
|---|---|
| Altura total (topo da cabeça ao chão) | 360 |
| Cabeça | 48 de altura: o corpo tem 7,5 cabeças |
| Queixo → ombro | pescoço curto, ombros em y ≈ 104 |
| Quadril | y ≈ 246 (metade inferior começa um pouco abaixo da metade da altura) |
| Joelhos | y ≈ 314 |
| Casaco | do ombro até logo abaixo dos joelhos (barra em y ≈ 300) |
| Braço erguido | ombro (160, 110) → cotovelo (208, 90) → mão (262, 64), levemente dobrado |
| Balança | viga de 140 de largura, 22 abaixo da mão; pratos 74 abaixo da viga |
| Chamas | 46 de largura por 50 de altura, cada uma no centro do seu prato |

A cabeça não é aumentada: proporção adulta e heroica, não infantil nem caricata.

## 4. Anatomia

- **Cabeça:** perfil voltado para a direita, testa reta, nariz largo, lábios cheios, maxilar firme. Pele em `#5A3A2C`, lado de trás do rosto em `#3A2519`.
- **Cabelo:** rente, preto (`#090A0C`), cobrindo o topo e a nuca.
- **Barba:** curta e aparada, preta, acompanhando o maxilar.
- **Olho:** traço horizontal curto, pálpebra baixa: expressão serena, não triste nem severa.
- **Roupa:** casaco longo grafite (`#24272B`) com abertura preta na frente e gola marcada em prata; calça grafite em sombra; sapatos pretos com contorno grafite.
- **Mão que segura:** fechada sobre a haste, logo abaixo do anel, na frente da balança.
- **Luz:** a chama vermelha ilumina o perfil de baixo e da frente (contorno vermelho translúcido); o metal e a borda da manga pegam o brilho claro da chama preta.

## 5. A balança

- Anel no topo, haste vertical, viga reta afinando para as pontas, pivô redondo no centro.
- **Sempre equilibrada:** viga horizontal, pratos na mesma altura. Uma balança pendendo muda o sentido e é vedada.
- Pratos rasos em prata, pendurados por dois fios cada.
- **Prato esquerdo:** chama vermelha, com contorno em vermelho escuro, miolo vermelho e núcleo off-white.
- **Prato direito:** chama preta, com contorno off-white, miolo grafite e brilho off-white desfocado ao redor. A chama preta é espelhada em relação à vermelha.
- As duas chamas têm o mesmo tamanho.

A balança sozinha, sem o herói, é a **marca** do Prometeu ([`assets/prometeu-marca.svg`](assets/prometeu-marca.svg)).

## 6. Vistas

| Vista | Estado |
|---|---|
| Lateral, caminhando para a direita, balança erguida à frente | Definida; desenhada por código na capa do README |
| Frontal | Pendente |
| Três-quartos | Pendente |
| Em repouso (parado, balança apoiada) | Pendente |

Não completar uma vista pendente por suposição. Qualquer vista nova mantém as proporções da §3, a roupa, os tons de pele e a balança equilibrada.

## 7. Regras de uso

- Retratar com **dignidade**: postura ereta, passo firme, rosto sereno.
- Não caricaturar nem exagerar traços do rosto; não infantilizar.
- Não clarear, acinzentar nem recolorir a pele com cores da paleta (ver DESIGN_TOKENS §2).
- Não colocar armas, correntes nos pulsos, uniforme, bandeira, logotipo de terceiros ou qualquer símbolo político.
- Não usar o herói em situação humilhante, cômica ou de servidão.
- Não fazê-lo falar em balões nem apresentá-lo como a voz de uma IA.
- Não separar as chamas da balança nem trocar uma pela outra de lado em peças isoladas: o par vermelho à esquerda e preto à direita é o desenho-mestre.
- Em tamanho pequeno (ícone, favicon), use só a balança.

## 8. Origem e autoria

| Campo | Registro |
|---|---|
| Arquivo-fonte | [`docs/brand/gerar_svgs_readme.py`](gerar_svgs_readme.py) (funções `heroi`, `balanca`, `chama`) |
| Exportações | `assets/readme-hero.svg`, `assets/prometeu-marca.svg` |
| Natureza | ilustração vetorial desenhada em código Python, sem IA e sem imagem de base |
| Data | 2026-12-15 |
| Estado | primeira versão; aprovação visual final pelo mantenedor pendente |

O código e as imagens seguem a licença do repositório (Apache-2.0). A licença **não** concede direitos sobre o nome Prometeu, o logotipo, a marca da balança nem o herói como identificação do projeto (Apache-2.0, §6). Ver o [README](../../README.md#licença).
