# Prometeu para Windows

Instalador do aplicativo: o Universo numa janela própria, com o ícone do Prometeu, sem terminal
e sem instalar Python à parte.

## Instalar

1. Baixe `Prometeu-Setup-<versão>.exe` da
   [release mais recente](https://github.com/resende-g/prometeu/releases) (a partir da 0.3.3).
   Para testar uma branch, use o artefato `Prometeu-Setup-Windows` do workflow **app-windows**.
   Para conferir o arquivo, compare `Get-FileHash .\Prometeu-Setup-<versão>.exe` com o
   `SHA256SUMS.txt` da release.
2. Abra o instalador. Ele não é assinado digitalmente: se o Windows mostrar "O Windows
   protegeu o computador", clique em **Mais informações** e depois em **Executar assim mesmo**.
3. O Prometeu é instalado só para o seu usuário, sem pedir administrador, em
   `%LOCALAPPDATA%\Programs\Prometeu`, com atalhos no Menu Iniciar e, se quiser, na Área de
   Trabalho.

## Usar

- **Prometeu**: na primeira vez, pede a pasta das suas notas (o vault) e guarda a escolha em
  `%APPDATA%\Prometeu\app.json`. Indexa o vault, continua observando as mudanças ("Ao vivo") e
  abre o Universo na janela.
- **Prometeu (trocar o vault)**: pergunta a pasta de novo.
- **Conectar com IA**: em Configurações, um clique registra o Prometeu no Claude Code, Claude
  Desktop, Codex ou Hermes (com cópia de segurança do arquivo de configuração antes).
- **Terminal e MCP à mão**: `%LOCALAPPDATA%\Programs\Prometeu\prometeu.cmd` é o comando
  `prometeu` completo. Para o Claude Code, por exemplo:

  ```powershell
  claude mcp add --transport stdio prometeu -- "$env:LOCALAPPDATA\Programs\Prometeu\prometeu.cmd" mcp serve --vault "C:\caminho\do\vault"
  ```

A janela usa o WebView2 (o motor do Edge), que já vem no Windows 10 e 11. Desinstalar pelo
"Adicionar ou remover programas" remove o aplicativo; a configuração e o vault ficam.

Os avisos de licença das bibliotecas estão na pasta `licencas` da instalação, em
`python\LICENSE.txt` e na pasta de cada biblioteca Python.

## Atualizar

Em **Configurações → Atualizações**, "Procurar atualizações" consulta o GitHub. Se houver versão
nova, **Atualizar agora** baixa o instalador, confere o SHA-256, fecha o Prometeu, instala por cima
e o abre de novo. O vault e a configuração não mudam. Os clientes de IA que estiverem usando o MCP
do Prometeu perdem a conexão durante a troca: reabra-os depois. O botão existe a partir da 0.3.3.

O arquivo baixado fica em `%LOCALAPPDATA%\Prometeu\atualizacao`, com o log do instalador ao lado, e
é apagado na atualização seguinte.

## Como é montado

`montar.ps1` (no Windows, com Python 3.13, Node 22 e Inno Setup 6):

1. compila a interface web;
2. gera o wheel do Prometeu;
3. baixa o Python 3.13 oficial pelo pacote NuGet `python` e confere o SHA-256 fixado no script;
4. instala nele `requirements.lock`, `requirements-mcp.lock` e `requirements-app.lock`
   (pywebview e o pythonnet, que o pywebview usa no Windows), todos com `--require-hashes`, e o
   wheel;
5. confere que o Python embutido importa o aplicativo e roda `prometeu --help`;
6. gera as imagens das telas e compila `prometeu.iss` com o Inno Setup.

No CI, `testar_atualizacao.ps1` instala o resultado, atualiza por cima com o aplicativo aberto e
confere que ele volta sozinho.

O Python é completo (não o "embeddable"), então a leitura de documentos continua isolada num
processo separado, como na linha de comando. O ícone é `apps/desktop/src-tauri/icons/icon.ico`,
gerado por `docs/brand/gerar_icones.py`; o mesmo script desenha as telas do instalador
(`--assistente`). Os atalhos apontam para `prometeu-busto.ico`: ao trocar o ícone de novo, troque
também esse nome em `montar.ps1`, `prometeu.iss` e `testar_atualizacao.ps1`, senão o Windows pode
continuar mostrando a imagem antiga, que ele guarda pelo caminho do arquivo.

## Pacote da Microsoft Store

Ainda em teste, sem versão para o público. `montar.ps1 -SoPasta` para na pasta do aplicativo, sem gerar
o instalador. No CI, `testar_msix.ps1` a empacota em MSIX com o manifesto de `msix/`, instala com um
certificado de teste e mede o que muda. O resultado está em
[docs/design/msix.md](../../docs/design/msix.md). Não rode esse teste na sua máquina: ele confia num
certificado e grava no `AppData`.

## Publicar uma versão

1. No PR, suba a versão em `pyproject.toml` e `src/prometeu/__init__.py` e escreva a seção
   `## [<versão>]` do `CHANGELOG.md`, que vira o texto da release.
2. Depois do merge na `main`: aba Actions → **release** → **Run workflow**, na `main`.

O workflow recusa outra branch, versão sem notas e tag que já existe; roda os testes, monta o
instalador e o pacote `.deb` do Linux e só então cria a tag `v<versão>` e a release com o `.exe`, o
`.deb` e o `SHA256SUMS.txt`, que traz as duas somas. Se um dos dois falhar, nada é publicado.
