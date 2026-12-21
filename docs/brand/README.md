# Identidade visual do Prometeu

Esta pasta reúne a documentação normativa da identidade visual do Prometeu: paleta, herói, símbolo, logotipo e aplicação em interface. A identidade é da mesma família visual do [d-BMO](https://github.com/resende-g/d-BMO/tree/main/docs/brand), do qual o Prometeu é o submódulo `stomach/prometeu`.

## Documentos

- [Diretrizes da marca](PROMETEU_BRAND_GUIDELINES.md): propósito, família visual, símbolo, logotipo, composição e regras de uso.
- [Design tokens](DESIGN_TOKENS.md): cores, contraste medido, tons da ilustração, tipografia, medidas e movimento.
- [Especificação do herói](CHARACTER_SPECIFICATION.md): conceito, proporções, anatomia, balança, vistas e regras de uso.
- [Diretrizes de interface](UI_GUIDELINES.md): CLI, notas do Obsidian e a proposta (não aprovada) para a interface web.
- [`gerar_svgs_readme.py`](gerar_svgs_readme.py): gera todos os ativos abaixo.

## Ativos

| Arquivo | O que é | Origem | Estado |
|---|---|---|---|
| [`assets/readme-hero.svg`](assets/readme-hero.svg) | Capa do README: herói, balança em chamas, grafo e logotipo | `gerar_svgs_readme.py`, 2026-12-15 | em uso no README; aprovação visual final pendente |
| [`assets/readme-arquitetura.svg`](assets/readme-arquitetura.svg) | Diagrama da arquitetura com estado de cada parte | `gerar_svgs_readme.py`, 2026-12-15 | em uso no README |
| [`assets/prometeu-marca.svg`](assets/prometeu-marca.svg) | Só a balança em chamas, para ícone e tamanhos pequenos | `gerar_svgs_readme.py`, 2026-12-15 | rascunho |
| [`assets/icone-fonte.webp`](assets/icone-fonte.webp) | Ícone do aplicativo: retrato com o cabelo em chamas claras e o cigarro com chama vermelha | Imagem fornecida pelo Gabriel em 2026-12-21; não desenhada por código | em uso: interface web (favicon) e desktop |

Os tamanhos do ícone (`web/frontend/public/` e `apps/desktop/src-tauri/icons/`) saem de [`gerar_icones.py`](gerar_icones.py), que recorta um quadrado da fonte e redimensiona (usa o Pillow, que já vem com o `pdfplumber`). Para trocar o ícone, substitua `assets/icone-fonte.webp` e rode `python docs/brand/gerar_icones.py`.

Para gerar de novo, na raiz do repositório:

```sh
python docs/brand/gerar_svgs_readme.py
```

Só biblioteca padrão, sem rede e sem fonte externa. A saída é determinística: rodar duas vezes dá os mesmos bytes, em UTF-8 e LF. As animações (chamas e pulsos no grafo) param com `prefers-reduced-motion`. Não edite os SVGs à mão: mude o gerador.

## Estado e autoridade

Esta documentação registra a direção visual adotada em 2026-12-15. Ela vale para o README, a documentação e o símbolo. Para a **interface web** (gate I), o documento aprovado continua sendo [`docs/design/ui-ux.md`](../design/ui-ux.md), com tema claro e verde de destaque; a adoção da identidade escura ali é só uma proposta, registrada em [UI_GUIDELINES.md](UI_GUIDELINES.md) §4, e depende de decisão do mantenedor.

- Paleta: definida (mesmos tokens do d-BMO).
- Herói: vista lateral desenhada por código; outras vistas pendentes.
- Símbolo (balança em chamas): desenhado por código; teste em 16 e 32 px pendente.
- Logotipo em blocos: desenhado por código.
- Tipografia definitiva: pendente.
- Interface implementada: não existe.

## Referência anterior

Até 2026-12-15 o topo do README mostrava um logotipo enviado como anexo do GitHub (`https://github.com/user-attachments/assets/3e0734cd-9a5d-4431-abf5-ba3413eea5d3`, 640 × 640). Ele nunca esteve no repositório e não foi apagado: só saiu do README. Fica registrado aqui como a referência visual anterior, substituída pela capa desenhada por código.

O desktop alpha (`apps/desktop`) tem identidade própria desde 2026-09-13 (`09e29bc`): tema claro e o logotipo [`apps/desktop/src/assets/prometeu-logo.png`](../../apps/desktop/src/assets/prometeu-logo.png) (640 × 640), uma figura que ergue uma tocha. Na chama da tocha há uma foice e martelo, símbolo político que estas diretrizes vedam para a marca nova (CHARACTER_SPECIFICATION §1 e §7). Este trabalho só mexeu em documentação: o desktop não foi alterado. Trocar ou não o logotipo e o tema do desktop é decisão do mantenedor.

## Licença

O gerador e os SVGs seguem a licença do repositório (Apache-2.0). A licença não concede direitos sobre o nome Prometeu, o logotipo, a marca da balança nem o herói como identificação do projeto (Apache-2.0, §6).
