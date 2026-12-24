# Janela no Linux: GTK ou Qt

**Decisão (2026-12-24):** no Linux, o aplicativo abre a janela com **GTK 3 e WebKitGTK 4.1**, pelo pywebview. O motor é fixo em `src/prometeu/app.py` (`gui="gtk"`). Sem isso, o pywebview tenta o Qt primeiro no KDE.

## Por quê

Os dois motores atendem ao que o Prometeu precisa. O GTK ganhou por três motivos:

1. **O grafo desenha sem placa de vídeo.** O WebKitGTK usou o desenho por software e mostrou o Grafo detalhado. O Qt recusou o WebGL (`WebGL1 blocklisted`), e a tela do grafo ficou sem desenho. Com `--ignore-gpu-blocklist` ele desenhou, mas essa opção ignora a lista de drivers que o Chromium considera problemáticos.
2. **Tamanho.** O Qt acrescentaria 261 MB de download ao pacote (675 MB depois de instalado). O GTK não acrescenta motor nenhum ao pacote: usa o do sistema.
3. **Correções de segurança.** O WebKitGTK é um pacote da distribuição e se atualiza com ela. O Chromium do Qt iria dentro do nosso pacote, e cada correção dependeria de uma versão nova do Prometeu.

## O que foi conferido

Tudo em **contêiner**, em 2026-12-24, sem placa de vídeo, com usuário comum e sem rede. Nada disto rodou ainda numa máquina real. O roteiro é [`apps/linux/testar_janela.py`](../../apps/linux/testar_janela.py), que abre o `prometeu.app` de verdade com notas sintéticas. X11 com Xvfb e openbox; Wayland com o weston sem tela.

| Conferência | GTK / WebKitGTK 4.1 | Qt 6.12.1 (PySide6) |
|---|---|---|
| Universo (canvas 2D) | Desenha | Desenha |
| Grafo detalhado (WebGL 2) | Desenha | Só com `--ignore-gpu-blocklist` |
| Desfoque dos painéis | Conferido na imagem da tela | O motor aceita; não conferido na imagem |
| Seletor de pasta | Abre e responde | Abre e responde em X11; não conferido em Wayland |
| Troca de vault | Reabre no outro e para o servidor anterior | Igual |
| Fechar a janela | Param o servidor, a observação e uma leitura em andamento | Param o servidor e a observação; leitura em andamento não testada |
| Ubuntu 22.04 (WebKitGTK 2.50.4) | X11 e Wayland | X11 |
| Ubuntu 24.04 (WebKitGTK 2.52.6) | X11 e Wayland | X11 e Wayland |
| Debian 12 (WebKitGTK 2.50.6) | X11 e Wayland | X11 e Wayland; em X11, sem o teste com `--ignore-gpu-blocklist` |

Versões: Python 3.13.18, pywebview 6.2.1, PyGObject 3.50.0, pycairo 1.29.2.

O Universo é desenhado em canvas 2D, não em WebGL. Só o Grafo detalhado usa WebGL.

## Tamanho e licença

| | GTK | Qt |
|---|---|---|
| Entra no pacote | PyGObject e pycairo | PySide6 Essentials (84,6 MB), Addons (59,4 MB), WebEngine (117 MB), shiboken6 e QtPy |
| Vem do sistema | WebKitGTK e GTK: de 126 a 159 MB de download num sistema mínimo, sem interface gráfica; menos onde parte já existe | Bibliotecas do X11 e do Wayland |
| Licença | LGPL-2.1 (PyGObject) e LGPL-2.1 ou MPL-1.1 (pycairo) | LGPL-3 (PySide6) e MIT (QtPy) |

## Limites conhecidos

- **Placa NVIDIA.** Não foi testada. Se a tela ficar em branco, o primeiro suspeito é o renderizador DMABUF do WebKitGTK. Para confirmar, abra o Prometeu com `WEBKIT_DISABLE_DMABUF_RENDERER=1`. A variável não entra por padrão: sem um caso confirmado, ela só deixaria o desenho mais lento para todos.
- **GNOME e KDE em Wayland.** O weston mostra que a janela abre em Wayland, mas não substitui a conferência nesses ambientes.
- **Isolamento do motor.** O WebKitGTK 4.1 tem um isolamento de processos que vem desligado, e o pywebview não o liga. A janela só abre a interface local do Prometeu, com a política de conteúdo `default-src 'self'`; links externos vão para o navegador.
- **Sem o WebKitGTK instalado**, o aplicativo diz quais pacotes faltam e sai com código 1.

## Fechar no meio de uma leitura

A leitura de um documento roda num processo filho, que tem um worker próprio. Até a 0.3.6, os dois continuavam por até 150 s depois de fechar a janela e ainda gravavam a nota.

Agora `ServidorWeb.parar()` pede ao filho que saia, e ele encerra o worker e apaga os temporários. Se não sair em 3 s, é morto. O documento continua em `prometeu/_entrada/`. Com a leitura automática ligada, ele é lido de novo na próxima abertura; com ela desligada, é preciso enviá-lo outra vez.
