# Prometeu para iPhone

O mesmo Prometeu do computador num aplicativo: o Universo, a busca, o leitor e o editor de notas,
com o motor rodando dentro do iPhone. Precisa do iOS 17 ou mais novo.

> **Estado:** primeira versão, testada num simulador de iPhone 16e. Ainda não foi conferida num
> iPhone de verdade nem está na App Store.

## Usar

Na primeira abertura, toque em **Escolher pasta** e aponte a pasta das suas notas Markdown: em *No
Meu iPhone*, no iCloud Drive ou em outro serviço que apareça no aplicativo Arquivos. Se o seletor
abrir em *Recentes*, vá em **Explorar**, entre na pasta e toque em **Abrir**. O Prometeu lembra dela. Para mudar, vá em **Configurações → Mudar de vault**.

- As notas ficam onde estão. O Prometeu grava só em `prometeu/` e `.prometeu/`, dentro da pasta.
- O índice da busca fica no aplicativo, não na pasta. Se o iOS o apagar, ele é refeito.
- Notas do iCloud Drive que ainda não baixaram são pedidas ao abrir e aparecem quando chegam.
- O aplicativo não usa a internet. A sincronização da pasta, se houver, é do serviço que você
  escolheu.

**Ainda não faz no iPhone:** ler PDF, EPUB e DOCX, conectar IA, pasta de entrada automática e modo
paisagem. Notas criadas a partir de documentos no computador abrem normalmente.

## Instalar sem Mac

O arquivo `Prometeu-<versão>.ipa` sai do workflow **app-ios** (artefato `Prometeu-iPhone`, que baixa
como `.zip`). O iOS só instala aplicativos assinados com uma conta Apple, e o `.ipa` sai sem essa
assinatura. Há dois caminhos:

| | Conta Apple gratuita | Apple Developer Program |
| --- | --- | --- |
| Custo | nenhum | assinatura anual paga |
| Instalação | pelo Windows, com um programa de terceiros, como o [Sideloadly](https://sideloadly.io) | pelo TestFlight, no próprio iPhone |
| Validade | 7 dias; depois, instale de novo por cima | a do TestFlight |
| App Store | não publica | publica |

Com a conta gratuita: abra o `.ipa` no Sideloadly com o iPhone no cabo, entre com a conta Apple e
instale. No iPhone, ative o **Modo de Desenvolvedor** em *Ajustes → Privacidade e Segurança* e
confie na conta em *Ajustes → Geral → VPN e Gerenciamento de Dispositivo*. O Sideloadly não é da
Apple nem do Prometeu e pede a sua conta: se for usá-lo, prefira uma conta Apple só para isso.
Instale por cima, sem apagar o aplicativo e com a mesma conta, para não perder a escolha da pasta. As
notas ficam na sua pasta, não no aplicativo.

O caminho do TestFlight ainda depende de configurar a assinatura no workflow.

## Montar

Num Mac com Xcode 26, Node 22 e Python 3.15, na raiz do repositório:

```bash
apps/ios/montar.sh preparar   # Python para iOS (SHA-256 conferido), interface e motor
apps/ios/montar.sh testar     # testes no simulador de iPhone 16e
apps/ios/montar.sh ipa        # build/ios/Prometeu-<versão>.ipa
```

Depois do `preparar`, `apps/ios/Prometeu.xcodeproj` também abre no Xcode.

## Como funciona

- `Prometeu/`: telas em SwiftUI, seletor de pastas, marcador da pasta escolhida e a `WKWebView`.
- `PonteMotor.m`: inicia o Python numa thread própria e chama `prometeu.movel.chamar`, com JSON na
  ida e na volta.
- `src/prometeu/movel.py`: indexa a pasta, observa as mudanças e serve a interface em `127.0.0.1`,
  com um token novo a cada abertura.
- Quando o aplicativo volta do segundo plano, o servidor local é conferido e religado se o iOS o
  tiver fechado.
- `embutido/` (fora do Git) guarda o Python e o motor montados pelo `preparar`. Os módulos `_ssl` e
  `_hashlib` ficam de fora: o aplicativo não leva o OpenSSL.
