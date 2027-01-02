<p align="center">
  <img src="docs/brand/assets/prometeu-capa.jpg" alt="Prometeu: busto esculpido de um homem negro, em pedra preta, olhando para a esquerda, com os olhos vermelhos e um black power de mármore branco cujas mechas sobem como chamas, sobre fundo preto; embaixo, o nome PROMETEU em letra serifada itálica cor de osso" width="100%">
</p>

<p align="center">
  <a href="https://resende-g.github.io/prometeu/">Site</a> ·
  <a href="ARCHITECTURE.md">Arquitetura</a> ·
  <a href="ROADMAP.md">Roadmap</a> ·
  <a href="SECURITY.md">Segurança</a> ·
  <a href="STATUS.md">Estado</a> ·
  <a href="docs/brand/README.md">Identidade visual</a>
</p>

# Prometeu

**O Prometeu é um motor local de conhecimento: lê documentos (PDF, EPUB e DOCX), publica cada um como nota Markdown com proveniência na sua pasta de notas e, a partir delas, monta um grafo determinístico que liga normas, julgados, órgãos, obras, pessoas, links e tags citados. Tudo roda na sua máquina, sem rede, sem conta e sem telemetria. Também converte PDF textual em EPUB 3.**

O Prometeu é o submódulo `stomach/prometeu` do [d-BMO](https://github.com/resende-g/d-BMO/tree/main/stomach), onde alimenta o BMO Knowledge.

<p align="center">
  <img src="docs/brand/assets/readme-universo.jpg" alt="Tela Universo do Prometeu, com notas de exemplo: à esquerda, o menu com Universo, Grafo detalhado, Enviar documentos, Acetes, Conectar com IA e Configurações; no centro, uma pequena esfera de Dyson e sete órbitas de estrelas; no alto, a busca, as vistas e o botão Criar nota" width="100%">
</p>

> [!NOTE]
> **Estado atual (2027-01-01):** este repositório está na versão **0.4.0**. O instalador para Windows e, a partir dela, o pacote para Linux estão na [release mais recente](https://github.com/resende-g/prometeu/releases/latest). O que funciona, com evidência e limites, está em [STATUS.md](STATUS.md); o que mudou, no [CHANGELOG.md](CHANGELOG.md).

## Começar

### Aplicativo para Windows

É o jeito mais simples: não precisa de terminal nem de instalar Python.

1. Baixe o `Prometeu-Setup-<versão>.exe` da [release mais recente](https://github.com/resende-g/prometeu/releases/latest).
2. Abra o instalador. Ele não tem assinatura digital: se o Windows mostrar "O Windows protegeu o computador", clique em **Mais informações** e em **Executar assim mesmo**. Para conferir o arquivo antes, compare o SHA-256 com o `SHA256SUMS.txt` da release.
3. Abra o Prometeu pelo Menu Iniciar e escolha a sua pasta de notas Markdown (o vault). Ele lê as notas e abre o [Universo](#universo-o-céu-do-seu-conhecimento).
4. Solte um PDF, EPUB, DOCX ou Markdown em **Enviar documentos**, e ele vira nota. Para ligar o vault à sua IA, use **Conectar com IA**.

A partir da 0.3.3, as versões seguintes chegam pelo próprio aplicativo: **Configurações → Procurar atualizações → Atualizar agora**. Detalhes em [apps/windows/README.md](apps/windows/README.md).

### Aplicativo para Linux

Para Ubuntu 22.04, Ubuntu 24.04 e Debian 12, em computadores de 64 bits (Intel ou AMD). Não precisa instalar Python.

1. Baixe o `prometeu_<versão>_amd64.deb` da [release mais recente](https://github.com/resende-g/prometeu/releases/latest) (a partir da 0.4.0).
2. Na pasta do download, instale pelo terminal. Ele pede a sua senha:

   ```sh
   sudo apt install ./prometeu_<versão>_amd64.deb
   ```

3. Abra o Prometeu pelo menu do sistema e escolha a sua pasta de notas.

O pacote foi testado em contêineres dos três sistemas, ainda não num computador de verdade. Como conferir, atualizar e remover: [apps/linux/README.md](apps/linux/README.md).

### iPhone

A primeira versão do aplicativo está em teste: abre a pasta de notas que você escolher, com o Universo, a busca, o leitor e o editor. Ainda não está na App Store. Como instalar e o que falta: [apps/ios/README.md](apps/ios/README.md).

### macOS, outros Linux ou linha de comando

Veja [Instalar pela linha de comando](#instalar-pela-linha-de-comando).

## Arquitetura

<p align="center">
  <img src="docs/brand/assets/readme-arquitetura.svg" alt="Arquitetura: PDF, EPUB e DOCX passam por um worker supervisionado sem rede, viram Markdown com proveniência na pasta de notas e alimentam um grafo determinístico em SQLite com FTS5, com regras de normas, julgados, órgãos, obras, pessoas, links, tags e URLs; um servidor MCP somente leitura e a interface web local consultam o grafo; tudo dentro da máquina do usuário" width="100%">
</p>

O Markdown é a fonte da verdade; o índice do grafo (`.prometeu/indice.sqlite`) é derivado dele e pode ser reconstruído. O grafo liga as obras, a doutrina, as normas e os julgados **citados** nos seus documentos; ele não traz o conteúdo dessas obras. Camadas, contratos e fronteiras em [ARCHITECTURE.md](ARCHITECTURE.md).

## Princípios

- **Local:** leitura, conversão e indexação acontecem na sua máquina; nenhum documento é enviado a lugar nenhum.
- **Internet só no seu clique:** nenhuma telemetria e nenhum serviço remoto. O Prometeu só acessa a rede em **Procurar atualizações** e **Atualizar agora**.
- **Documento é dado:** PDF, EPUB e DOCX são não confiáveis; são lidos num worker supervisionado e nunca executados.
- **Proveniência:** cada nota guarda hash, formato e origem, e cada parágrafo tem âncora; cada ligação do grafo aponta para o arquivo e o trecho de onde veio.
- **Determinismo:** o mesmo vault gera o mesmo grafo. Sem LLM e sem embeddings no núcleo.
- **Seu texto é seu:** o Prometeu escreve só em `prometeu/` e `.prometeu/` do vault, não sobrescreve nota editada à mão sem `--force` e faz backup antes.
- **Estado honesto:** só se documenta como pronto o que tem teste e evidência.

## Componentes

| Componente | Responsabilidade | Estado |
|---|---|---|
| `prometeu convert` | PDF textual simples, em uma coluna → EPUB 3 reflowable validado | Funciona (gates A–E, `v0.1.0`) |
| `prometeu ingest` | PDF, EPUB e DOCX → nota Markdown com proveniência no vault | Funciona (gate F, 0.2.1) |
| Worker supervisionado | Lê documentos hostis em subprocesso, sem rede e com limites | Funciona (Linux, macOS; Windows com Job Objects) |
| Grafo | Regras determinísticas, SQLite + FTS5, indexação incremental, notas de entidade, consultas | Funciona (gate G, 0.3.0) |
| `prometeu index` | Indexa o vault e gera as notas de entidade (`--watch`, `--rebuild`) | Funciona (gate G, 0.3.0) |
| Servidor MCP | Consultas somente leitura ao grafo para clientes de IA | Funciona (gate H, 0.3.0) |
| Interface web | Universo, Cérebro e Árvore, grafo navegável e envio de vários documentos, em `127.0.0.1` | Funciona (gates I e J; interface em vidro na 0.3.3) |
| Notas a partir do Acetes | Conecta ao Acetes aberto no mesmo computador e cria uma nota por registro coletado | Funciona (0.4.0) |
| Notas de texto e canvas | Escreva e desenhe no próprio Prometeu, sempre em Markdown, em `prometeu/notas/` | Funciona (0.3.5) |
| Pasta de entrada | Com o Prometeu aberto, documento novo em `prometeu/_entrada/` vira nota sozinho | Funciona (0.3.3); desligada por padrão |
| Mapa para agentes | Ferramenta MCP `mapa`: pastas, documentos centrais com caminho, entidades, tags e roteiro | Funciona (gate J, 0.3.1) |
| `prometeu integrar` | Detecta Obsidian, Claude, Hermes e Codex e instala as skills do Prometeu e do Obsidian | Funciona (gate J, 0.3.1) |
| Aplicativo do Windows | Instalador com Python próprio, a interface numa janela e atualização em um clique | Funciona (0.3.3); sem assinatura digital |
| Aplicativo do Linux | Pacote `.deb` com Python próprio, a interface numa janela e o comando `prometeu` | Funciona em contêineres do Ubuntu 22.04, do Ubuntu 24.04 e do Debian 12 (0.4.0); falta conferir num computador de verdade |
| Aplicativo do iPhone (`apps/ios`) | O motor e a interface dentro do iPhone, na pasta de notas que você escolher | Em teste; conferido só no simulador, ainda não lançado |
| Desktop (`apps/desktop`) | Interface Tauri para o `convert` | Alpha, testado em macOS arm64 |

## Documentação

- [ARCHITECTURE.md](ARCHITECTURE.md): fluxo, camadas e fronteira, com links para o design.
- [ROADMAP.md](ROADMAP.md): gates, tarefas e critérios de conclusão.
- [STATUS.md](STATUS.md): estado verificável, com evidência e limite de cada componente.
- [CHANGELOG.md](CHANGELOG.md): mudanças desde a 0.1.
- [SECURITY.md](SECURITY.md): fronteiras, invariantes, limitações e diferenças no Windows.
- [CONTRIBUTING.md](CONTRIBUTING.md): como contribuir.
- [docs/guia-de-manutencao.md](docs/guia-de-manutencao.md): guia de arquitetura e manutenção, por onde começar a manter o projeto.
- [docs/execution-status.md](docs/execution-status.md) e [docs/gates.md](docs/gates.md): evidências medidas de cada gate.
- [docs/design/grafo-mcp.md](docs/design/grafo-mcp.md): design aprovado do grafo e do MCP.
- [docs/design/arquitetura.md](docs/design/arquitetura.md): arquitetura dos gates G, H e I.
- [docs/design/ui-ux.md](docs/design/ui-ux.md): design aprovado da interface web.
- [docs/design/universo.md](docs/design/universo.md): design do Universo, do mapa e da integração (gate J).
- [docs/design/linux-janela.md](docs/design/linux-janela.md): motor da janela no Linux e o que foi conferido.
- [docs/design/msix.md](docs/design/msix.md): o que muda dentro do pacote da Microsoft Store, medido no CI.
- [apps/windows/README.md](apps/windows/README.md): aplicativo do Windows: instalar, atualizar e montar.
- [apps/linux/README.md](apps/linux/README.md): aplicativo do Linux: instalar, atualizar, remover e montar.
- [apps/ios/README.md](apps/ios/README.md): aplicativo do iPhone: instalar, limites e montar.
- [docs/plans/2026-12-14-gates-g-h-i.md](docs/plans/2026-12-14-gates-g-h-i.md): plano TDD dos gates G, H e I.
- [docs/architecture.md](docs/architecture.md): contratos do caminho `convert`.
- [docs/dependencies.md](docs/dependencies.md): dependências e decisões.
- [docs/release-readiness.md](docs/release-readiness.md): prontidão de release combinada.
- [docs/brand/README.md](docs/brand/README.md): identidade visual (arte-mestra, paleta, logotipo, herói e interface).

## Instalar pela linha de comando

Python 3.11 ou mais novo. Instalação a partir do clone, com as dependências fixadas.

Linux e macOS:

```sh
git clone https://github.com/resende-g/prometeu.git
cd prometeu
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -c constraints.txt -e '.[dev]'
prometeu --help
```

Windows (PowerShell), sem precisar ativar o venv:

```powershell
git clone https://github.com/resende-g/prometeu.git
cd prometeu
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -c constraints.txt -e ".[dev]"
.venv\Scripts\prometeu.exe --help
```

`py -3` usa o Python 3 mais novo instalado; `py -0` lista as versões, e `py -3.11` escolhe uma específica, se estiver instalada. Para ativar o venv e chamar só `python` e `prometeu`, libere scripts apenas na janela atual (o PowerShell bloqueia `Activate.ps1` com a política padrão):

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.venv\Scripts\Activate.ps1
prometeu --help
```

### Compilar a interface web

O clone não traz a interface compilada; sem ela, `prometeu graph serve` abre só um aviso. Com Node 22, na raiz do clone:

```sh
cd web/frontend
npm ci
npm run build:prod
```

O resultado vai para `src/prometeu/web/static`; não o inclua em commits. Os aplicativos do Windows e do Linux já vêm com ela.

## Usar

### Universo: o céu do seu conhecimento

`prometeu graph serve --vault ~/brain` (ou o aplicativo do Windows ou do Linux) abre o Universo: cada nota é uma estrela e as órbitas agrupam por tipo de nota ou por pasta do vault. O menu fica à esquerda no computador e embaixo no celular.

No menu:

- **Universo**: o céu das suas notas. No alto da tela ficam a busca, as vistas **Universo**, **Cérebro** (cada órbita ocupa um lobo) e **Árvore** (cada pasta é um galho e cada nota, uma folha), **Ajustes** (agrupamento, nomes, giro e passeio), **Filtrar** (os tipos de nota que aparecem) e **Criar nota**. Nos botões **+** e **−** do canto, o zoom; a roda do mouse também serve, e arrastar o fundo move.
- **Grafo detalhado**: o grafo em forma de **Rede** ou de **Árvore**, com busca e filtros.
- **Enviar documentos**: solte ali um ou vários PDF, EPUB, DOCX ou Markdown; cada um vira nota e aparece no cosmos. O Markdown não é convertido: entra em `prometeu/notas/` com o mesmo conteúdo (texto em UTF-8, até 4 MiB).
- **Acetes**: recebe as coletas do Acetes e cria uma nota para cada registro ([abaixo](#receber-do-acetes)).
- **Conectar com IA**: um clique registra o Prometeu no Claude Code, Claude Desktop, Codex ou Hermes; instala também as skills.
- **Configurações**: mudar de vault (no aplicativo), pasta de entrada, **Procurar atualizações** e, no aplicativo do Windows, **Atualizar agora** (as únicas idas à internet, só quando você clica), aparência, sobre e termos.

**Criar nota** abre uma **nota de texto** ou um **canvas** em `prometeu/notas/`, com tags, propriedades e ligações a outras notas (digite `[[`). Tudo é salvo em Markdown.

A **pasta de entrada** vem desligada. Com ela ligada e o Prometeu aberto, todo documento novo que você puser em `prometeu/_entrada/` vira nota sozinho. O que já estava na pasta fica como está, e o arquivo original não é alterado.

<p align="center">
  <img src="docs/brand/assets/readme-cerebro.jpg" alt="A mesma tela na vista Cérebro: as notas de exemplo brilham sobre um cérebro desenhado com pontos" width="100%">
</p>

### Receber do Acetes

O Acetes é um programa à parte, que coleta dados de sites. Com ele aberto no mesmo computador:

1. Abra **Acetes** no menu do Prometeu e clique em **Conectar ao Acetes**.
2. Clique em **Receber** na coleta que você quer, ou em **Receber todas**.

Cada registro vira uma nota Markdown em `prometeu/notas/Acetes/<bot>/`: campo curto é propriedade, texto longo é seção, endereço é link, e o texto do documento entra junto quando o Acetes já o converteu. Cada nota leva a tag `acetes/<bot>` e pode ser editada como qualquer outra.

Receber de novo cria só o que falta: nota que já existe não é reescrita. A única mudança que ele faz nela é pôr o texto do documento no lugar do aviso de que ainda não veio. Nota apagada volta na próxima vez que você receber a coleta. São até 10 mil notas por vez; para continuar, receba de novo.

Se o Acetes estiver em outro computador, baixe a coleta nele em JSON Lines e use **Escolher arquivo** (até 50 MiB). Nada passa pela internet.

Clique numa estrela para ver as ligações dela no painel lateral. **Ler nota** abre o leitor em tela cheia: a nota formatada como no arquivo (títulos, tabelas, tarefas, avisos, notas de rodapé e imagens do documento), com sumário, tags e propriedades. Os links entre notas abrem ali mesmo, com voltar e avançar; Esc volta ao cosmos. O leitor só lê: para editar, use o seu editor de notas.

`/` leva à busca; segure uma estrela com o mouse para movê-la e, ao soltar, ela volta. Design em [docs/design/universo.md](docs/design/universo.md).

### Ingerir documentos no vault

`prometeu ingest` lê PDF, EPUB e DOCX e publica uma nota Markdown por documento num vault (uma pasta de notas Markdown) já existente, com frontmatter de proveniência (hash, formato, origem) e âncoras `^p-...` por parágrafo. A leitura roda num worker supervisionado, sem rede.

```sh
prometeu ingest livro.epub relatorio.docx artigo.pdf --vault ~/brain
prometeu ingest pasta_com_documentos --vault ~/brain
```

Cada nota nova vai para a pasta do assunto, `prometeu/documentos/<assunto>/` (por exemplo `Locação` ou `Direito do consumidor`). O assunto é decidido sem IA, pelas normas que o documento cita e por palavras-chave de cada área. Documento sem assunto claro fica em `prometeu/documentos/`, e `--sem-assunto` desliga a organização. Você pode criar ou ampliar áreas em `.prometeu/assuntos.toml`:

```toml
[[assunto]]
nome = "Condomínio"
palavras = ["condomínio", "síndico", "assembleia"]
normas = ["lei-4591-1964"]
```

Para não montar as áreas do zero, peça um rascunho tirado do seu próprio vault. O comando lê só o índice (rode `prometeu index` antes) e propõe uma área para cada tag e cada pasta sua com duas ou mais notas, com as normas que elas citam em comum. Também aponta quais áreas embutidas aparecem no vault e quais normas citadas nenhuma área cobre:

```sh
prometeu assuntos sugerir --vault ~/brain
prometeu assuntos sugerir --vault ~/brain --escrever
```

Com `--escrever`, o rascunho vai também para `.prometeu/assuntos.sugeridos.toml`; revise e renomeie para `assuntos.toml` para usar. O `assuntos.toml` em uso nunca é alterado.

Uma nota que já existe fica onde está, mesmo que você a tenha movido de pasta. Para organizar as notas que já estavam soltas em `prometeu/documentos/`, veja o plano e depois aplique:

```sh
prometeu organizar --vault ~/brain
prometeu organizar --vault ~/brain --aplicar
```

Uma pasta é lida sem recursão. Reingerir o mesmo arquivo não muda nada. Nota cuja parte gerada foi editada à mão não é sobrescrita (`VAULT_NOTE_EDITED`); o texto abaixo da linha-sentinela e as chaves do frontmatter que você acrescentou são preservados. PDF digitalizado, EPUB com DRM e DOCX corrompido são recusados com código de erro.

Para substituir mesmo assim a parte gerada de uma nota editada à mão, use `--force`:

```sh
prometeu ingest livro.epub --vault ~/brain --force
```

A nota antiga é copiada antes, byte a byte, para `.prometeu/backup/` (aviso `VAULT_BACKUP_SAVED` com o caminho). O texto abaixo da linha-sentinela e as chaves de frontmatter suas continuam preservados. Nota sem sentinela ou sem frontmatter segue recusada, mesmo com `--force`.

No Windows, a supervisão usa Job Objects e o prazo é cooperativo entre etapas, com diferenças documentadas em [SECURITY.md](SECURITY.md).

### Indexar o grafo

`prometeu index` indexa as notas do vault em `.prometeu/indice.sqlite` e gera as notas de entidade. O vault precisa existir. Sem `--watch`, faz uma passada e termina. Com `--watch`, fica observando e reindexa o que mudar, a cada 2 segundos por padrão (`--intervalo` vai de 1 a 60); Ctrl+C para parar. `--rebuild` refaz o índice do zero, inclusive quando ele está corrompido.

```sh
prometeu index --vault ~/brain
prometeu index --vault ~/brain --watch --intervalo 5
```

### Conectar com IA (MCP)

`prometeu mcp serve` expõe o grafo do vault a um cliente de IA pelo Model Context Protocol, por stdio, sem rede. As ferramentas são somente leitura. A ingestão só existe com `--permitir-ingestao`. No aplicativo, basta **Conectar com IA**: um clique registra o Prometeu na IA escolhida, com cópia de segurança do arquivo de configuração antes. O que segue é a configuração à mão.

Para usar o servidor a partir do clone, instale o extra `[mcp]`:

```sh
python -m pip install -c constraints.txt -e '.[mcp]'
```

Em todos os exemplos abaixo, troque `<caminho-do-vault>` pelo caminho absoluto do seu vault. O servidor não envia nada pela rede; o cliente de IA que você configurar decide o que envia ao provedor dele.

#### Claude Code

Pela linha de comando, com a [documentação oficial do Claude Code](https://code.claude.com/docs/en/mcp):

```sh
claude mcp add --transport stdio prometeu -- prometeu mcp serve --vault <caminho-do-vault>
```

Para compartilhar a configuração com o time, use `--scope project`, que grava no `.mcp.json` do projeto.

#### Claude Desktop

Edite o arquivo `claude_desktop_config.json` (no Windows, `%APPDATA%\Claude\claude_desktop_config.json` ou, no pacote MSIX atual, `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude\claude_desktop_config.json`; no macOS, `~/Library/Application Support/Claude/claude_desktop_config.json`), conforme a [documentação oficial do MCP](https://modelcontextprotocol.io/docs/develop/connect-local-servers). No Windows, escreva as barras invertidas do caminho como `\\`. Reinicie o Claude Desktop depois de salvar.

```json
{
  "mcpServers": {
    "prometeu": {
      "command": "prometeu",
      "args": ["mcp", "serve", "--vault", "<caminho-do-vault>"]
    }
  }
}
```

Se o Claude Desktop não encontrar o comando `prometeu`, use o caminho completo do executável instalado no venv.

#### Codex

O Codex guarda a configuração de MCP em `~/.codex/config.toml`, conforme a [documentação oficial do Codex](https://developers.openai.com/codex/mcp). Também dá para registrar pela linha de comando: `codex mcp add prometeu -- prometeu mcp serve --vault <caminho-do-vault>`.

```toml
[mcp_servers.prometeu]
command = "prometeu"
args = ["mcp", "serve", "--vault", "<caminho-do-vault>"]
```

#### Hermes

Adicione o servidor em `~/.hermes/config.yaml`, conforme a [documentação oficial do Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp):

```yaml
mcp_servers:
  prometeu:
    command: "prometeu"
    args: ["mcp", "serve", "--vault", "<caminho-do-vault>"]
```

Depois, rode `hermes chat` e peça para usar as ferramentas do Prometeu.

#### Mapa: por onde o agente começa

A primeira ferramenta que o agente deve chamar é `mapa`: numa resposta só, ela diz em que pasta cada tipo de nota mora, quais documentos concentram as ligações (com o caminho do arquivo, pronto para abrir), as entidades e tags de topo e qual ferramenta usar em seguida. Em vez de listar pastas e abrir notas uma a uma, o agente parte do mapa direto para `buscar`, `vizinhanca` ou `ler_nota`.

### Integrar com o que já está na máquina

O Prometeu complementa o Obsidian e os agentes que você já usa. `prometeu integrar` mostra o que encontrou (Obsidian, Claude Code, Claude Desktop, Hermes, Codex e `~/.agents`), sem rede e sem executar nada, com o comando para ligar o MCP em cada um:

```sh
prometeu integrar --vault ~/brain
```

Com `--instalar-skills`, copia para os agentes encontrados a skill `prometeu` (como navegar o vault pelo `mapa`) e as skills do Obsidian incorporadas de [obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills) (`obsidian-markdown`, `obsidian-bases`, `json-canvas`, `obsidian-cli` e `defuddle`, licença MIT). Uma skill de mesmo nome que não tenha sido instalada pelo Prometeu é mantida. Este comando não edita a configuração MCP dos clientes; quem faz isso, no seu clique, é **Conectar com IA** na interface.

```sh
prometeu integrar --instalar-skills
```

### Converter PDF em EPUB

Conversão de PDF textual simples, em uma coluna, pelos modelos físico e semântico. Inspeção e extração em subprocessos supervisionados; parágrafos reflowable, continuidade conservadora entre páginas, headings H1/H2/H3, capítulos e sumário hierárquico. A limpeza remove margens recorrentes e paginação simples ou decorada sequenciada, desfaz hifenização ASCII corroborada e aplica NFC somente ao texto dos runs semânticos. O EPUB 3 passa por validação interna antes da publicação atômica.

```sh
prometeu convert tests/fixtures/sample.pdf
prometeu convert entrada.pdf -o saida.epub --title "Título" --language pt-BR
```

Saída existente é recusada por padrão. `--force` permite substituí-la depois da validação; entrada, seus hardlinks e destinos symlink são rejeitados. Em diretórios com escritores concorrentes, prefira saída distinta: `--force` não oferece comparação e troca atômica contra mudanças após a última verificação.

OCR, notas de rodapé, layouts multicoluna e imagens ficam fora do `convert`. Quando há sinais de notas, de colunas ou de tabelas no PDF, `convert` e `ingest` avisam e dizem em que páginas; também avisam quando o idioma declarado no PDF não parece ser o do texto. O MVP foi verificado com dados sintéticos em macOS e Linux, Python 3.11–3.13, EPUBCheck 5.3.0 e Kindle Previewer 4.0.0; as heurísticas são conservadoras e a validação interna aceita somente o perfil produzido pelo builder. EPUBCheck e Kindle continuam sendo verificações externas distintas. Evidências em [docs/execution-status.md](docs/execution-status.md) e [docs/gates.md](docs/gates.md).

### Desenvolvimento

Para começar a manter o projeto, leia o [guia de arquitetura e manutenção](docs/guia-de-manutencao.md). No ambiente inicial, intérpretes locais ficam em `.python/`.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -c constraints.txt -e '.[dev]'
python -m ruff check .
python -m ruff format --check .
python -m mypy src/prometeu
python -m pytest
python -m build
prometeu --help
prometeu convert --help
prometeu ingest --help
```

No Windows (PowerShell), com o venv criado como em [Instalar pela linha de comando](#instalar-pela-linha-de-comando):

```powershell
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy src/prometeu
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m build
.venv\Scripts\prometeu.exe convert --help
.venv\Scripts\prometeu.exe ingest --help
```

Consulte [contratos](docs/architecture.md), [dependências](docs/dependencies.md), [segurança](SECURITY.md) e [contribuição](CONTRIBUTING.md). Os documentos PDF preexistentes não são fixtures autorizadas para redistribuição.

### Desktop: prévia em desenvolvimento

Alpha em `apps/desktop`: seleção e inspeção nativas, edição de título, autor, idioma e identificador, conversão pelo pipeline real, destino seguro, resultado explícito e localização no Finder. Não persiste biblioteca. Frontend, bridges Python e fluxos nativos foram testados em macOS arm64. `Cargo.lock` está versionado; fechar durante inspeção ou conversão encerra somente os processos do aplicativo.

A CLI continua independente de Node, React e Rust. Consulte as [instruções do desktop](apps/desktop/README.md), a [arquitetura do frontend](docs/frontend/architecture.md) e o [handoff](docs/handoffs/frontend-desktop-handoff.md). O scorecard combinado está em [prontidão de release](docs/release-readiness.md).

## Segurança e dados

Não há conta, serviço remoto nem telemetria. A internet só é usada quando você clica em **Procurar atualizações**, que lê a lista de versões no GitHub, ou em **Atualizar agora**, que baixa de lá o instalador e confere o SHA-256. Nenhum dos dois envia dados seus. Documentos de entrada são tratados como hostis; o worker supervisionado não é sandbox, e os testes não provam ausência de vulnerabilidades. O repositório contém só código, documentação e fixtures sintéticas: não versione livros, documentos reais, notas do seu vault, índices nem logs com conteúdo.

Um cliente de IA que você ligar ao servidor MCP decide, por conta própria, o que envia ao provedor dele; o Prometeu não envia nada.

Leia [SECURITY.md](SECURITY.md) antes de usar com documentos sensíveis. Para relatar uma falha de segurança em particular, use [**Security → Report a vulnerability**](https://github.com/resende-g/prometeu/security/advisories/new) no repositório; não publique os detalhes numa issue.

## Identidade e autoria

A identidade visual parte de uma arte-mestra fornecida pelo mantenedor ([`docs/brand/fonte/prometeu-arte.png`](docs/brand/fonte/prometeu-arte.png)): um homem negro em gravura sobre uma chapa de aço escovado, com o cabelo em chamas cor de osso, uma chama vermelha e o logotipo **PRO / ME / TEU** em grafite escorrido. A paleta sai dela: preto, aço, osso e brasa. Regras em [docs/brand/README.md](docs/brand/README.md); o herói está em [docs/brand/CHARACTER_SPECIFICATION.md](docs/brand/CHARACTER_SPECIFICATION.md).

A capa, a marca e o diagrama são gerados por dois scripts, de forma determinística e sem rede: [`gerar_ativos_raster.py`](docs/brand/gerar_ativos_raster.py) monta a capa com a imagem do ícone e o nome, e recorta da arte o retrato e o logotipo (Pillow, que já vem com o pdfplumber), e [`gerar_svgs_readme.py`](docs/brand/gerar_svgs_readme.py) desenha o diagrama da arquitetura e a marca (só biblioteca padrão). As animações param com `prefers-reduced-motion`.

O ícone do aplicativo é um busto esculpido de um homem negro, em pedra preta, com black power branco e olhos vermelhos, de fundo transparente, gerado por IA sob direção do autor ([`docs/brand/assets/icone-fonte.webp`](docs/brand/assets/icone-fonte.webp)); os tamanhos saem de [`docs/brand/gerar_icones.py`](docs/brand/gerar_icones.py).

Para gerar de novo, na raiz:

```sh
python docs/brand/gerar_ativos_raster.py
python docs/brand/gerar_svgs_readme.py
python docs/brand/gerar_icones.py
```

## Licença

Copyright 2026 Gabriel Almeida Resende. O código e a documentação são distribuídos sob a [Apache License 2.0](LICENSE): uso livre, inclusive comercial, nos termos da licença.

A licença não concede direitos sobre o nome **Prometeu**, o logotipo, a marca da chama nem o herói como identificação do projeto (Apache-2.0, §6). A integração de componentes de terceiros exige verificar as licenças das versões efetivamente usadas ([docs/dependencies.md](docs/dependencies.md)).
