# Pacote MSIX para a Microsoft Store: é viável?

**Conclusão (2027-01-01):** sim. O Prometeu atual roda num pacote MSIX de confiança total, **sem** a capacidade `unvirtualizedResources`. Uma coisa precisa mudar antes da loja: o MCP registrado nos clientes de IA tem de usar um nome fixo (alias), porque o caminho do `python.exe` muda a cada versão.

O instalador do GitHub continua igual. Este documento é só sobre o pacote da loja, que ainda não existe para o público.

## Como foi medido

O roteiro é [`apps/windows/testar_msix.ps1`](../../apps/windows/testar_msix.ps1), que roda no job `msix` do workflow `app-windows`. Ele empacota a mesma pasta do instalador, assina com um certificado criado no próprio run, instala e compara o que o Prometeu vê de dentro do pacote com o que um programa de fora vê. Cada linha da tabela do run é uma medida. As que o aplicativo precisa que continuem valendo reprovam o job se mudarem.

Tudo rodou no **CI**, em 2027-01-01: Windows Server 2025 (compilação 26100), Windows Server 2022 (20348) e Windows 11 em ARM (26200), onde o pacote x64 roda pela emulação do sistema. A gravação no `AppData` e o MCP foram repetidos sem os poderes de administrador, como em quem instala pela loja. Nada disto rodou ainda num computador de verdade. Run: [53214127495](https://github.com/resende-g/prometeu/actions/runs/53214127495).

## Gravação no AppData

A [documentação](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-behind-the-scenes) diz que todo arquivo novo no `AppData` vai para uma área privada do pacote. Nos três sistemas, isso só aconteceu quando a **pasta** também era nova:

| Gravação feita pelo Prometeu dentro do pacote | Um programa de fora vê? |
|---|---|
| Arquivo novo numa pasta nova, direto no `AppData` | **Não** |
| Arquivo novo numa pasta que já existia, ou numa subpasta nova dela | Sim |
| Arquivo que já existia, aberto para escrita ou trocado com `os.replace` | Sim |
| Arquivo nos dados de outro pacote (`AppData\Local\Packages\…`) | Sim |
| Pasta temporária e pasta do usuário (`.claude.json`, `.codex`, `.hermes`) | Sim |

O resultado foi o mesmo com e sem administrador.

- **Conectar com IA** só grava no Claude Desktop se a pasta dele já existe. Por isso o arquivo aparece para ele, exista antes ou não, e o que já estava no arquivo fica.
- **`%APPDATA%\Prometeu`** é uma pasta nova para quem nunca usou o instalador do GitHub. Nesse caso, o `app.json`, que guarda qual é o vault, fica na área privada e sai com o pacote. As notas não são tocadas. Quem já usava o instalador continua com a configuração que tinha, e remover o pacote não a apaga.

`unvirtualizedResources` desligaria esse desvio, mas a Microsoft [diz](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/app-capability-declarations) que ela é para certos jogos e que não deve ser usada em outros casos. Não é necessária.

## MCP aberto pelos clientes de IA

| Como o cliente abre o servidor | Antes de atualizar o pacote | Depois |
|---|---|---|
| Caminho do `python.exe` na pasta do pacote (o que o Prometeu registra hoje) | Responde no Server 2025 e no Windows 11; "Acesso negado" no Server 2022 | **Não existe mais** |
| Alias `prometeu-python.exe` | Responde | Responde |

O alias foi aberto pelo cliente MCP em Python e pelo `cross-spawn` do Node, que é o que o SDK de TypeScript do MCP usa, com o caminho completo e só com o nome. A pasta do pacote tem a versão no nome, então toda atualização quebraria o registro atual.

## Worker, janela e atualização

- **Limites do worker.** Os 22 testes de Job Objects do repositório passam dentro do pacote: memória, tempo de processador, prazo total e encerramento junto com o pai. O pacote já põe o aplicativo num Job Object, e o do worker funciona dentro dele.
- **Janela.** Abre pelo menu Iniciar com os argumentos do manifesto (`uap10:Parameters`, a partir do Windows 10 2004) e não precisa de um executável a mais. O servidor só escuta em `127.0.0.1`.
- **Atualizar com o Prometeu aberto.** O Windows recusa (`0x80073D02`) enquanto a janela ou um servidor MCP estiver aberto. Se quem atualiza pede para fechar, os dois são fechados e a versão nova entra. Não deu para medir o que a loja faz, porque o pacote não está nela.
- **Tamanho.** 64 MB.

## O que isto muda nas próximas etapas

| Etapa | Mudança |
|---|---|
| PRO-18, MCP | Dentro do pacote, registrar o alias com o caminho completo. Se o arquivo gravado for parar na área privada, recusar com uma explicação, em vez de dizer que conectou. Conferir também a pasta do Claude Desktop que vem em MSIX, que segundo [relatos](https://github.com/anthropics/claude-code/issues/26073) é `AppData\Local\Packages\Claude_…\LocalCache\Roaming\Claude` |
| PRO-19, atualização | Esconder "Atualizar agora" e dizer que a loja atualiza. A partir do Windows 11 24H2, o manifesto pode [adiar a atualização](https://devblogs.microsoft.com/insidemsix/msix-servicing-while-in-use/) enquanto o aplicativo estiver em uso (`uap17:UpdateWhileInUse`) |
| PRO-20, montagem | A loja não aceita [versão que comece com zero](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements). Proposta: somar 1 ao primeiro número, só no pacote (0.4.0 vira 1.4.0.0). Não definir o identificador da barra de tarefas dentro do pacote, que já tem o dele. Gerar os ícones nos tamanhos da loja a partir de `docs/brand/` |
| PRO-21, ficha | `runFullTrust` é uma capacidade restrita e pede justificativa no envio: o Prometeu é um programa de área de trabalho comum, que lê a pasta de notas escolhida pela pessoa |

## Limites conhecidos

- **MCP sem administrador, em aberto.** No Windows 11 respondeu. Nos dois Windows Server o servidor abriu e saiu em seguida, com o vault de teste criado pelo administrador numa pasta do CI. A suspeita é a permissão dessa pasta; a rodada seguinte repete a medida com o vault na pasta do usuário.
- **Windows 10.** O GitHub não tem máquina com ele. O manifesto aceita a partir da versão 2004, mas nada foi medido ali.
- **Claude Desktop de verdade.** Não estava instalado. O que foi medido é se um programa de fora vê o arquivo e se o servidor responde a um cliente MCP.
- **Loja.** A certificação, a assinatura da Microsoft e a atualização pela loja só dão para conferir depois do envio.
