# Changelog

Mudanças relevantes do projeto, montadas a partir do `git log` da `main`, da tag `v0.1.0` e das versões do `pyproject.toml`. Este arquivo não substitui o histórico Git; as evidências de cada gate estão em [`docs/execution-status.md`](docs/execution-status.md) e [`docs/gates.md`](docs/gates.md).

## [Não lançado]

### Adicionado
- **Busca no texto das notas**: a busca do Universo acha também pelo que está escrito nas notas, não só pelo título. Cada nota aparece uma vez, com o trecho e as palavras em destaque, e brilha no céu. A última palavra pode estar incompleta, e acentos não importam. Num vault grande, a nota que não cabe no céu abre direto no leitor.

## [0.4.0] — 2027-01-01 — Aplicativo para Linux, Acetes, Markdown e menu novo

### Adicionado
- **Aplicativo para Linux**: pacote `.deb` para Ubuntu 22.04, Ubuntu 24.04 e Debian 12 (64 bits, Intel ou AMD), com a janela própria, o atalho no menu e o comando `prometeu`. Traz o próprio Python. Instala com `sudo apt install ./prometeu_0.4.0_amd64.deb`; removê-lo não apaga as notas nem a configuração. Foi testado em contêineres dos três sistemas, ainda não num computador de verdade. [Como instalar](https://github.com/resende-g/prometeu/blob/main/apps/linux/README.md).
- **Acetes**: página nova que conecta, num clique, ao Acetes aberto no mesmo computador, lista as coletas e cria uma nota para cada registro em `prometeu/notas/Acetes/<bot>/`. O recebimento mostra o andamento, pode ser parado e continua de onde parou. Receber de novo não repete nem reescreve notas. Se o Acetes estiver em outro computador, a página aceita o arquivo `.jsonl` exportado por ele.
- **Enviar documentos** e a pasta de entrada aceitam Markdown (`.md` e `.markdown`, em UTF-8, até 4 MiB). O arquivo não é convertido: vira nota em `prometeu/notas/` com o mesmo conteúdo. Enviar de novo o mesmo arquivo não repete a nota; outro conteúdo com o mesmo nome ganha um número.
- A release traz o `.deb` do Linux ao lado do instalador do Windows, com as duas somas no mesmo `SHA256SUMS.txt`. Se um dos dois pacotes falhar, nada é publicado.
- No Linux, **Procurar atualizações** mostra a versão nova, o link dela e o comando para instalar. O Prometeu não baixa nem instala nada sozinho.

### Corrigido
- Os pacotes levam os avisos de licença que faltavam: no instalador do Windows, os das bibliotecas da interface, do WebView2 e do `proxy-tools`, na pasta `licencas`. O `.deb` já tinha os da interface e deixa de levar as DLLs do WebView2, que o Linux não usa.
- Aplicativo do Windows: a janela e a barra de tarefas mostravam o ícone do Python. Agora mostram o do Prometeu desde a abertura.
- Conectar com IA, no Hermes: **Reconectar** dizia que conectou, mas deixava o comando antigo. Agora troca o comando e mantém o resto do arquivo. Se o arquivo estiver num formato que não dá para trocar com segurança, avisa e não altera nada.
- Fechar o Prometeu no meio da leitura de um documento agora encerra a leitura. Antes ela continuava por até 150 s e ainda gravava a nota. O documento fica em `prometeu/_entrada/`; com a leitura automática ligada, é lido na próxima abertura.
- MCP: o roteiro do `mapa` mandava a IA usar `relacionados`, uma ferramenta que não existe. Agora cita só as que o servidor oferece.

### Segurança
- O servidor MCP, a leitura de documentos e o `prometeu.cmd` não carregam mais código Python da pasta em que são abertos. **Se você já conectou uma IA, clique em Reconectar na página Conectar com IA** e reinicie o cliente: a conexão antiga continua com o comando anterior.

### Alterado
- **Interface**: menu lateral com o nome de cada seção (barra embaixo no celular) no lugar da barra de ícones. Enviar documentos, Conectar com IA e Configurações viraram páginas. No Universo, as vistas, os ajustes, o filtro e **Criar nota** ficam no alto, com nome. O busto saiu do canto e foi para o menu.
- Os textos da interface usam a fonte Poppins, e o nome no menu, a Archivo Black. As duas vão junto com o aplicativo; nada é baixado.
- Universo: a lista do que a busca achou some quando você escolhe uma nota, em vez de ficar sobre o painel dela.
- Linux: a janela do aplicativo usa sempre o GTK com o WebKitGTK 4.1 e, se ele faltar, diz quais pacotes instalar ([decisão](https://github.com/resende-g/prometeu/blob/main/docs/design/linux-janela.md)).

## [0.3.6] — 2026-12-24 — Árvore no grafo detalhado e mais avisos de PDF

### Adicionado
- **Grafo detalhado em forma de árvore**: a escolha **Rede** ou **Árvore** fica no próprio painel do grafo, com a mesma busca e os mesmos filtros. As pastas são o caule e os galhos; as notas, folhas. Passar o mouse numa pasta destaca o que há nela; numa nota, mostra as ligações. A busca também acha pastas pelo nome. Substitui o botão que levava à Árvore da tela inicial.
- PDF: `convert` e `ingest` avisam também quando há sinais de tabelas (`PDF_TABLES_FLATTENED`), que saem como texto corrido, e quando o idioma declarado no arquivo não parece ser o do texto (`PDF_LANGUAGE_MISMATCH`). O idioma declarado é mantido; no `convert`, `--language` informa outro.

### Corrigido
- Grafo detalhado: ocupava só parte da altura da janela; no celular, ficava atrás do painel de filtros; e o nome da nota sob o mouse saía claro sobre fundo branco.

### Alterado
- PDF: o limite de páginas é conferido antes da leitura. Um livro acima do limite é recusado logo no começo, e a mensagem diz qual é o limite.

## [0.3.5] — 2026-12-23 — Notas de texto e canvas, Árvore, zoom e leitura melhor de PDF e EPUB

As correções de PDF e EPUB valem para o que for lido a partir desta versão. Uma nota já criada só muda quando você lê o arquivo de novo.

### Adicionado
- **Lápis embaixo do busto**, no Universo: cria uma nota de texto ou um canvas. As duas ficam em `prometeu/notas/`, em arquivos Markdown comuns, e salvam sozinhas.
- **Nota de texto**: editor em página, com barra de formatação (títulos, negrito, itálico, realce, listas, tarefas, citação, código e tabela) e o Markdown como único formato salvo. O que o editor não sabe mostrar aparece como texto e volta ao arquivo.
- **Canvas**: desenho com traço de mão (formas, setas que acompanham a forma em que estão presas, linhas, traço livre, texto, borracha, zoom, desfazer) e cartões de notas. O arquivo é uma nota Markdown com o desenho no formato aberto do Excalidraw e, embaixo, os textos e as ligações por extenso, para a busca, o grafo e a IA lerem.
- **Detalhes da nota**, nos dois: pasta, tags, propriedades e ligações. Para ligar a outra nota, digite `[[` ou use **Ligar nota**. Mudar o título ou a pasta corrige os links das outras notas de `prometeu/notas/`.
- Se o arquivo mudou em outro programa, o editor não o sobrescreve: mostra o conflito e deixa escolher. A versão anterior vai para `.prometeu/backup/`.
- **Árvore**, terceira vista do cosmos: o vault é o caule, cada pasta é um galho, cada subpasta um galho menor e cada nota uma folha. Leis, tags e afins que não têm nota no vault ficam como folhas no chão.
- Zoom com os botões **+** e **−** no universo, no cérebro e na árvore; também com a roda do mouse, com as teclas `+`, `-` e `0`, e arrastando o fundo para mover. No universo, pontos pequenos continuam nítidos ao aproximar.
- **Mudar de vault** em Configurações, no aplicativo do Windows: escolhe outra pasta e reabre nela, sem reinstalar nem editar arquivo. No navegador, a tela mostra o comando equivalente.
- **Aplicativo para iPhone** (`apps/ios`), primeira versão em teste: pede a pasta das notas na primeira abertura, pelo seletor do iOS, e traz o Universo, a busca, o leitor e o editor, com o motor rodando no próprio aparelho. O índice fica no aplicativo, fora da pasta das notas. Não lê documentos nem conecta IA. O workflow `app-ios` gera o `.ipa` e o testa num simulador de iPhone 16e. Ainda não foi conferido num iPhone e não faz parte dos arquivos desta release.
- Zoom com dois dedos no universo, no cérebro, na árvore e no canvas, em telas de toque.
- **Portfólio** no fim das Configurações: abre <https://resende-g.github.io/> no navegador.
- PDF: `convert` e `ingest` avisam quando há sinais de notas (`PDF_NOTES_NOT_LINKED`) ou de texto em colunas (`PDF_COLUMNS_NOT_SEPARATED`) e dizem em que páginas. O texto continua saindo como antes: notas sem ligação e colunas que podem se misturar.

### Corrigido
- Aplicativo do Windows: janelas pretas de terminal apareciam enquanto o Prometeu estava aberto, a cada documento lido e a cada consulta do painel **Conectar com IA**. Os programas que ele chama agora abrem sem janela.
- Nada indicava que algo estava carregando: o ícone de carregamento ficava parado quando o sistema pede menos movimento, e várias esperas não tinham aviso. Agora um aviso com o que está acontecendo aparece em toda espera de mais de um quarto de segundo, inclusive na leitura de documentos e na abertura do aplicativo.
- PDF: a primeira linha recuada virava um parágrafo separado do resto do texto. Agora fica no mesmo parágrafo; título centralizado, assinatura e linha curta continuam separados.
- PDF: um cabeçalho, rodapé ou número de página no meio da frase não separa mais o parágrafo que continua na página seguinte.
- PDF: palavras cortadas no fim da linha continuavam cortadas ("emba- lagem") com frequência. Nos documentos que repetem o hífen na linha seguinte quando ele é da palavra ("guarda-" / "-chuva"), as demais quebras passam a ser desfeitas, exceto em páginas com sinal de texto fora de ordem, como as de duas colunas. Nos outros, basta a palavra inteira aparecer mais vezes que a forma com hífen.
- EPUB: o inteiro de uma fração mista se juntava ao numerador e mudava o número ("3 1/2" virava "31/2"). Agora ficam separados.
- EPUB: expoentes se juntavam ao número e mudavam o valor (10⁶ virava "106"). Agora o número sobrescrito sai como sobrescrito.
- EPUB: versos, endereços e outras linhas quebradas com `<br>` viravam uma linha só. Agora a nota mantém as quebras, também em listas, tabelas e notas de rodapé.
- EPUB: a nota de rodapé começava com o próprio número repetido quando o link de volta não tinha marca. Agora ele é reconhecido pelo destino.

### Alterado
- `README.md` e `SECURITY.md` indicam o canal privado do GitHub (**Security → Report a vulnerability**) para relatar falhas de segurança, no lugar do aviso de que não havia canal.

## [0.3.4] — 2026-12-22 — Ícone novo, leitor de notas em tela cheia e site

### Adicionado
- Leitor de notas em tela cheia. Clicar numa estrela continua abrindo o painel lateral; **Ler nota** agora abre a nota inteira, formatada a partir do arquivo: títulos, listas aninhadas, tarefas, tabelas (também as mescladas), avisos, realce, código, notas de rodapé e as imagens extraídas do documento. Tem sumário, tags, propriedades e ligações; os links entre notas abrem no próprio leitor, com voltar e avançar. Antes, a nota aparecia no painel lateral, sem formatação e só com os primeiros 4.000 caracteres.
- Rota `GET /api/nota/<id>`, só leitura, com o Markdown do arquivo da nota. O caminho vem do índice e nada fora do vault é lido, nem por link simbólico ou junção.
- Site do projeto em <https://resende-g.github.io/prometeu/>, na pasta `site/`: uma página com o Universo desenhado pelo código do próprio aplicativo, capturas da interface com dados fictícios, instalação, privacidade e limites. Sem rastreamento, cookies nem pedido a outro domínio.
- Workflow `site`: monta e testa a página nos PRs e a publica no GitHub Pages pela `main`, se a release mais recente tiver o instalador do Windows.

### Alterado
- Ícone do aplicativo novo: busto esculpido de um homem negro, em pedra preta, com black power branco em mechas de chama e olhos vermelhos. Vale para a interface web, o site, o desktop, o instalador e a janela do Windows, e substitui o perfil com dreads.
- Instalador do Windows: o busto aparece nas telas do instalador, no lugar da figura genérica do Inno Setup. Os atalhos usam um arquivo de ícone com nome novo, e o Explorer é avisado no fim, para o ícone antigo não continuar aparecendo depois de atualizar.
- Universo: o busto aparece pequeno no canto superior esquerdo da tela inicial e sai quando o painel da nota abre ali.
- Protótipo Tauri (`apps/desktop`): a tela inicial mostra o busto no lugar do retrato na chapa de aço.
- Capa do README e da prévia de link do site: o busto em cima do nome em serifada itálica, como no centro do Universo, no lugar do retrato com o cabelo em chamas e do logotipo em grafite.
- O ícone passa a ter fundo transparente, sem o quadrado preto. Nos tamanhos pequenos (até 48 px) a silhueta tem um fio cinza, para aparecer tanto em fundo claro quanto na barra de tarefas escura. No iPhone e no iPad, que não aceitam transparência, o fundo é preto.

### Corrigido
- Com uma nota aberta no Universo e a janela entre 721 e cerca de 1160 px de largura, a dock ficava por cima do painel e cobria o botão "Fechar". Agora o painel começa abaixo dela.
- As notas que o Prometeu gera para leis, julgados, órgãos, obras e pessoas (`prometeu/normas/` etc.) apareciam duas vezes no Universo e no grafo, como documento e como a própria entidade, e entravam na conta de documentos: um vault com 38 notas que citam 40 normas mostrava "Documentos 78". Agora cada uma é uma estrela só, a da entidade, com as ligações e a pasta da nota gerada, e a conta é a dos documentos de verdade. Vale também para o `mapa` e para a busca, que não repete o título da lei e continua achando o que você anotou na nota dela. O índice não muda, e não é preciso reindexar.
- Ao abrir uma lei (ou julgado, órgão, obra, pessoa), o leitor de notas mostra também as tags que você pôs na nota dela. A ferramenta MCP `ler_nota`, que devolvia a lei sem texto, passa a trazer o que você anotou nela, com o `caminho` e as tags.

## [0.3.3] — 2026-12-22 — Interface em vidro, vários documentos e atualização num clique

A numeração pula a 0.3.2, que não existiu. É a primeira release desde a 0.3.0 e inclui tudo da 0.3.1, que não chegou a ser publicada (ver a seção 0.3.1 do `CHANGELOG.md`).

### Adicionado
- Envio de vários PDF, EPUB e DOCX de uma vez, no painel e na página de envio, com o andamento de cada arquivo. Os documentos são lidos um por vez; se um falha, os outros continuam. Fechar o painel não interrompe a fila (recarregar a página, sim).
- **Atualizar agora** (Configurações → Atualizações), no aplicativo do Windows: com um clique, baixa o instalador da release oficial no GitHub, confere o SHA-256, fecha o Prometeu, instala por cima e o abre de novo. Nada é baixado sem o clique, e o vault e as configurações não mudam. Quem tem a 0.3.1 ainda instala a 0.3.3 à mão; daí em diante, o botão basta. A atualização por cima é testada numa máquina Windows do CI, em toda montagem do instalador.
- Workflow `release`, só à mão e só pela `main`: confere a versão e as notas, roda os testes, monta o instalador do Windows e publica a tag, as notas, o `Prometeu-Setup-<versão>.exe` e o `SHA256SUMS.txt`. Com isso, "Procurar atualizações" acha o instalador.
- Leitura automática da pasta de entrada, desligada por padrão (Configurações, "Pasta de entrada"): com a opção ligada e o Prometeu aberto, todo PDF, EPUB ou DOCX novo em `prometeu/_entrada/` vira nota sozinho. Só lê um arquivo depois que ele para de mudar, um por vez, na mesma vaga do envio pela página. O que já estava na pasta ao ligar não é lido; o arquivo original não é movido nem apagado; a falha aparece com o motivo e só se repete se o arquivo mudar ou em "Tentar de novo". Rotas `GET /api/entrada-automatica` e `POST /api/entrada-automatica/ligar`, `/desligar` e `/tentar`; a escolha fica no vault, em `.prometeu/entrada-automatica.json`.

### Alterado
- Ícone do aplicativo novo, fornecido pelo Gabriel: perfil com cabelo em dreads e fumaça vermelha, sobre fundo preto. Vale para o instalador e a janela do Windows, a interface web e o desktop.
- A falha de leitura no envio diz o motivo (PDF digitalizado, com senha, EPUB com DRM) ou, nos casos raros, o código; e a página espera a ingestão até depois do prazo do servidor (160 s; antes desistia aos 120 s, com o servidor ainda ocupado).
- CI: um run por mudança em vez de dois (`push` só na `main`; as branches, pelo PR), e três jobs de macOS por run em vez de cinco (Python 3.11, 3.13 e o desktop). O macOS deixa de testar o Python 3.12; o job `mcp` separado sai do macOS porque o `check` já roda os mesmos testes.
- O instalador remove os pacotes Python da versão anterior antes de copiar os novos, para não sobrar arquivo antigo.
- `actions/upload-artifact` fixada por SHA, a mesma versão que já rodava.
- `README.md`, `STATUS.md`, `ROADMAP.md` e `ARCHITECTURE.md` atualizados com os gates G a J na `main`.
- Interface web em vidro escuro, com uma dock de ícones no lugar da barra preta: no topo no computador, embaixo no celular; o nome de cada ícone aparece ao passar o mouse. Um ícone só alterna Universo e Cérebro; o filtro de tipos, os ajustes do céu, o grafo detalhado e Conectar com IA ganham ícone próprio. O céu ocupa a tela inteira.
- O centro do cosmos vira uma pequena esfera de Dyson de anéis em movimento: a estrela brilha pelos vãos, que mudam enquanto os anéis se abrem e se encaixam de novo. Fica parada com "Girar" desligado ou movimento reduzido.
- O logotipo e "Conhecimento local" saem do topo da interface web; o ícone do aplicativo fica no instalador e no favicon.
- O cosmos também se atualiza 6 s depois de uma nota nova, para alcançar o índice da observação do vault; antes, só na hora em que o envio terminava.
- O envio pela página espera a vez quando já há uma ingestão em andamento, em vez de falhar.
- Formato não reconhecido e nome de arquivo recusado ganham uma frase no lugar do código.

### Corrigido
- O desfoque atrás dos painéis não aparecia no Chrome nem no aplicativo do Windows: o minificador apagava o `backdrop-filter`.

## [0.3.1] — 2026-12-21 — Gate J: Universo, mapa para agentes, integração e nova identidade

Design em [`docs/design/universo.md`](docs/design/universo.md).

### Adicionado
- J1: mapa do vault (`ConsultasGrafo.mapa`): pastas com o número de notas, documentos centrais com o caminho do arquivo, entidades e tags de topo. Ferramenta MCP `mapa`, somente leitura, sugerida como primeira chamada do agente e com um roteiro de navegação; rota `/api/mapa`; `pasta` de cada nó no `/api/grafo`.
- J2: skills `obsidian-markdown`, `obsidian-bases`, `json-canvas`, `obsidian-cli` e `defuddle` de obsidianmd/obsidian-skills (MIT, sem alteração) e skill `prometeu`, empacotadas no wheel. Comando `prometeu integrar`: detecta Obsidian, Claude Code, Claude Desktop, Hermes, Codex e `~/.agents` sem rede, mostra como ligar o MCP em cada um e, com `--instalar-skills`, copia as skills sem sobrescrever as que não forem do Prometeu.
- J6: documentos organizados por assunto em `prometeu/documentos/<assunto>/`, decididos sem IA pelas normas citadas (mesmo extrator do grafo) e por palavras-chave de 18 áreas do direito; áreas do usuário em `.prometeu/assuntos.toml` (aviso `SUBJECT_RULES_INVALID` se o arquivo for recusado); `--sem-assunto` no `ingest`; nota existente fica onde está; `prometeu organizar [--aplicar]` move as notas antigas sem nunca sobrescrever.
- J7: `prometeu assuntos sugerir [--escrever]`: rascunho de `assuntos.toml` tirado do próprio vault (tags e pastas do usuário com duas ou mais notas, normas citadas por pelo menos metade delas), com as áreas embutidas presentes e as normas sem área em comentário; só lê o índice e nunca altera o `assuntos.toml`.
- J8: aplicativo do Windows instalável: `Prometeu-Setup-<versão>.exe` (Inno Setup, só para o usuário, sem administrador) com o ícone do Prometeu, Python 3.13 oficial embutido e a interface numa janela própria (`python -m prometeu.app`, pywebview/WebView2). Pede a pasta do vault na primeira vez, indexa, observa as mudanças e abre o Universo; atalho "trocar o vault" e `prometeu.cmd` para o MCP. Montado por `apps/windows/montar.ps1` no workflow `app-windows`.
- J9: Conectar com IA em um clique (Configurações): registra o MCP do Prometeu no Claude Code, Claude Desktop, Codex e Hermes, pelo programa do cliente quando ele está instalado ou pelo arquivo fixo de configuração, com backup `.prometeu-<data>.bak`, escrita atômica e recusa de link simbólico ou arquivo inválido; instalar as skills também é um clique. Rotas `GET /api/integracoes` e `POST /api/integracoes/<cliente>` e `/skills`.
- J10: Procurar atualizações (Configurações): a única consulta à internet do Prometeu, só no clique (`POST /api/atualizacoes`), à lista de versões pública do GitHub, sem dado do usuário.
- J11: cabeçalho com painéis por cima do cosmos, em vez de trocar de tela: Universo (vista Universo ou Neural e os ajustes do céu), Grafo (tipos de nota visíveis e o grafo detalhado), envio como ícone em destaque com a descrição na dica e o arquivo solto ali mesmo, e Configurações com Conectar com IA, Atualizações, Aparência, Sobre e Termos em diálogo.
- J12: vista Neural: as notas desenham um cérebro de pontos (hemisférios com giros, cerebelo e tronco), cada órbita num lobo; nas duas vistas, segurar uma nota com o mouse a move e, ao soltar, ela volta com mola.
- Ícones da interface tirados da folha fornecida pelo Gabriel (`docs/brand/fonte/icones.svg`), no lugar do lucide.
- J3: tela inicial Universo: céu com uma estrela por nota, órbitas por tipo ou pasta, núcleo em esfera armilar, feixes de fogo nas ligações, busca com `/`, painel da estrela com leitura da nota, ajustes salvos e passeio quando ninguém mexe.

### Alterado
- Ícone do aplicativo: imagem fornecida pelo Gabriel (`docs/brand/assets/icone-fonte.webp`, recorte da arte-mestra), em favicon e ícones da interface web, nos ícones do desktop (Tauri) e no instalador do Windows, gerados por `docs/brand/gerar_icones.py`; `gerar_ativos_raster.py` deixa de gravar o ícone do desktop.
- A tela inicial (que mostrava o retrato) passa a ser o Universo, na identidade da arte-mestra (fundo preto, osso, brasa e aço; painéis `.chapa`); navegação renomeada para "Universo" e "Grafo".

### Nova identidade visual (PR #24, incluída na 0.3.1)

Por decisão do mantenedor, o projeto adota a identidade de uma arte-mestra fornecida por ele (`docs/brand/fonte/prometeu-arte.png`): retrato em gravura sobre chapa de aço escovado, cabelo em chamas cor de osso, chama vermelha e o logotipo PRO/ME/TEU em grafite escorrido.

#### Alterado
- Paleta nova, medida na arte: tinta `#000000`, carvão `#121110`, aço (`#B5AEA6`, `#8A837B`, `#5F5A54`), osso (`#EBD5B3`, `#F6EAD5`) e brasa (`#EC2024`, `#9C1015`). Contraste conferido em `docs/brand/DESIGN_TOKENS.md` e em `tokens.test.ts`.
- README: a capa passa a ser a arte (`docs/brand/assets/prometeu-capa.jpg`); o diagrama da arquitetura foi redesenhado (cartões em carvão com faixa de aço, título com escorridos) e mostra os gates F a I como feitos.
- Interface web: tema escuro; `.glass` virou `.chapa` e `--glass-*` virou `--chapa-*`; cabeçalho com o logotipo, navegação em placas de aço, retrato na página inicial, favicon com a marca, cores dos nós do grafo na paleta (com amostra no filtro) e rótulos em osso.
- Desktop: tema escuro, logotipo e retrato novos, ícone do app (`src-tauri/icons/icon.png`) com a cabeça em chamas. O logotipo antigo (`prometeu-logo.png`) saiu.
- Servidor web: serve `.jpg` como `image/jpeg`.
- `docs/brand/`: diretrizes, tokens, especificação do herói e diretrizes de interface reescritos; `docs/design/ui-ux.md` §8 marcado como substituído.

#### Adicionado
- `docs/brand/gerar_ativos_raster.py`: recorta da arte a capa, o retrato, o logotipo e o ícone do desktop.
- `docs/brand/gerar_svgs_readme.py`: aço escovado, escorridos e a nova marca (a chama vermelha sobre a chapa de aço).

#### Removido
- `docs/brand/assets/readme-hero.svg` e o desenho por código do herói com a balança em chamas (continuam no histórico do Git).

## [0.3.0] — 2026-12-17 — Gates F, G, H e I: grafo, MCP e interface web

Release que reúne os gates F (ingestão, 0.2.1), G (grafo), H (MCP) e I (interface web). Versão do pacote: 0.2.1 → 0.3.0. A tag não foi criada; o PR e o merge são do Gabriel.

### Adicionado
- Gate H: servidor MCP somente leitura por stdio (`prometeu mcp serve`), com `buscar`, `ler_nota`, `vizinhanca`, `caminho`, `listar_entidades`, `listar_tags`, `estatisticas`, `relacionados` e `ingerir` (só com `--permitir-ingestao`); teto de resposta de 32 KiB; extra opcional `[mcp]` travado por hash.
- Gate I: interface web local (`prometeu graph serve`) em `127.0.0.1`, com token, `Host` checado, CSP estrita, sem CORS e sem requisição externa: API de leitura do grafo (`/api/grafo`, `/api/no`, `/api/buscar`, `/api/estatisticas`), upload (`POST /api/upload`) com formato decidido pelo conteúdo, e CSRF por `Origin`.
- Gate I, front (`web/frontend`): React + Vite + TypeScript, grafo com sigma.js e graphology (ForceAtlas2 em worker), páginas do wireframe, painel lateral de Markdown com HTML bruto desligado e links seguros, ícones lucide-react e estilo glassmorphism com tokens próprios (nenhum ativo do kit Figma foi copiado).
- Build do front empacotado no wheel (`src/prometeu/web/static`, `npm run build:prod`).
- Testes: Vitest + Testing Library + MSW, Playwright (sem rede externa), medição de desempenho com 10 mil nós a 60 fps (`npm run perf:10k`) e ponta a ponta Python `tests/integration/test_web_e2e.py`.
- CI: job `web` (Node 22: `npm ci`, lint, typecheck, test e build), com actions fixadas por SHA.

### Alterado
- Zero `xfail` de segurança em `tests/security`. Os 6 últimos eram do gate I (I9) e esperavam funções Python de sanitização que o design não prevê: a sanitização é do front. Um teste foi corrigido (título hostil entre aspas, resposta do nó) e passou; os outros cinco foram trocados por `test_seg_web_frontend_xss.py`, que trava o contrato no repositório (nenhum canal de HTML bruto no front, links externos com `rel="noopener noreferrer"`, casos do Vitest e corpus XSS).
- Versão 0.3.0 em `pyproject.toml`, `prometeu.__version__` e no baseline do grafo (`tests/fixtures/grafo/baseline.json`).
- `ROADMAP.md`, `STATUS.md`, `README.md` e `docs/execution-status.md`: gates H e I concluídos.

## [2026-12-15] — Gate G: notas de entidade, prometeu index e ponta a ponta

PR #18, commits de `aed3889` a `5cca560`, aguardando merge.

### Adicionado
- G11: notas de entidade (normas, julgados, órgãos, obras e pessoas) em `prometeu/`, com seção "Citado em", proteção por hash da edição do usuário e aviso `INDEX_ENTITY_NOTE_EDITED` (`aed3889`, `graph/entidades.py`).
- G13: comando `prometeu index --vault <vault>`, com `--rebuild` (refaz o índice do zero) e `--watch` (reindexa o que muda; `--intervalo` de 1 a 60 s, padrão 2) (`2b7ecc1`, `cli/index.py`).
- G14: teste ponta a ponta ingestão → índice → consultas, pela CLI, com PDF, EPUB e DOCX gerados pelo próprio teste e rede bloqueada (`5319b07`, `tests/integration/test_grafo_e2e.py`).

### Alterado
- Correções da revisão de segurança: leitura do título de nota órfã de entidade com pasta fixada e checagem do arquivo antes e depois da leitura; "Citado em" com `LIMIT` e total no SQL (`5d260a7`).
- Xfail do gate G zerados, e a arquitetura do gate G consolidada em `docs/design/arquitetura.md`. O caso de timeout via MCP segue `xfail`, com motivo do gate H (`5cca560`).

## [2026-12-15] — Estado depois do PR #15 e ajustes da identidade

### Alterado
- `README.md`, `STATUS.md`, `ROADMAP.md` e `ARCHITECTURE.md`: G4–G8, G10 e G12 passam a constar na `main`; continuam pendentes G11, G13 e G14, o MCP e a interface.
- `ROADMAP.md`: o MCP tem oito ferramentas somente leitura (faltava `estatisticas`), mais `ingerir`, desligada por padrão.
- `README.md`: instalação e desenvolvimento também em PowerShell.
- Diagrama da arquitetura: a faixa "SUA MÁQUINA · NADA SAI DAQUI" passa a ser desenhada em blocos; em `<text>` pequeno o acento sumia quando o GitHub reduzia a imagem. A fonte em blocos ganhou acentos e cedilha.

### Adicionado
- `CONTRIBUTING.md`: todo PR que muda o estado de um gate atualiza `STATUS.md`, `ROADMAP.md` e `CHANGELOG.md` no mesmo PR.

## [2026-12-15] — Identidade visual e README no padrão do d-BMO

### Alterado
- `README.md` reescrito: capa desenhada por código no lugar do logotipo anexado, navegação, estado atual em destaque, diagrama da arquitetura, princípios, tabela de componentes com estado, documentação, início, segurança, identidade e licença com a ressalva de marca. As instruções de uso de `convert` e `ingest` foram mantidas.

### Adicionado
- `docs/brand/`: diretrizes da marca, design tokens (os mesmos do d-BMO, com contraste medido), especificação do herói, diretrizes de interface e a proposta, não aprovada, de levar a identidade escura para a interface web.
- `docs/brand/gerar_svgs_readme.py`: gera `readme-hero.svg`, `readme-arquitetura.svg` e `prometeu-marca.svg` só com a biblioteca padrão, sem rede e de forma determinística.
- `STATUS.md`, `ROADMAP.md`, `ARCHITECTURE.md` e este `CHANGELOG.md` na raiz, como portas de entrada para os documentos detalhados.

## [2026-12-15] — Regras de entidades, indexador e consultas na main

Merge do PR #15 (`d7342ca`), commits de `ccbb8e6` a `83a3177`.

### Adicionado
- G4–G8: regras de normas (`ccbb8e6`), julgados (`8c5e973`), órgãos (`17fcff6`), obras (`6395425`) e pessoas (`15b4691`), integradas ao mapa de regras com o baseline do corpus (`6d55be9`).
- G10: indexador incremental com trava, resolução de links e teste de equivalência com a indexação do zero (`b70f9dc`, `graph/indexer.py` e `graph/watch.py`).
- G12: consultas somente leitura com FTS5 seguro, cursor e tetos (`83a3177`, `graph/consultas.py` e `graph/cursor.py`).
- Corpus G1-r4 com ISBN válidos, normas canônicas e pessoas em referências (`4288459`).

### Corrigido
- Normas com id canônico pela tabela de siglas (`cf6edfc`).
- Julgados usam a tabela de órgãos para o nó do tribunal (`4ef057b`).

## [2026-12-14] — Gate G começa: arquitetura, parser, regras e store

### Adicionado
- `docs/design/arquitetura.md`, `docs/design/tdd.md`, `docs/design/ui-ux.md` e o plano `docs/plans/2026-12-14-gates-g-h-i.md`, com os testes de segurança T1–T23 em `tests/security/` (PR #12).
- G0: `check_name` recusa caracteres de controle e de formato, Unicode de compatibilidade, ignoráveis, barras falsas e nomes longos em bytes (`8a7a492`, `9e6d4b0`, `d70e2dd`).
- G1: corpus anotado à mão, medidor de precisão e vault sintético (`e18edc4`, `bca1310`, `1f09c53`).
- G2: parser de nota Markdown com trechos, seções, links e limites (`ce2644b`).
- G3: regras de estrutura, links, tags e URLs (`aa52a66`).
- G9: store SQLite com FTS5, WAL, `trusted_schema=OFF` e tabela de sinapses (`338fa2b`, `43c7ac8`).
- Registro das decisões Q1–Q6 e da aprovação das dependências do MCP e do front (`71f6e1b`).

## [2026-12-13] — 0.2.1: gate F fechado

### Corrigido
- ZIP: checagem própria do extra Unicode Path, sem depender do Python 3.12 (`2610679`).
- Vault: achados da revisão independente (linha neutra após chave gerada, chave entre aspas, salvar por `rename` durante a publicação) (`9010d7e`).
- Vault: nota com CRLF ou BOM é aceita, com backup antes de reescrever (`c358a04`).

### Adicionado
- `prometeu ingest --force`, com backup da nota antiga em `.prometeu/backup/` (`c6b9c91`).
- `paginas` no frontmatter das notas de PDF (`90e2b22`).

### Alterado
- Dependências com alertas de segurança: pillow, pacotes npm e crates do desktop (`ee998d2`).
- Versão 0.2.1 (`2ad165b`).

## [2026-12-13] — 0.2.0: ingestão de PDF, EPUB e DOCX no vault

### Adicionado
- `prometeu ingest`: uma nota Markdown por documento num vault do Obsidian, com frontmatter de proveniência e âncoras por parágrafo (`2a9da39`).
- Leitores nativos de EPUB e DOCX, com leitura segura de ZIP e XML sem dependências novas (`25db341`, `1fdc02d`, `6d19221`).
- Exportador Markdown com proveniência e validador independente (`0a3c521`, `95add5e`).
- Vault: layout, publicação atômica e proteção da edição do usuário por hash (`d0e6253`).
- Supervisão no Windows com Job Objects e `select_supervisor` (`240680d`, `26d308e`); CI no Windows (`0f2daa8`).
- Design do motor local de conhecimento e plano dos gates F–I (`37d500c`, `6c8b76e`).

## [2026-11-03] — Simplificação e guia de manutenção

### Alterado
- Simplificação de código duplicado, sem mudança de comportamento (`89e5c53`, PR #5).

### Adicionado
- `docs/guia-de-manutencao.md` (`1746546`).

## [2026-09-14] — 0.1.0

### Adicionado
- Tag `v0.1.0` sobre o merge do PR #2 (`4d2dcb8`), com a prontidão de release registrada em `docs/release-readiness.md`.
- Desktop alpha em `apps/desktop` (Tauri + React): inspeção, metadados e conversão pelo pipeline real (PR #1).
- Logotipo anexado no topo do README, logo depois da tag (`7b7fe90`).

## [2026-09-11] — Gates A–E: MVP de PDF para EPUB 3

### Adicionado
- Contratos imutáveis físico/semântico e CLI (`4a8c7c4`).
- Extração supervisionada do PDF em subprocesso (`7da17cf`).
- Builder e validador interno do EPUB 3 (`67a812f`); conversão integrada com publicação atômica (`9e5ae0a`).
- Reconstrução de headings H1/H2/H3 e capítulos (`325e209`).
- Validação final do MVP: matriz macOS/Linux, EPUBCheck 5.3.0 e Kindle Previewer 4.0.0 (`2582b4d`, `acd4f57`).
