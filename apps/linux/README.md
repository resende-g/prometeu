# Prometeu para Linux

Pacote `.deb` do aplicativo: o Universo numa janela própria, no menu do sistema, e o comando
`prometeu` no terminal. Traz o próprio Python; não mexe no do sistema.

Para computadores de 64 bits (Intel ou AMD) com **Ubuntu 22.04**, **Ubuntu 24.04** ou **Debian 12**.
Outros sistemas não foram testados; neles, [instale pelo código](../../README.md#instalar-pela-linha-de-comando).

## Instalar

1. Baixe `prometeu_<versão>_amd64.deb` da
   [release mais recente](https://github.com/resende-g/prometeu/releases/latest) (a partir da 0.4.0).
   Para testar uma branch, use o artefato `Prometeu-Linux` do workflow **app-linux**.
2. Se quiser conferir o arquivo, baixe também o `SHA256SUMS.txt` para a mesma pasta e rode:

   ```sh
   sha256sum --check --ignore-missing SHA256SUMS.txt
   ```

3. Na pasta do download, instale. O `apt` pede a sua senha e baixa o que faltar do sistema:

   ```sh
   sudo apt install ./prometeu_<versão>_amd64.deb
   ```

   No fim, o `apt` pode avisar que o arquivo não pôde ser lido pelo usuário `_apt`. É só um aviso: a
   instalação foi feita.

4. Abra **Prometeu** pelo menu e escolha a pasta das suas notas (o vault).

O pacote não tem assinatura digital e não vem de um repositório do `apt`: por isso o `apt upgrade`
não o atualiza.

## Usar

- **Prometeu**: indexa as notas, continua observando as mudanças ("Ao vivo") e abre o Universo na
  janela. A pasta escolhida fica guardada em `~/.config/prometeu/app.json`.
- **Trocar o vault**: no menu do sistema, com o botão direito no atalho, ou em **Configurações →
  Mudar de vault**.
- **Conectar com IA**: um clique registra o Prometeu no Claude Code, Claude Desktop, Codex ou Hermes,
  com cópia de segurança do arquivo de configuração antes.
- **Terminal e MCP à mão**: o comando `prometeu` é o completo. Para o Claude Code, por exemplo:

  ```sh
  claude mcp add --transport stdio prometeu -- prometeu mcp serve --vault <caminho-do-vault>
  ```

## Atualizar

Em **Configurações → Atualizações**, "Procurar atualizações" consulta o GitHub. Se houver versão nova,
mostra o link para baixar o pacote e o comando para instalar por cima. O Prometeu não baixa nem instala
nada sozinho, e não pede a sua senha. As notas e a configuração não mudam.

O WebKitGTK, o motor da janela, é do sistema e se atualiza com ele. O Python e as bibliotecas de dentro
do pacote só mudam com uma versão nova do Prometeu.

## Remover

```sh
sudo apt remove prometeu
```

As suas notas, o índice (`.prometeu/`, dentro do vault) e a configuração (`~/.config/prometeu`) ficam.

## O que foi conferido

| Onde | O quê |
|---|---|
| CI do GitHub (workflow `app-linux`), em contêiner de cada um dos três sistemas | O pacote instala, abre pelo atalho do menu em X11 e em Wayland, lê um PDF, responde ao MCP, mostra a atualização, atualiza por cima e é removido sem tocar nas notas |
| Contêiner, à mão | As telas, o seletor de pasta e o Grafo detalhado, sem placa de vídeo ([linux-janela.md](../../docs/design/linux-janela.md)) |
| Computador de verdade | Nada ainda: faltam GNOME e KDE, placa de vídeo (inclusive NVIDIA) e **Conectar com IA** num cliente instalado |

Se a janela abrir em branco, rode `WEBKIT_DISABLE_DMABUF_RENDERER=1 /opt/prometeu/python/bin/python3 -I -m prometeu.app`
e conte o resultado numa [issue](https://github.com/resende-g/prometeu/issues), com o sistema e a placa de
vídeo.

## Como é montado

`montar.sh` (no Linux, com Docker, curl e Node 22) gera `build/linux/prometeu_<versão>_amd64.deb`:

1. compila a interface web e junta as licenças das bibliotecas dela;
2. baixa o Python 3.13 do python-build-standalone e confere o SHA-256 fixado no script;
3. num contêiner do Ubuntu 22.04, compila o PyGObject, o pycairo e o wheel do Prometeu;
4. instala `requirements.lock`, `requirements-mcp.lock` e `apps/linux/requirements-app.lock`, todos com
   `--require-hashes`, e o wheel; corta do Python o que não é usado;
5. confere que o Python cortado importa tudo, valida o atalho e a ficha do menu e fecha o pacote.

`testar_pacote.sh` faz, dentro de um contêiner, as conferências da primeira linha da tabela acima.

A versão é publicada junto com a do Windows: veja
[Publicar uma versão](../windows/README.md#publicar-uma-versão).
