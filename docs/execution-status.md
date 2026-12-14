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

# Gate F — ingestão (branch `feat/grafo-mcp`, versão 0.2.0)

Estado: **código e testes locais concluídos; gate NÃO marcado como concluído** porque o
CI hospedado (ubuntu, macos e windows × 3.11–3.13) ainda não rodou: não houve push, e a
matriz não é evidência até ter rodado.

## Evidência medida (2026-12-13)

| Verificação | Contagem | Resultado |
| --- | --- | --- |
| Windows 11 / Python 3.13.17 (`.venv`) | 1351 passam, 0 falhas, 30 pulados, 1 desmarcado | Passou |
| Linux (WSL Ubuntu 26.04) / Python 3.14.4 | 1367 passam, 0 falhas, 15 pulados | Passou |
| ruff 0.16.6 (`check` e `format --check`), Windows e Linux | 106 arquivos, 0 achados | Passou |
| mypy 2.3.1 `--strict`, Windows e Linux | 46 arquivos, 0 erros | Passou |
| macOS | não medido (só CI) | Pendente |
| GitHub Actions (IDs dos jobs) | não executado | Pendente |
| Smoke test das notas no Obsidian | não executado | Pendente (verificação manual) |

Os pulados do Windows são os testes inerentemente POSIX (lista explícita no
`tests/conftest.py`) e os que exigem privilégio de symlink; os do Linux são os
específicos do Windows. O diff dos testes desde `main` só tem arquivos novos, exceto
`tests/conftest.py`.

## Checklist de aceite

- [x] e2e com arquivos gerados (PDF, EPUB, DOCX) e recusas com código:
  `tests/integration/test_ingest_e2e.py`.
- [x] Idempotência por hash, publicação atômica e proteção da edição do usuário
  (`test_ingest.py`, `test_vault_publish.py`).
- [x] Supervisão no Windows antes dos leitores (F2/F3 antes de F9).
- [x] Versão 0.2.0, `prometeu ingest` no README, `SECURITY.md` e guia atualizados.
- [x] Nenhum documento real no repositório.
- [ ] `ruff`, `mypy` e `pytest` verdes nos três sistemas **no CI**.
- [ ] Notas abertas no Obsidian (headings e âncoras), verificação manual.

## Pendências

- ~~**`prometeu ingest --force`.**~~ **Resolvida.** A CLI expõe `--force`: substitui a
  parte gerada de notas editadas à mão, salvando antes a nota antiga em
  `.prometeu/backup/` (aviso `VAULT_BACKUP_SAVED`). O plano (F14) previa não expô-lo;
  a decisão mudou, e a tarefa F14 não foi editada.
- **Alertas do Dependabot na `main` (6: 2 altos, 4 moderados).** Não foi possível ler os
  alertas (sem `gh`/rede nesta sessão); nada foi atualizado. Dependências que podem
  estar envolvidas, com a versão travada hoje:
  - Python (`requirements*.lock`, `constraints.txt`): `pillow==12.3.0`,
    `cryptography==50.0.1`, `pdfminer.six==20260107`, `pypdfium2==5.13.0`,
    `charset-normalizer==3.5.1`, `pdfplumber==0.11.10`, `setuptools==84.1.0` (build).
  - npm (`apps/desktop/package-lock.json`): `vite 8.3.5`, `vitest 5.0.5`, `postcss 8.5.31`,
    `nanoid 3.3.20`, `picomatch 4.0.7`, `brace-expansion 5.0.12`, `minimatch 10.2.6`,
    `flatted 3.4.4`.
  - Cargo (`apps/desktop/src-tauri/Cargo.lock`): `glib 0.18.5` (série 0.18 do GTK3, em
    geral a que recebe aviso), `tauri 2.11.5`, `tauri-utils 2.9.3`, `time 0.3.55`,
    `tokio 1.53.1`, `url 2.5.8`, `idna 1.1.0`, `bytes 1.12.1`.

  Abrir a aba de alertas do repositório para o mapeamento exato; a lista acima é de
  candidatas, não de alertas confirmados.
- **Windows:** o prazo é cooperativo e o `export` não é interrompível; a publicação sem
  `dir_fd` tem corrida de substituição do diretório declarada (ver `SECURITY.md`).
