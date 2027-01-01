# STATUS — Estado verificável do Prometeu

- **Data desta revisão:** 2026-12-24
- **Repositório:** `resende-g/prometeu`
- **Branch de referência:** `main` em `01ef57d` (merge do PR #45, versão 0.3.6)
- **Versão do pacote:** 0.3.6 (`pyproject.toml`). Última release publicada: [`v0.3.6`](https://github.com/resende-g/prometeu/releases/tag/v0.3.6), em 2026-12-24, com o instalador do Windows e o `SHA256SUMS.txt`
- **Estado geral:** gates A a J na `main`: conversão PDF → EPUB, ingestão PDF/EPUB/DOCX → Markdown, grafo, MCP, interface web com o Universo e aplicativo do Windows.
- **Limite desta revisão:** lê o repositório, o `git log` da `main` e o CI hospedado pelo GitHub, e reexecuta a suíte só no Linux. As contagens de cada gate estão em [`docs/execution-status.md`](docs/execution-status.md) e [`docs/gates.md`](docs/gates.md), que continuam sendo os registros detalhados.

## 1. Estado por componente

| Componente | Estado | Evidência e limite |
|---|---|---|
| `prometeu convert` (PDF textual → EPUB 3) | Funciona; MVP fechado | Gates A–E em 2026-09-11; tag `v0.1.0`. Só PDF textual simples, em uma coluna; sem OCR, notas de rodapé, multicoluna nem imagens ([gates.md](docs/gates.md)) |
| `prometeu ingest` (PDF, EPUB, DOCX → Markdown no vault) | Funciona; gate F fechado | Versão 0.2.1; `--force` com backup em `.prometeu/backup/`; testes e2e em `tests/integration/test_ingest_e2e.py` ([execution-status.md](docs/execution-status.md), seção do gate F) |
| Supervisão do worker | Funciona em Linux, macOS e Windows | Limites POSIX no Linux/macOS; Job Objects no Windows, com prazo cooperativo entre etapas e diferenças descritas em [SECURITY.md](SECURITY.md) |
| Notas no Obsidian | Conferido pelo mantenedor | Verificação manual no vault dele, informada em 2026-12-22; sem registro item a item |
| Grafo: parser, corpus, regras, store SQLite + FTS5, indexador incremental, consultas e notas de entidade (tarefas G0–G12) | Concluído (gate G) | Na `main` desde o PR #18; nenhum `xfail` do gate G em `tests/security` |
| Comando `prometeu index` (`--watch`, `--rebuild`) e fechamento E2E (tarefas G13 e G14) | Concluído (gate G) | E2e em `tests/integration/test_grafo_e2e.py` |
| Servidor MCP somente leitura | Concluído (gate H) | `prometeu mcp serve`; 8 ferramentas de leitura e `ingerir` opcional; cliente real do SDK no teste; job `mcp` no CI ([execution-status.md](docs/execution-status.md), seção do gate H) |
| Interface web local | Concluída (gates I e J) | `prometeu graph serve` em `127.0.0.1` com token; Universo e Cérebro, grafo e envio de vários arquivos; menu lateral com nomes (barra embaixo no celular) e páginas conferidos num navegador no Linux, de 320 a 1.360 px, ainda não no aplicativo do Windows nem no iPhone; zero `xfail` de segurança; job `web` no CI |
| Leitor de notas em tela cheia | Funciona, desde a 0.3.4 | `GET /api/nota/<id>` e `LeitorNota.tsx`; testes em `test_seg_web_nota.py`, `LeitorNota.test.tsx` e `PainelMarkdown.test.tsx`; conferido num navegador no Linux (computador e celular), ainda não no aplicativo do Windows. Fórmulas matemáticas aparecem como texto |
| Notas de texto e canvas (Criar nota) | Funciona, desde a 0.3.5 | `web/editor.py`, `vault/escritas.py`, `src/editor/` e `src/desenho/`; testes em `test_web_editor.py`, `test_vault_escritas.py`, `markdown.test.ts`, `cena.test.ts` e `FolhaEditor.test.tsx`; conferido num navegador no Linux (computador e celular), ainda não no aplicativo do Windows. O canvas não importa imagens |
| Receber as coletas do Acetes | Funciona; ainda não lançado | `application/acetes.py`, `application/acetes_notas.py`, `web/acetes.py` e `pages/Acetes.tsx`; testes em `test_acetes.py`, `test_acetes_notas.py`, `test_web_acetes.py`, `test_seg_web_acetes.py`, `Acetes.test.tsx` e `e2e/acetes.spec.ts`. Em 2027-01-01, no Linux, recebeu uma coleta do painel do Acetes 0.0.11 de verdade, com site fictício: conectar, receber, receber de novo sem repetir e ler o arquivo exportado. Falta conferir no aplicativo do Windows |
| Vista Árvore, zoom por botões e aviso de carregando | Funciona, desde a 0.3.5 | `universo/arvore.ts`, `universo/camera.ts`, `IndicadorAtividade.tsx`, com testes; conferido num navegador no Linux |
| Grafo detalhado em forma de árvore | Funciona no navegador, desde a 0.3.6 | `web/frontend/src/grafo/arvore.ts` e `components/Grafo.tsx`; testes em `arvore.test.ts` e `e2e/grafo_arvore.spec.ts` |
| Mudar de vault e processos sem janela de terminal | Testado só com substitutos; lançado na 0.3.5 | `app.py` e `application/processo.py`; `test_app.py` e `test_processo_sem_janela.py`. Falta conferir no aplicativo do Windows, onde os dois aparecem |
| Leitura automática de `prometeu/_entrada/` | Funciona; desligada por padrão | Opção em Configurações; testes em `test_web_entrada_automatica*.py` e `test_seg_web_entrada_automatica.py`; conferida num navegador no Linux, ainda não no aplicativo do Windows |
| Aplicativo do Windows | Funciona | Instalador montado pelo workflow `app-windows`; instalado e testado pelo mantenedor (informado em 2026-12-22); sem assinatura digital |
| Atualizar agora (aplicativo do Windows) | Testado no CI e com o download da `v0.3.3`; falta o percurso completo | O `app-windows` instala, atualiza por cima com o aplicativo aberto e confere que ele volta (run [50969329837](https://github.com/resende-g/prometeu/actions/runs/50969329837)). O código do botão baixou o instalador da `v0.3.3` e conferiu o SHA-256 (no Linux, em 2026-12-22). O clique completo, do download à reabertura, só se confirma na versão seguinte |
| Aplicativo do Linux (`.deb`) | Testado no CI, em contêineres; ainda não publicado | GTK 3 e WebKitGTK 4.1 no Ubuntu 22.04, no 24.04 e no Debian 12, em X11 e Wayland ([linux-janela.md](docs/design/linux-janela.md)). O workflow `app-linux` monta o pacote, instala, lê um PDF, responde ao MCP, abre pelo atalho do menu e remove sem tocar nas notas (run [51639532561](https://github.com/resende-g/prometeu/actions/runs/51639532561)). Falta conferir numa máquina real, inclusive com placa NVIDIA |
| Aplicativo do iPhone (`apps/ios`) | Em teste; ainda não lançado | `movel.py`, com `test_movel.py` e `test_vault_sem_hardlink.py`; testes do aplicativo num simulador de iPhone 16e pelo workflow `app-ios`. Falta conferir num iPhone: o simulador não aplica a restrição de acesso à pasta escolhida nem usa o iCloud Drive |
| Desktop (`apps/desktop`) | Alpha experimental | Tauri + React; testado em macOS arm64; só o caminho `convert` ([apps/desktop/README.md](apps/desktop/README.md)) |
| CI hospedado | No PR #45 passou tudo, menos o `macos-latest` com Python 3.13, que não rodou por falta de máquina | Runs [51485157741](https://github.com/resende-g/prometeu/actions/runs/51485157741) (`release` na `main` em `01ef57d`, verde) e [51485158794](https://github.com/resende-g/prometeu/actions/runs/51485158794) (`checks` do mesmo commit, com jobs de macOS ainda na fila em 2026-12-24, 01:53 UTC). O último run inteiro verde de `checks` registrado aqui é o de `97f5768` ([51028755330](https://github.com/resende-g/prometeu/actions/runs/51028755330)) |
| Identidade visual | Aplicada | [`docs/brand/`](docs/brand/README.md); arte-mestra fornecida pelo mantenedor; ícone (busto) gerado por IA sob direção dele |
| Licença | Definida | Apache-2.0; nome, logotipo, marca e herói fora da concessão (§6) |
| Site (`site/`) | No ar | Workflow `site`; conferido no Chromium em 1360, 768, 390 e 320 px antes de publicar e em 1360, 390 e 320 px já em <https://resende-g.github.io/prometeu/>. Exige o GitHub Pages com Source em GitHub Actions |

## 2. Falhas conhecidas

- **Causa do teste intermitente no Windows (2026-12-21, gate J):** o log do run do PR #25 mostrou o teste `test_concurrent_ingestions_of_the_same_document_never_corrupt_the_note` em `windows-latest / 3.12` com `PermissionError` ao abrir a nota no instante em que outra publicação a trocava (exclusão pendente do Windows). A abertura passou a recuar e tentar de novo, como a troca já fazia, e a virar `VAULT_NOTE_LOCKED` se o arquivo continuar preso (teste `test_windows_read_during_a_concurrent_replace_retries_then_locks`). A falha antiga descrita abaixo provavelmente é a mesma; só o CI hospedado confirma.
- **Teste intermitente no Windows:** o CI do merge do PR #11 (`e736dbb`, run [49201890299](https://github.com/resende-g/prometeu/actions/runs/49201890299)) falhou em `windows-latest / 3.12`; a mesma falha já tinha aparecido em `ee998d2` e não se reproduziu localmente ([execution-status.md](docs/execution-status.md), gate F). Depois dele, o run do merge do PR #12 (`731f8e8`) terminou com um job cancelado (`macos-latest / 3.11`), sem falha de teste, e os runs de `b99d3ce` e `7cab23e` passaram inteiros. No run do merge do PR #15 (`d7342ca`, [49606177445](https://github.com/resende-g/prometeu/actions/runs/49606177445)), conferido em 2026-12-15, os oito jobs de Python concluídos passaram, o job do desktop terminou cancelado e `macos-latest / 3.13` ainda não tinha terminado; o run seguinte (`917544d`) cobre o mesmo código e passou inteiro.
- **Dependências sem correção** no desktop (`glib 0.18.5` e crates sem manutenção), registradas no execution-status.
- **Windows:** prazo cooperativo, `export` não interrompível e corrida de substituição de diretório declarada ([SECURITY.md](SECURITY.md)).

## 3. O que este documento não afirma

- Que o MCP e a interface web funcionem em outros ambientes: o CI cobre Linux, Windows e macOS, e a conferência manual foi feita só no Windows do mantenedor. A conexão real com cada cliente de IA não tem registro.
- Que o grafo extraia corretamente o conteúdo das obras citadas: ele liga obras, doutrina, normas e julgados **citados** nos documentos, não o conteúdo deles.
- Que os testes provem ausência de vulnerabilidades ([SECURITY.md](SECURITY.md)).
