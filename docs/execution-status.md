# Prometeu — estado de execução

Data: 2026-09-11. Branch `codex/gate-e-mvp`; código verificado no commit
`2582b4de371de859d7ac41b106d7eb480304ea2d`.

## Estado final

**Gates A–E: 5/5. MVP: 100% do escopo definido.**

| Gate | Estado | Evidência principal |
| --- | --- | --- |
| A | Concluído | Bootstrap, contratos e build fixado |
| B | Concluído | Pipeline textual, validação interna e publicação atômica |
| C | Concluído | Continuidade, H1/H2/H3, capítulos, anchors e TOC |
| D | Concluído | Margens, paginação, deshifenização e NFC semântico |
| E | Concluído | Revisão independente e toda a matriz local/externa |

## Evidência final

| Verificação | Numerador/denominador ou contagem | Exit code | Resultado |
| --- | ---: | ---: | --- |
| macOS/Python 3.11.16 | 109/109 testes | 0 | Passou |
| macOS/Python 3.12.14 | 109/109 testes | 0 | Passou |
| macOS/Python 3.13.15 | 109/109 testes | 0 | Passou |
| Ruff 0.16.6 | 44 arquivos; 0 achados | 0 | Passou |
| mypy 2.3.1 | 21 arquivos; 0 erros | 0 | Passou |
| Build 1.6.0/setuptools 84.0.0 | wheel + sdist | 0 | Passou |
| Wheel limpo/Python 3.13.15 | import + 2/2 helps | 0 | Passou |
| Linux/Python 3.12.13 | 109/109 testes + ferramentas | 0 | Passou |
| EPUBCheck 5.3.0 | 0 erros; 0 warnings | 0 | Passou |
| Kindle Previewer 4.0.0 | 0 erros; 0 problemas de qualidade | 0 | Passou |
| GitHub Actions | 6/6 jobs | 0 | Passou |
| Revisão independente | 7/7 contraprovas finais | — | Zero bloqueantes |

O Linux foi executado em Alpine 3.23.5/aarch64, container somente leitura e sem
rede, com cgroup de 2 GiB, 2 CPUs e 256 processos. O Kindle abriu o KPF e confirmou
capítulos, ordem, TOC H1/H2/H3, Unicode, negrito, itálico e conteúdo limpo. O aviso
W14016 de capa ausente é não bloqueante; capas e imagens estão fora do MVP.

O workflow hospedado
[34642131348](https://github.com/resende-g/prometeu/actions/runs/34642131348)
executou em Ubuntu e macOS com Python 3.11, 3.12 e 3.13, sobre exatamente o SHA
`2582b4de371de859d7ac41b106d7eb480304ea2d`. Os seis jobs concluíram com
`success`.

Comandos, versões, hashes dos artefatos e limites observados estão detalhados em
[gates.md](gates.md).

## Escopo encerrado

O MVP converte PDF textual simples, de uma coluna, em EPUB 3 reflowable. OCR, notas
de rodapé, layouts multicoluna, imagens, IA, GUI e associação de notas permanecem
fora do escopo. A validação do EPUB sintético não generaliza para todo PDF
arbitrário, e o adapter não constitui sandbox.

## Estado Git

O commit de código verificado foi enviado a `origin/codex/gate-e-mvp`; esta
consolidação documental registra as evidências obtidas depois dele.
`docs/handoff-next-slice.md` continua não rastreado e intacto por descrever o
estado anterior a `2582b4d`.


---

# Gate F — ingestão (branch `feat/grafo-mcp`, versão 0.2.1)

Estado: **concluído** no código, nos testes locais e no CI hospedado (ubuntu, macos e
windows × Python 3.11–3.13). Falta só o smoke test manual das notas no Obsidian.

## Evidência medida (2026-12-13, versão 0.2.1)

| Verificação | Contagem | Resultado |
| --- | --- | --- |
| Windows 11 / Python 3.13.17 (`.venv`) | 1386 passam, 0 falhas, 30 pulados, 1 desmarcado | Passou |
| Windows 11 / Python 3.12 e 3.11 (venvs `uv`) | 1386 / 1385 passam, 0 falhas | Passou |
| Linux (WSL Ubuntu 26.04) / Python 3.14.4 | 1402 passam, 0 falhas, 15 pulados | Passou |
| ruff (`check` e `format --check`) e mypy `--strict`, Windows e Linux | 46 arquivos, 0 erros | Passou |
| GitHub Actions, `2610679` (run 49186730265) | 10 de 10 jobs verdes | Passou |
| GitHub Actions, `ee998d2` (run 49193455412) | 9 de 10; `windows-latest/3.12` falhou no pytest | Ver abaixo |
| Smoke test das notas no Obsidian | não executado | Pendente (verificação manual) |

O CI de `0f2daa8` (0.2.0) falhava nos três jobs de Python 3.11: o `zipfile` do 3.11
ignora o extra Unicode Path (0x7075) e a recusa de nome divergente dependia dele
(corrigido em `2610679`). A falha de `windows-latest/3.12` em `ee998d2` não se reproduziu
localmente (3.12 em 4 rodadas, inclusive com três suítes em paralelo) e o log do job
exige login; o run do commit de fechamento é a evidência final.

## Checklist de aceite

- [x] e2e com arquivos gerados (PDF, EPUB, DOCX) e recusas com código:
  `tests/integration/test_ingest_e2e.py`.
- [x] Idempotência por hash, publicação atômica e proteção da edição do usuário
  (`test_ingest.py`, `test_vault_publish.py`, `test_vault_publish_review.py`).
- [x] Supervisão no Windows antes dos leitores (F2/F3 antes de F9).
- [x] Versão 0.2.1, `prometeu ingest` (com `--force`) no README, `SECURITY.md` e guia.
- [x] Nenhum documento real no repositório.
- [x] `ruff`, `mypy` e `pytest` verdes nos três sistemas **no CI**.
- [ ] Notas abertas no Obsidian (headings e âncoras), verificação manual.

## 0.2.1 — o que mudou desde 0.2.0

- `fix(zip)` `2610679`: checagem própria do extra Unicode Path (CI verde no 3.11).
- `fix(vault)` `9010d7e`: achados da revisão independente da F13b (linha neutra após
  chave gerada travava a nota; chave entre aspas duplicava; salvar por rename durante a
  publicação perdia texto).
- `feat(ingestao)` `c6b9c91`: `prometeu ingest --force`, com backup antes.
- `feat(ingestao)` `90e2b22`: `paginas` no frontmatter dos PDFs.
- `build(deps)` `ee998d2`: pillow 13.0.0; cross-spawn, zod, minimatch (npm); cookie,
  url, serde_json, tokio (Cargo).

## Pendências

- ~~**Nota com CRLF ou BOM** ficava recusada para sempre.~~ **Resolvida** (decisão do
  Gabriel, 2026-12-13): a parte gerada é lida em LF e sem BOM (a seção do usuário fica
  byte a byte); ao reescrever, o original vai antes para `.prometeu/backup/`; sem
  atualização, o arquivo fica intocado
  (`tests/unit/test_vault_publish_newlines.py`).
- **Dependências sem correção:** `glib 0.18.5` (GHSA-wrw7-89jp-8q8g só se corrige na 0.20,
  que o Tauri com GTK3 não aceita) e crates sem manutenção (chrono, proc-macro-error,
  unic-*). Os alertas da `main` somem quando esta branch for integrada.
- **Windows:** o prazo é cooperativo e o `export` não é interrompível; a publicação sem
  `dir_fd` tem corrida de substituição do diretório declarada (ver `SECURITY.md`).
