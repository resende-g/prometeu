# Site do Prometeu

Página do projeto, em <https://resende-g.github.io/prometeu/>. É HTML e CSS com um pouco de TypeScript para o céu; não usa React e nada dela entra no pacote Python. A documentação técnica continua em [`docs/`](../docs/).

## O que vem do aplicativo

O site importa, sem copiar, o que já existe em `web/frontend`: mudou lá, muda aqui.

| O quê | De onde |
|---|---|
| Universo, esfera de Dyson e Cérebro | `web/frontend/src/universo/` (`cena.ts`, `desenho.ts`, `dyson.ts`, `neural.ts`) |
| Cores, fontes e vidro | `web/frontend/src/styles/tokens.css` e `chapa.css` |
| Ícone e favicon | `web/frontend/public/` |
| Imagem do Open Graph | `docs/brand/assets/prometeu-capa.jpg` |

Só são do site o enquadramento da abertura (`src/enquadramento.ts`), o laço de desenho com pausa (`src/cosmos.ts`) e a página.

## Trabalhar no site

Com Node 22:

```sh
cd site
npm ci
npm run dev        # http://localhost:5173/prometeu/
npm run lint
npm run test       # comandos, links e dados iguais aos do repositório
npm run build      # monta em site/dist
npm run e2e        # confere o site montado num navegador, em quatro larguras
```

O `e2e` usa o Chrome do sistema. Para usar outro navegador, aponte a variável `CHROMIUM` para o executável.

## Regras do texto

- Só o que o repositório confirma. Os comandos são conferidos contra o `README.md` em `testes/conteudo.test.ts`.
- Nenhum pedido a outro domínio: a política de conteúdo (CSP) da página bloqueia, e o `e2e` confere.
- Capturas só do aplicativo real, com dados fictícios, e com esse aviso na legenda.

## Capturas e céu de exemplo

As capturas e `src/ceu-exemplo.json` saem do aplicativo real, aberto sobre um vault inventado. Elas mostram a versão que o botão da página baixa: refaça quando sair uma release com a interface mudada, não antes, e confira a legenda, o texto alternativo e as medidas das imagens em `index.html`. As atuais são da 0.3.5; a 0.3.6 não mudou essas telas, e a 0.4.0 mudou o menu: refaça-as depois de publicá-la. Na raiz, com o Prometeu instalado e a interface compilada (`npm run build:prod` em `web/frontend`):

```sh
python site/exemplo/gerar_vault.py /tmp/exemplo-prometeu
cd site
npm run capturas -- /tmp/exemplo-prometeu ../.venv/bin/python
```

A pasta passada a `gerar_vault.py` não pode ter um exemplo anterior.

## Publicação

O workflow [`site`](../.github/workflows/site.yml) monta e testa em todo PR que muda o site ou o que ele importa. Na `main`, também publica no GitHub Pages. Antes de publicar, confere se a release mais recente tem o `Prometeu-Setup-<versão>.exe` e o `prometeu_<versão>_amd64.deb`, porque a página oferece os dois. Entre o merge que pede um arquivo novo e a release que o traz, a publicação falha de propósito e o site anterior continua no ar; depois da release, rode o workflow à mão.

O GitHub Pages precisa estar com **Settings → Pages → Source: GitHub Actions**.
