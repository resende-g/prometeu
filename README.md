<p align="center">
  <img src="docs/brand/assets/prometeu-capa.jpg" alt="Prometeu: retrato de um homem negro em gravura sobre uma chapa de aço escovado, com o cabelo em chamas cor de osso rompendo a moldura e uma chama vermelha subindo do cigarro; ao lado, o logotipo PRO ME TEU em grafite cor de osso, com a tinta escorrendo" width="100%">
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

**O Prometeu é um motor local de conhecimento: lê documentos (PDF, EPUB e DOCX), publica cada um como nota Markdown com proveniência num vault do Obsidian e, a partir dessas notas, monta um grafo determinístico que liga normas, julgados, órgãos, obras, pessoas, links e tags citados. Tudo roda na sua máquina, sem rede, sem conta e sem telemetria. Também converte PDF textual em EPUB 3.**

O Prometeu é o submódulo `stomach/prometeu` do [d-BMO](https://github.com/resende-g/d-BMO/tree/main/stomach), onde alimenta o BMO Knowledge.

> [!NOTE]
> **Estado atual (2026-12-22):** versão **0.3.3**, com os gates A a J na `main`. O Prometeu converte PDF textual em EPUB (`prometeu convert`), ingere PDF, EPUB e DOCX no vault (`prometeu ingest`), indexa o **grafo** (`prometeu index`), serve o vault a clientes de IA por **MCP** somente leitura (`prometeu mcp serve`) e abre a **interface web** local, com o Universo e o grafo navegável, em `127.0.0.1` (`prometeu graph serve`). No Windows, há um [instalador](#aplicativo-para-windows). Detalhes em [STATUS.md](STATUS.md).

## Arquitetura

<p align="center">
  <img src="docs/brand/assets/readme-arquitetura.svg" alt="Arquitetura: PDF, EPUB e DOCX passam por um worker supervisionado sem rede, viram Markdown com proveniência no vault do Obsidian e alimentam um grafo determinístico em SQLite com FTS5, com regras de normas, julgados, órgãos, obras, pessoas, links, tags e URLs; um servidor MCP somente leitura e a interface web local consultam o grafo; tudo dentro da máquina do usuário" width="100%">
</p>

O Markdown é a fonte da verdade; o índice do grafo (`.prometeu/indice.sqlite`) é derivado dele e pode ser reconstruído. O grafo liga as obras, a doutrina, as normas e os julgados **citados** nos seus documentos; ele não traz o conteúdo dessas obras. Camadas, contratos e fronteiras em [ARCHITECTURE.md](ARCHITECTURE.md).

## Princípios

- **Local:** leitura, conversão e indexação acontecem na sua máquina; nenhum documento é enviado a lugar nenhum.
- **Sem rede em execução:** nenhum download, serviço remoto ou telemetria durante `convert` e `ingest`.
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
| Interface web | Tela Universo (céu de notas), grafo navegável e envio de documentos em `127.0.0.1` | Funciona (gates I e J) |
| Mapa para agentes | Ferramenta MCP `mapa`: pastas, documentos centrais com caminho, entidades, tags e roteiro | Funciona (gate J, 0.3.1) |
| `prometeu integrar` | Detecta Obsidian, Claude, Hermes e Codex e instala as skills do Prometeu e do Obsidian | Funciona (gate J, 0.3.1) |
| Aplicativo do Windows | Instalador com Python próprio e a interface numa janela | Funciona (gate J, 0.3.1); sem assinatura digital |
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
- [docs/plans/2026-12-14-gates-g-h-i.md](docs/plans/2026-12-14-gates-g-h-i.md): plano TDD dos gates G, H e I.
- [docs/architecture.md](docs/architecture.md): contratos do caminho `convert`.
- [docs/dependencies.md](docs/dependencies.md): dependências e decisões.
- [docs/release-readiness.md](docs/release-readiness.md): prontidão de release combinada.
- [docs/brand/README.md](docs/brand/README.md): identidade visual (arte-mestra, paleta, logotipo, herói e interface).

## Início

Python 3.11 ou mais novo. Instalação a partir do clone, com as dependências fixadas.

Linux e macOS:

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -c constraints.txt -e '.[dev]'
prometeu --help
```

Windows (PowerShell), sem precisar ativar o venv:

```powershell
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

### Aplicativo para Windows

O jeito mais simples de usar no Windows é o instalador `Prometeu-Setup-<versão>.exe`, anexado à [release mais recente](https://github.com/resende-g/prometeu/releases) a partir da 0.3.3, com o SHA-256 em `SHA256SUMS.txt`. Ele instala o Prometeu só para o seu usuário, com o ícone no Menu Iniciar, um Python próprio e a interface numa janela, sem terminal. Na primeira vez, pede a pasta do vault. As versões seguintes chegam por **Configurações → Procurar atualizações → Atualizar agora**, sem baixar instalador à mão. Detalhes em [apps/windows/README.md](apps/windows/README.md).

### Ingerir documentos no vault

`prometeu ingest` lê PDF, EPUB e DOCX e publica uma nota Markdown por documento num vault do Obsidian já existente, com frontmatter de proveniência (hash, formato, origem) e âncoras `^p-...` por parágrafo. A leitura roda num worker supervisionado, sem rede.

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

`prometeu mcp serve` expõe o grafo do vault a um cliente de IA pelo Model Context Protocol, por stdio, sem rede. As ferramentas são somente leitura. A ingestão só existe com `--permitir-ingestao`. Para usar o servidor, instale o extra `[mcp]`:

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

Edite o arquivo `claude_desktop_config.json` (no Windows, `%APPDATA%\Claude\claude_desktop_config.json`; no macOS, `~/Library/Application Support/Claude/claude_desktop_config.json`), conforme a [documentação oficial do MCP](https://modelcontextprotocol.io/docs/develop/connect-local-servers). No Windows, escreva as barras invertidas do caminho como `\\`. Reinicie o Claude Desktop depois de salvar.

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

Com `--instalar-skills`, copia para os agentes encontrados a skill `prometeu` (como navegar o vault pelo `mapa`) e as skills do Obsidian incorporadas de [obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills) (`obsidian-markdown`, `obsidian-bases`, `json-canvas`, `obsidian-cli` e `defuddle`, licença MIT). Uma skill de mesmo nome que não tenha sido instalada pelo Prometeu é mantida; a configuração MCP dos clientes nunca é editada.

```sh
prometeu integrar --instalar-skills
```

### Universo: o céu do seu conhecimento

`prometeu graph serve --vault ~/brain` (ou o aplicativo do Windows) abre o Universo: cada nota é uma estrela e as órbitas agrupam por tipo de nota ou por pasta do vault. A dock, no topo no computador e embaixo no celular, tem só ícones; passe o mouse para ver o nome:

- **Ver como cérebro / Ver como universo**: alterna as duas vistas do cosmos. No cérebro, cada órbita ocupa um lobo.
- **Ajustes do céu**: agrupamento, nomes, giro e passeio.
- **Filtrar notas**: os tipos de nota que aparecem no cosmos.
- **Grafo detalhado**: abre o grafo em outra tela.
- **Enviar** (o ícone em brasa): solte ali um ou vários PDF, EPUB ou DOCX; cada um vira nota e aparece no cosmos.
- **Pasta de entrada** (em Configurações, desligada por padrão): com a opção ligada e o Prometeu aberto, todo documento novo que você puser em `prometeu/_entrada/` vira nota sozinho. O que já estava na pasta fica como está, e o arquivo original não é alterado.
- **Conectar com IA**: um clique registra o Prometeu no Claude Code, Claude Desktop, Codex ou Hermes; instala também as skills.
- **Configurações**: pasta de entrada, **Procurar atualizações** e, no aplicativo do Windows, **Atualizar agora** (as únicas idas à internet, só quando você clica), aparência, sobre e termos.

`/` leva à busca; clique numa estrela para ver as ligações e ler a nota; segure uma estrela com o mouse para movê-la e, ao soltar, ela volta. Design em [docs/design/universo.md](docs/design/universo.md).

### Converter PDF em EPUB

Conversão de PDF textual simples, em uma coluna, pelos modelos físico e semântico. Inspeção e extração em subprocessos supervisionados; parágrafos reflowable, continuidade conservadora entre páginas, headings H1/H2/H3, capítulos e sumário hierárquico. A limpeza remove margens recorrentes e paginação simples ou decorada sequenciada, desfaz hifenização ASCII corroborada e aplica NFC somente ao texto dos runs semânticos. O EPUB 3 passa por validação interna antes da publicação atômica.

```sh
prometeu convert tests/fixtures/sample.pdf
prometeu convert entrada.pdf -o saida.epub --title "Título" --language pt-BR
```

Saída existente é recusada por padrão. `--force` permite substituí-la depois da validação; entrada, seus hardlinks e destinos symlink são rejeitados. Em diretórios com escritores concorrentes, prefira saída distinta: `--force` não oferece comparação e troca atômica contra mudanças após a última verificação.

OCR, notas de rodapé, layouts multicoluna e imagens ficam fora do `convert`. O MVP foi verificado com dados sintéticos em macOS e Linux, Python 3.11–3.13, EPUBCheck 5.3.0 e Kindle Previewer 4.0.0; as heurísticas são conservadoras e a validação interna aceita somente o perfil produzido pelo builder. EPUBCheck e Kindle continuam sendo verificações externas distintas. Evidências em [docs/execution-status.md](docs/execution-status.md) e [docs/gates.md](docs/gates.md).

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

No Windows (PowerShell), com o venv criado como em [Início](#início):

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

Não há conta, serviço remoto, telemetria nem download durante a conversão ou a ingestão. Documentos de entrada são tratados como hostis; o worker supervisionado não é sandbox, e os testes não provam ausência de vulnerabilidades. O repositório contém só código, documentação e fixtures sintéticas: não versione livros, documentos reais, notas do seu vault, índices nem logs com conteúdo.

Um cliente de IA que você ligar ao servidor MCP decide, por conta própria, o que envia ao provedor dele; o Prometeu não envia nada.

Leia [SECURITY.md](SECURITY.md) antes de usar com documentos sensíveis. Não há canal privado de reporte configurado: combine um canal com o mantenedor antes de divulgar uma vulnerabilidade.

## Identidade e autoria

A identidade visual parte de uma arte-mestra fornecida pelo mantenedor ([`docs/brand/fonte/prometeu-arte.png`](docs/brand/fonte/prometeu-arte.png)): um homem negro em gravura sobre uma chapa de aço escovado, com o cabelo em chamas cor de osso, uma chama vermelha e o logotipo **PRO / ME / TEU** em grafite escorrido. A paleta sai dela: preto, aço, osso e brasa. Regras em [docs/brand/README.md](docs/brand/README.md); o herói está em [docs/brand/CHARACTER_SPECIFICATION.md](docs/brand/CHARACTER_SPECIFICATION.md).

Os ativos são gerados por dois scripts, de forma determinística e sem rede: [`gerar_ativos_raster.py`](docs/brand/gerar_ativos_raster.py) recorta da arte a capa, o retrato, o logotipo e o ícone do desktop (Pillow, que já vem com o pdfplumber), e [`gerar_svgs_readme.py`](docs/brand/gerar_svgs_readme.py) desenha o diagrama da arquitetura e a marca (só biblioteca padrão). As animações param com `prefers-reduced-motion`. Para gerar de novo, na raiz:

O ícone do aplicativo é outra imagem fornecida pelo autor, um perfil de cabelo em dreads com fumaça vermelha sobre fundo preto ([`docs/brand/assets/icone-fonte.webp`](docs/brand/assets/icone-fonte.webp)); os tamanhos saem de [`docs/brand/gerar_icones.py`](docs/brand/gerar_icones.py).


```sh
python docs/brand/gerar_ativos_raster.py
python docs/brand/gerar_svgs_readme.py
```

## Licença

Copyright 2026 Gabriel Almeida Resende. O código e a documentação são distribuídos sob a [Apache License 2.0](LICENSE): uso livre, inclusive comercial, nos termos da licença.

A licença não concede direitos sobre o nome **Prometeu**, o logotipo, a marca da chama nem o herói como identificação do projeto (Apache-2.0, §6). A integração de componentes de terceiros exige verificar as licenças das versões efetivamente usadas ([docs/dependencies.md](docs/dependencies.md)).
