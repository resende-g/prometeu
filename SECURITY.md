# Política de segurança

## Sistema e fronteiras

Prometeu é uma aplicação local que lê PDF não confiável e publica EPUB local.
Entrada, texto, metadados, links e estrutura do PDF são controláveis por atacante.
Configuração da CLI e executável/JAR de EPUBCheck são fornecidos pelo usuário.
Não há backend, conta, endpoint público ou envio de documentos.

## Invariantes exigidas

- Inspeção e parsing devem ocorrer em processo supervisionado com limites finitos,
  timeout que encerra o processo e limites de memória/CPU onde suportados.
- Nunca executar ações, JavaScript ou anexos do PDF; não desserializar pickle da entrada.
- Rejeitar criptografia e conteúdo relevante não extraível neste MVP sem OCR.
- Nunca sobrescrever entrada ou alias. Saída existente falha por padrão; validar
  temporário antes da publicação atômica e preservar não sobrescrita em corridas.
- XML estruturado, DTD/entidades proibidas, sem scripts, handlers ou recursos remotos.
- Conversão não usa rede, telemetria, histórico ou cache documental persistente.
- Logs normais mostram etapas/contagens/códigos, sem texto integral ou controles de terminal.

## Achados reportáveis

Execução de código, exfiltração, path traversal, escrita arbitrária, perda silenciosa
de conteúdo, destruição de entrada/saída anterior e limites ineficazes são problemas
relevantes. O adapter não é sandbox. Testes não provam ausência de vulnerabilidades.
Não há exclusão de classes de falha nem risco de segurança aceito implicitamente.

## Estado e limitações

Na Wave 1, inspeção e extração usam subprocessos encerrados e recolhidos pelo
supervisor em timeout, excesso de memória ou IPC. No macOS, o controle de memória
é RSS por libproc, amostrado nominalmente a cada 20 ms; não é uma reserva rígida
e pode haver excesso entre amostras. RLIMIT_CPU limita o worker; RLIMIT_AS só é
usado no Linux. A matriz final executou Linux real em container somente leitura,
sem rede, limitado por cgroup a 2 GiB, 2 CPUs e 256 processos; isso comprova o
comportamento observado nessa configuração, não constitui sandbox contra kernel ou
runtime comprometido. A aplicação requer o processo principal em macOS/Linux para
o prazo por SIGALRM. O prazo inclui snapshot, processamento, validação e fsync,
terminando antes da publicação atômica; não há garantia de prazo para um syscall de
filesystem bloqueado pelo sistema.

A entrada é aberta, verificada e copiada para diretório privado. A publicação
sem sobrescrita usa `os.link`: um destino concorrente nunca é substituído.
`--force` usa `os.replace`, sem seguir symlinks ou escrever no inode anterior.
Mudanças observadas até a última checagem cancelam a publicação, mas POSIX rename
não oferece comparação e troca: um escritor externo que mude o destino entre
essa checagem e o rename pode ter seu destino substituído. A proteção contra
aliases vale para o estado verificado; não cobre mutação adversarial simultânea
do namespace por outro processo com permissão de escrita. Para coordenação
estrita entre escritores, use saída distinta e sem `--force`.

O validador reabre o ZIP com limites de tamanho/entradas, proíbe DTD, entidades,
instruções de processamento e conteúdo fora do perfil XHTML/CSS gerado. A revisão
independente do diff terminou sem bloqueantes, e o artefato sintético passou no
EPUBCheck 5.3.0 e no Kindle Previewer 4.0.0. Essas evidências não substituem uma
auditoria de segurança nem provam ausência de vulnerabilidades. O estado verificado
está em docs/execution-status.md. Vulnerabilidades desconhecidas de dependências
continuam possíveis; processamento nunca deve ocorrer com privilégios elevados.
Não se promete remoção de temporários após falha irrecuperável do sistema.

## Como relatar uma falha

Use o canal privado do GitHub: no repositório, abra **Security → Report a
vulnerability** ([link direto](https://github.com/resende-g/prometeu/security/advisories/new)).
É preciso ter uma conta no GitHub. O relato chega ao mantenedor sem ficar público.

Não publique os detalhes numa issue ou num pull request, e não anexe documentos
reais: se precisar de um exemplo, use um arquivo fictício que cause a mesma falha.

## Fronteira desktop experimental

A GUI de desenvolvimento expõe somente `select_and_inspect_pdf`,
`convert_selected_pdf` e `reveal_epub` à janela principal. Entrada e destino são
escolhidos por diálogos nativos e mantidos no Rust; o frontend não fornece caminhos
ou executáveis. Título, autor, idioma e identificador vindos do React são tratados
como input não confiável e revalidados no bridge e no core. O Rust chama módulos
Python por argv fixo, envia JSON limitado a 32 KiB, recebe até 64 KiB e impõe prazo
externo de 130 s; o pipeline mantém os limites existentes (padrão 120 s). Há uma
operação por vez.
Em Unix, Python e worker pertencem a grupo próprio. Fechamento normal da janela,
saída e timeout encerram somente esse grupo, recolhem o child direto e então
permitem a saída do app. Nenhum PID é descoberto por nome para enviar sinais.
Nenhum shell, filesystem genérico, abertura arbitrária de arquivos ou plugin de
rede é exposto. No macOS, localizar usa `/usr/bin/open -R` somente com o último
caminho publicado e retido no Rust. A conversão nunca solicita sobrescrita.
Conteúdo de metadados é renderizado como texto no React.

PROMETEU_PYTHON é configuração confiável do desenvolvedor em builds debug; não
aceita valor da UI. Release recusa inspeção e conversão até existir sidecar empacotado.
A CLI/bridge e o parser não são uma sandbox. O core atual depende de mecanismos
POSIX; a bridge recusa Windows, sem reduzir silenciosamente a supervisão.
Não há persistência documental/biblioteca nesta fatia, apenas rascunho e caminhos
da sessão em memória.
O runtime não adiciona tráfego de rede; o Vite de desenvolvimento usa loopback.

O shell foi compilado e exercitado em macOS arm64, com fixture sintética real
e caminho Unicode/espaços. CSP, capabilities específicas, retorno por IPC/Channel,
conversão, EPUBCheck e localização no Finder foram verificados. O teste de processos confirma
que a terminação do grupo preserva um processo não relacionado. Esses testes
não garantem recuperação após término forçado externo/crash do próprio app. A CSP de produção é estrita; a de desenvolvimento
permite inline para o refresh React/Vite, sem origens remotas. Empacotamento,
assinatura e revisão de avisos transitivos para distribuição ficam pendentes;
Cargo.lock está versionado. Linux/Windows não foram validados nesta sessão.


## Gate J: escrita fora do vault e rede, só por clique

Duas exceções às fronteiras acima, ambas pedidas pelo mantenedor e disparadas **somente por um
clique** na interface web local (que já exige token e confere `Host` e `Origin`):

- **Conectar com IA** (`POST /api/integracoes/<cliente>`, `application/conectar_ia.py`):
  registra o servidor MCP `prometeu` em Claude Code, Claude Desktop, Codex ou Hermes. A lista de
  clientes e de arquivos é fechada (nenhum caminho vem da requisição). Com o programa do cliente
  no `PATH`, usa a linha de comando dele (`claude mcp add`, `codex mcp add`), sem shell e com
  prazo. Sem ele, edita só a entrada `prometeu` do arquivo fixo de configuração: copia o
  original para `<arquivo>.prometeu-<data>.bak`, grava num temporário ao lado e troca com
  `os.replace`; arquivo que é link simbólico, inválido, fora de UTF-8 ou maior que 4 MiB é
  recusado sem nenhuma escrita. O comando registrado é o Python do próprio Prometeu.
  Instalar as skills (`POST /api/integracoes/skills`) só escreve em
  `<pasta de skills do agente>/<skill>/` e nunca sobrescreve skill que não seja do Prometeu.
- **Procurar atualizações** (`POST /api/atualizacoes`, `application/atualizacoes.py`): uma
  requisição HTTPS à API pública do GitHub (`api.github.com/repos/resende-g/prometeu/releases`),
  com `User-Agent` genérico, prazo de 8 s e teto de 1 MiB. Não envia nada do vault nem do
  computador; o link devolvido só é usado se for de `https://github.com/`. No pacote `.deb` do
  Linux, a interface mostra também o nome do arquivo e o comando para instalá-lo. O Prometeu não o
  baixa, não o instala e não pede senha: quem faz isso é a pessoa.
- **Atualizar agora** (`POST /api/atualizacoes/instalar`, `application/atualizar.py`): só existe no
  aplicativo instalado pelo instalador do Windows; em qualquer outro modo a rota responde 409.
  O pedido não leva versão nem endereço: a versão vem de uma consulta nova à lista de releases e
  os endereços são montados no código, no repositório do Prometeu. Redirecionamento só em HTTPS e
  só para `github.com` e `*.githubusercontent.com`; teto de 400 MiB. O instalador só é aberto se o
  SHA-256 bater com o `SHA256SUMS.txt` da mesma release; senão é apagado. O Prometeu espera a
  leitura de documento em andamento na interface e então fecha; o instalador encerra os outros
  processos que usam a instalação (o MCP de um cliente de IA, um comando no terminal).
  **Limite:** o instalador não tem assinatura digital, e o arquivo e o SHA-256 vêm do mesmo lugar.
  A conferência pega download corrompido ou trocado no caminho, não uma release publicada por
  quem controlasse a conta do GitHub do mantenedor (que deve usar verificação em duas etapas).

O link do portfólio, em Configurações, é um link comum: só abre no navegador se for clicado e não
leva nada do vault.

Fora desses três cliques, `convert`, `ingest`, `index`, `mcp serve` e `graph serve` continuam
sem rede e sem escrever fora do vault.

## Pacote do Linux

O aplicativo do Linux é um `.deb` instalado à mão (`apps/linux/`), sem repositório do `apt`:

- **Sem assinatura digital.** O pacote e o `SHA256SUMS.txt` vêm da mesma release. Comparar a soma pega
  download corrompido ou trocado no caminho, não uma release publicada por quem controlasse a conta do
  GitHub do mantenedor.
- **O que ele instala:** o Python e as bibliotecas em `/opt/prometeu`, o comando `/usr/bin/prometeu`, o
  atalho, os ícones e a ficha do menu, e o aviso de licenças. Não há serviço, tarefa agendada nem script
  que rode na instalação ou na remoção, e nada roda como administrador além do próprio `apt`.
- **Como ele roda:** com o seu usuário e com `python3 -I`, que ignora a pasta atual e as variáveis
  `PYTHON*`. Remover o pacote não apaga as notas nem a configuração.
- **Quem corrige o quê:** o WebKitGTK, que desenha a janela, é do sistema e recebe as correções da
  distribuição. O Python e as bibliotecas de dentro do pacote só são corrigidos por uma versão nova do
  Prometeu. O `apt upgrade` não o atualiza.
- **Limite declarado:** o isolamento de processos do WebKitGTK 4.1 vem desligado, e o pywebview não o
  liga. A janela só abre a interface local do Prometeu; links externos vão para o navegador.

## Leitura automática de `prometeu/_entrada/`

Desligada por padrão; só liga por um clique em Configurações (`POST /api/entrada-automatica/ligar`,
com token e conferência de `Host` e `Origin`) e só funciona com o servidor web aberto
(`web/entrada_automatica.py`):

- Lê apenas arquivos comuns diretamente em `prometeu/_entrada/`: links, junções, subpastas,
  ocultos e o que não começa como PDF ou ZIP nem termina em `.md` ou `.markdown` são ignorados. O
  nome passa pelas regras do vault.
- Cada documento passa pelo mesmo processo filho, pelos mesmos limites e pela mesma vaga única do
  upload; o Markdown, pelo caminho descrito na próxima seção. O original não é alterado, movido nem apagado, e nada usa a rede.
- A escolha e a lista do que já foi lido (nome, data, tamanho e código de falha, sem texto de
  documento) ficam em `.prometeu/entrada-automatica.json`. Arquivo inválido, grande demais ou que
  é link vale como desligada.
- **Limite declarado:** a escolha acompanha o vault. Quem abre um vault copiado de outra pessoa com
  a opção ligada passa a ler os documentos novos da pasta de entrada dele; a opção aparece ligada em
  Configurações. O alcance é o da ingestão manual: notas dentro do próprio vault.

## Notas escritas no Prometeu e troca de vault

O editor (`POST /api/editor`, `web/editor.py` e `vault/escritas.py`) é a única rota que grava o que
a pessoa digita. Exige o token e confere `Host` e `Origin`, como as outras, e só aceita JSON:

- Escreve apenas em `prometeu/notas/`, em arquivos `.md`, com as regras de nome, link simbólico e
  junção do resto do vault, até quatro subpastas. Caminho fora dali é `VAULT_PATH_OUTSIDE`.
- Nota nova nunca cai em cima de outra. Salvar exige a versão (SHA-256) que foi aberta: se o
  arquivo mudou no disco, a resposta é `NOTE_CHANGED` e nada é gravado sem a pessoa mandar. Antes
  de gravar sobre um texto que não saiu dali, copia o anterior para `.prometeu/backup/`.
- Mudar o título ou a pasta corrige os links só nas outras notas de `prometeu/notas/`. Notas fora
  dela nunca são alteradas.
- O texto da nota não vira HTML: o editor monta nós do próprio esquema e o desenho é pintado em
  `<canvas>`, a partir de valores conferidos (cor, número, tipo). Nada de fora é baixado.
- Propriedades do frontmatter que o editor não entende são mantidas como estão.

**Mudar de vault** (`POST /api/vault/trocar`) só existe no aplicativo: a requisição não leva caminho
nenhum, a pasta é escolhida na janela do sistema, e a troca não acontece durante a leitura de um
documento. No servidor aberto pelo terminal a rota responde 409.

### Markdown recebido pronto

Um arquivo `.md` ou `.markdown`, enviado em Enviar documentos ou posto na pasta de entrada ligada,
vira nota em `prometeu/notas/` (`application/notas_recebidas.py`):

- Não há conversão nem processo à parte: o Prometeu confere que é texto em UTF-8 com até 4 MiB e
  grava os bytes como vieram. PDF e ZIP com nome de Markdown seguem para o leitor de documentos.
- O nome do arquivo passa pelas regras desta seção; nada é gravado fora de `prometeu/notas/`, link
  e junção não são seguidos e nenhuma nota existente é reescrita.
- **Limite declarado:** o conteúdo não é limpo. Um Markdown de outra pessoa entra com as
  propriedades, os links e o HTML que ela escreveu, como se você o copiasse para a pasta. No leitor do
  Prometeu ele é tratado como dado, igual às outras notas; outro programa pode tratá-lo de outro jeito.

## Acetes: coletas de outro programa viram notas

Pedido do mantenedor. O Acetes é outro programa local, com um painel em `127.0.0.1`. A página
**Acetes** (`/api/acetes`, com o mesmo token, `Host` e `Origin` das outras rotas) lê as coletas dele.
No aplicativo de celular, as rotas respondem 409 (`MOBILE_NOT_SUPPORTED`).

- **Só depois do clique.** Antes de **Conectar ao Acetes**, nada procura a pasta nem a porta do
  Acetes. A escolha fica em `.prometeu/acetes.json` do vault; **Desconectar** a desfaz.
- **O que é lido fora do vault:** `painel.txt`, de onde saem só a porta e a chave do painel, e os
  textos convertidos em `vaults/` da pasta do acervo que o painel informa. Link simbólico, junção e
  `..` no caminho são recusados, e cada texto vai até 2 MiB. O `ajustes.json` do Acetes, que pode
  ter a senha do banco, não é aberto.
- **Conexão** só com o literal `127.0.0.1`, sem proxy e sem seguir redirecionamento, e só com um
  servidor que se identifica como Acetes. A chave não vai para log, mensagem nem resposta.
- **O conteúdo é hostil**, porque veio de sites: cada linha tem teto de 1 MiB, HTML e marcação do
  Markdown são escapados, só `http` e `https` viram link, e o nome do arquivo passa pelas regras de
  nome do vault. A escrita usa `vault/escritas.py`, só em `prometeu/notas/Acetes/`, e não sobrescreve.
- **Tetos:** um recebimento por vez, 10 mil notas em cada um, 50 MiB no arquivo enviado à mão.

**Limite:** um programa do mesmo usuário que escreva em `painel.txt` pode apontar o Prometeu para
outra porta local. Ele já teria acesso ao vault e às coletas de qualquer forma.

## Aplicativo do iPhone

O servidor é o mesmo: só `127.0.0.1`, com token novo a cada abertura e conferência de `Host` e
`Origin`. Outros aplicativos do aparelho alcançam a porta, mas não têm o token.

- O acesso às notas é o que o iOS concede à pasta escolhida no seletor do sistema. O aplicativo
  guarda só o marcador dessa pasta.
- Enviar documentos, conectar IA, atualizar e a pasta de entrada respondem 409
  (`MOBILE_NOT_SUPPORTED`). Não há subprocessos: o leitor de documentos hostis não roda no iPhone.
- A tela só abre endereços do próprio servidor; link externo vai para o Safari. O aplicativo não
  leva o OpenSSL nem faz pedidos à internet.
- Se a pasta não aceita hardlink, a publicação usa o clone de arquivo da Apple e confere o conteúdo
  pelo resumo criptográfico, já que o clone é outro arquivo.
- O iCloud Drive e outros serviços podem gravar na pasta ao mesmo tempo. O editor recusa salvar por
  cima de uma nota que mudou, como no computador; o aplicativo não usa a coordenação de arquivos do
  iOS.

## Ingestão (PDF, EPUB, DOCX) e vault

Desde a 0.2.0 o `prometeu ingest` lê PDF, EPUB e DOCX hostis e publica notas Markdown
num vault local (Obsidian). O núcleo continua sem rede, sem LLM e sem execução de
conteúdo do documento. Nada disso é sandbox.

### Worker e ambiente

Todo leitor roda em `python -P -m prometeu.worker` (sem o diretório do script nem o
cwd no `sys.path`), com ambiente limpo: `PYTHONHOME`, `PYTHONSTARTUP`, `PYTHONUSERBASE`,
`PYTHONINSPECT` e `PYTHONPATH` herdados nunca passam. No Windows, num venv, o launcher
`python.exe` do venv criaria um processo filho (o que o Job proíbe), então o supervisor
inicia `sys._base_executable` com um `PYTHONPATH` montado a partir das entradas do venv
em `sys.path`. **Janela aceita:** o interpretador arranca antes de ser atribuído ao Job
Object; nesse intervalo ele só executa a biblioteca padrão e o pacote do projeto, e o
worker só lê o pedido do stdin depois de atribuído ao Job. A resposta do worker é JSON
com teto de bytes (`WORKER_IPC_LIMIT`); JSON inválido ou fora do esquema é recusado
(`DOCUMENT_JSON_INVALID`, `DOCUMENT_JSON_LIMIT`), nunca desserializado por pickle.

O servidor MCP registrado por Conectar com IA, o processo que a interface abre para ler um
documento e o `prometeu.cmd` também usam `-P`: nenhum deles carrega módulos da pasta atual.

### Windows: diferenças de supervisão

- **Job Objects.** Memória rígida por processo, tempo de CPU por processo,
  `KILL_ON_JOB_CLOSE` (supervisor morto fecha o Job e mata o worker) e limite de um
  processo ativo (o worker não cria filhos). Não há `RLIMIT_*` nem `libproc`.
- **Classificação de memória e CPU.** O Windows encerra o processo que estoura o limite
  sem dar chance de resposta. O supervisor classifica a morte sem resposta como
  `WORKER_MEMORY_LIMIT` ou `WORKER_CPU_LIMIT` por heurística: pico de memória ou CPU
  de usuário a partir de 90% do limite. Abaixo disso a falha é `WORKER_FAILED`. É uma
  inferência, não uma observação direta do motivo da morte.
- **Prazo cooperativo.** Sem `SIGALRM`, o prazo global é conferido entre as etapas. Uma
  etapa longa só é interrompida se for supervisionada (o worker, com prazo de parede);
  o `export` do Markdown **não é interrompível** e pode ultrapassar o prazo antes de ser
  checado. No POSIX o prazo continua por `SIGALRM`.
- **Publicação sem `dir_fd`.** O Windows não tem `dir_fd`: o diretório de destino é fixado
  por identidade (volume e índice do arquivo, conferidos antes de cada escrita), e a
  publicação nova usa `os.link`. Existe uma corrida de substituição do diretório entre a
  conferência e a operação, declarada e não eliminável sem `dir_fd`.
  Links simbólicos e junções são recusados na leitura e na escrita.

### ZIP e XML (EPUB e DOCX)

O ZIP é validado pela central directory antes de qualquer leitura: no máximo 2000
entradas, 200 MiB no total, 50 MiB por entrada e razão de compressão de 100 (com piso de
4096 bytes); nomes absolutos, com `..`, unidade, nomes reservados do Windows, duplicados
sob normalização Unicode, criptografados ou links são recusados (`ZIP_LIMIT`). A leitura
tem teto de bytes reais, não do que o cabeçalho declara. O XML usa `expat`: DOCTYPE,
entidades e declarações externas são proibidos (`XML_DTD_FORBIDDEN`), com limite de
profundidade (64) e de elementos (1.000.000) (`XML_LIMIT`); `xml-stylesheet` e `xml-model`
são recusados. Macros do DOCX nunca são executadas nem copiadas (`DOCX_MACROS_IGNORED`),
nenhuma URL é acessada, e EPUB com DRM ou layout fixo é recusado.

### Markdown

O texto do documento é dado, nunca sintaxe: caracteres de controle e de formatação são
removidos ou normalizados, a pontuação com significado em Markdown/Obsidian recebe
escape (nada vira wikilink, embed, comentário `%%`, tag, âncora `^id`, callout, HTML ou
autolink), e o frontmatter só carrega texto simples entre aspas. Um valor hostil não
imita a sentinela da seção do usuário. O validador reparseia a nota e compara o texto
com o do documento (`MARKDOWN_TEXT_MISMATCH`, `MARKDOWN_ANCHOR_INVALID`) antes da
publicação. `gerado_sha256` cobre só as chaves geradas e o corpo até a sentinela; as
chaves do usuário (por exemplo `tags`) e tudo abaixo da sentinela ficam de fora e são
preservados na republicação.

### Vault

- Nota editada à mão na parte gerada (hash não confere) não é reescrita:
  `VAULT_NOTE_EDITED`. Falta de sentinela ou frontmatter também bloqueia, pois não haveria
  como preservar o texto do usuário.
- `prometeu ingest --force` é a única forma de substituir a parte gerada de uma nota
  editada à mão. Faz: salva a nota antiga em `.prometeu/backup/` antes de qualquer
  escrita, regenera só a parte gerada, preserva chaves de frontmatter do usuário e tudo
  abaixo da sentinela. Não faz: não publica sobre nota sem sentinela ou frontmatter
  legível, não ignora conflito de identidade (`VAULT_ID_COLLISION`) nem nota bloqueada
  (`VAULT_NOTE_LOCKED`), e não apaga backups. Sem `--force` nada muda.
- Antes de substituir uma parte gerada alterada, a nota antiga é copiada byte a byte para
  `.prometeu/backup/<nome>.<AAAAMMDDTHHMMSSZ>.md` (aviso `VAULT_BACKUP_SAVED`).
- A atualização prende o arquivo atual com um hardlink, confere os bytes de base, confere
  que o nome ainda aponta para o arquivo do hardlink (mesmo `st_dev`/`st_ino`; um editor
  que salva por `rename` troca o arquivo e força nova decisão), faz o `os.replace` e
  confere de novo pelo hardlink. **Janelas residuais** (nem POSIX nem Windows têm
  compare-and-swap de arquivo): um `rename` do editor entre a última checagem de
  identidade e o `replace`; uma gravação no lugar depois da releitura final pelo
  hardlink. Em sistema de arquivos sem identidade de arquivo (`st_ino` 0) a checagem de
  identidade não é possível e só a releitura vale. Para coordenação estrita entre
  escritores, não ingira num vault aberto em edição concorrente.
- Nota regravada com CRLF ou BOM (git `autocrlf`, OneDrive, outro editor) tem a parte
  gerada (até a sentinela) lida em LF e sem BOM; a seção do usuário fica byte a byte, CRLF
  dele inclusive. Se não há nada a atualizar, o arquivo fica intocado; se há, a nota
  original é copiada byte a byte para `.prometeu/backup/` antes (aviso
  `VAULT_BACKUP_SAVED`) e a parte gerada é gravada em LF. A proteção por hash vale igual: parte
  gerada editada continua exigindo `--force`.
- Linha em branco ou comentário `#` no frontmatter é do usuário e é preservada, mesmo
  logo depois de uma chave gerada. Chave entre aspas vale como a mesma chave sem aspas
  (`"tags"` é `tags`); uma chave gerada escrita entre aspas pelo usuário bloqueia a nota
  (`VAULT_NOTE_EDITED`) em vez de gerar chave duplicada.
- **Durabilidade no Windows.** O Windows não sincroniza entradas de diretório: o conteúdo
  do backup e da nota recebe `fsync`, mas a entrada criada por `link`/`replace` depende do
  journal do NTFS. Numa queda de energia logo após a publicação, a nota nova pode
  sobreviver sem a entrada do backup; o POSIX faz `fsync` do diretório.
- Códigos novos de entrada e vault: `INPUT_FORMAT_UNKNOWN`, `INPUT_TOO_LARGE`,
  `VAULT_PATH_OUTSIDE`, `VAULT_NOT_FOUND`, `VAULT_FS_UNSUPPORTED`, `VAULT_PATH_TOO_LONG`,
  `VAULT_NOTE_EDITED`, `VAULT_ID_COLLISION`, `VAULT_ATTACHMENT_INVALID`,
  `VAULT_NOTE_LOCKED`. A lista completa e as categorias estão em
  `docs/guia-de-manutencao.md`.
