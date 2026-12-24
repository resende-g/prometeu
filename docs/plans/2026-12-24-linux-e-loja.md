# Prometeu — Plano: aplicativo para Linux (0.4.0) e versão para a Microsoft Store

Data: 2026-12-24. Status: **proposta**, aguardando o ok do mantenedor. Nada foi implementado.
Base: `main` em `d607508` (versão 0.3.6).
Alvos desta fase: Windows e Linux. iPhone, Android e macOS ficam fora, e `apps/ios` não é tocado.
Referências: [`STATUS.md`](../../STATUS.md), [`SECURITY.md`](../../SECURITY.md),
[`apps/windows/README.md`](../../apps/windows/README.md), [`docs/brand/`](../brand/README.md).

---

## 0. O que foi conferido antes de planejar

### 0.1 Ponto de partida

| Afirmação | Situação em `d607508` |
|---|---|
| O aplicativo do Windows é Python 3.13 embutido + pywebview 6.2.1, com Inno Setup sem assinatura | Vale |
| `app.py` já usa `XDG_CONFIG_HOME` no Linux | Vale |
| Não há empacotamento nem lock do pywebview para Linux | Vale |
| `pasta_da_instalacao()` só devolve uma pasta com `unins000.exe` | Vale; no Linux ela sai antes, com `None` |

### 0.2 O que muda o plano

1. **Fechar a janela não encerra uma leitura em andamento.** `ServidorWeb.parar()` desliga a
   escuta e a pasta de entrada, mas o processo filho da leitura (`python -m prometeu.web.upload`) e
   o worker dele não são guardados por ninguém. Reproduzido no Linux com um PDF sintético de 300
   páginas: o servidor parou, o programa saiu, os dois processos seguiram por mais de 15 s e a nota
   foi gravada no vault depois. O código é o mesmo no Windows. Corrigido em L1.2.
2. **O pywebview escolhe o motor pelo ambiente.** Com `KDE_FULL_SESSION` definida ele tenta Qt
   primeiro; `PYWEBVIEW_GUI` também muda a escolha. O aplicativo precisa fixar o motor (L1.1).
3. **O PyGObject não tem pacote pronto no PyPI, só código-fonte.** Um Python próprio não usa o
   `python3-gi` da distribuição, que é compilado para o Python dela. O pacote tem de compilar o
   PyGObject. A versão 3.50.0, que o pywebview 6.2.1 fixa, usa a `libgirepository-1.0`. As atuais
   (3.58.2) exigem GLib 2.80, que o Ubuntu 22.04 e o Debian 12 não têm.
4. **"Procurar atualizações" já abre a página da release fora do instalador do Windows.** O PRO-11
   fica menor: falta dizer como instalar o `.deb` e provar que nada mais acontece.
5. **O `checks` da `main` está vermelho por falta de máquina, não por erro.** No run
   [51500201050](https://github.com/resende-g/prometeu/actions/runs/51500201050), só o job
   `macos-latest / 3.11` não passou: foi cancelado depois de 15 min na fila, sem máquina. Os PRs desta
   fase podem mostrar o mesmo.

### 0.3 Teste de viabilidade do pacote (descartável, fora do repositório, em contêineres)

Python 3.13.18 do `python-build-standalone` (`20261215`) com o PyGObject 3.50.0 e o pycairo 1.29.2
compilados no Ubuntu 22.04. A mesma pasta foi copiada para contêineres limpos:

| Sistema | WebKitGTK 4.1 da distribuição | `import webview.platforms.gtk` |
|---|---|---|
| Ubuntu 22.04.5 | 2.50.4 | passou |
| Ubuntu 24.04.5 | 2.52.6 | passou |
| Debian 12 | 2.50.6 | passou |

Isso prova só que o módulo carrega. Nenhuma janela foi aberta; esse é o trabalho de L1.

### 0.4 Linha de base da suíte

Linux (contêiner, Ubuntu 24.04, Python 3.13), em `d607508`, só `pytest`: `tests/unit` e
`tests/support`, 2595 passam e 16 pulados; `tests/integration`, 350 passam; `tests/security`, 466
passam e 5 pulados.

---

## 1. Regras de execução

| Item | Regra |
|---|---|
| **Um PR por item** | Sete PRs na etapa 1, na ordem da seção 2. Cada tarefa é um commit, com caminhos explícitos no `git add`. PR em rascunho até a verificação terminar. |
| **TDD** | O teste vem primeiro e falha pelo motivo certo. Quando um teste só guarda algo que já vale, o plano diz "guarda". |
| **Testes existentes** | Não são editados. Se um só passar alterado, paro e pergunto. Testes novos em arquivos novos. |
| **Antes de cada entrega** | `ruff check .`, `ruff format --check .`, `mypy src/prometeu`, `pytest` e `python -m build`. Se o front mudar, também `npm run lint`, `typecheck`, `test` e `build` em `web/frontend`; se o site mudar, os de `site/`. |
| **Segurança** | Servidor só em `127.0.0.1`, com token. Nenhum teste de segurança pulado ou afrouxado. Nenhuma ida nova à internet. |
| **CI** | Ações fixadas por SHA, imagens de contêiner fixadas por digest, `permissions: contents: read`. |
| **Evidência** | Cada resultado diz onde rodou: CI, contêiner ou máquina real. "Funciona" só com o lugar ao lado. |
| **Textos de apresentação** | Falam em notas Markdown e pasta de notas. Só afirmam o que está no `STATUS.md`. |
| **Fora do meu alcance** | Merge, tag, release e envio à loja são do mantenedor. |

### Dependências novas, para aprovar

| Pacote | Licença | Tamanho | Vai no `.deb`? | Motivo |
|---|---|---|---|---|
| CPython 3.13.18 (`python-build-standalone`, `20261215`) | PSF-2.0 e as das bibliotecas embutidas | 31,6 MB baixado, 98 MB aberto, antes de cortar Tk, IDLE e cabeçalhos | Sim | Python próprio; o Ubuntu 22.04 traz o 3.10. SHA-256 `ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7` |
| PyGObject 3.50.0 | LGPL-2.1 ou posterior | 1,1 MB (fonte) | Sim, compilado | Ponte entre Python e GTK/WebKitGTK; versão fixada pelo pywebview |
| pycairo 1.29.2 | LGPL-2.1 ou MPL-1.1 | 0,7 MB (fonte) | Sim, compilado | Exigido pelo PyGObject |
| pywebview 6.2.1, bottle 0.13.5, proxy-tools 0.1.0 | BSD-3, MIT, MIT | 0,6 MB | Sim | Os mesmos do Windows |
| meson-python, meson, ninja e o que eles pedem | Conferir em L2, uma a uma | Conferir em L2 | Não | Só compilam o PyGObject e o pycairo |

GTK, WebKitGTK, GLib e cairo vêm da distribuição, por `Depends`, e recebem as correções de segurança
dela. O PySide6 (LGPL-3; 144 MB em pacotes comprimidos) é instalado só no ambiente descartável de
L1.1, para a comparação. Se o Qt vencer, paro e peço um ok próprio para ele.

---

## 2. Etapa 1 — Linux (0.4.0)

```text
L1 janela (PRO-4, PRO-5)
 └─▶ L2 dependências (PRO-6)
      └─▶ L3 pacote e menu (PRO-7, PRO-8)
           └─▶ L4 CI (PRO-9)
                └─▶ L5 release (PRO-10)
                     └─▶ L6 atualizações (PRO-11)
                          └─▶ L7 documentação e versão 0.4.0 (PRO-13)
```

### L1 — Janela no Linux (PR 1; PRO-4 e PRO-5)

#### L1.1 — Comparar os motores e fixar a escolha

| Item | Detalhe |
|---|---|
| **Arquivos** | Novos: `docs/design/linux-janela.md`, `apps/linux/testar_janela.py`, `tests/unit/test_app_linux.py`. Muda: `src/prometeu/app.py` |
| **Teste que falha primeiro** | `test_app_linux.py::test_no_linux_o_motor_e_fixo`: com `sys.platform == "linux"` e `KDE_FULL_SESSION` definida, `webview.start` recebe o motor escolhido em `gui`. Falha hoje porque `gui` não é passado |
| **Outros testes** | `::test_no_windows_nada_muda_na_abertura` (guarda); `::test_sem_o_motor_explica_o_que_instalar_e_sai_com_1` (falha hoje: a exceção do pywebview sobe sem tratamento) |
| **Como comparar** | `testar_janela.py` abre o `prometeu.app` real com um vault sintético, sem gancho no produto: guarda a janela criada por `webview.create_window` e a consulta por `run_js`. O `evaluate_js` usa `eval`, que a CSP (`default-src 'self'`) não libera, e ela não será afrouxada |
| **O que medir, em GTK e em Qt** | Universo e grafo com contexto WebGL e sem erro; desfoque dos painéis por captura de tela; seletor de pasta; troca de vault; fechamento. X11 com Xvfb e Wayland com `weston` sem tela, nas três distribuições; tamanho e licença |
| **Critério de aceite** | `linux-janela.md` traz a tabela com data, versões e lugar de cada teste, a escolha e o motivo. Hipótese de partida: **GTK/WebKitGTK 4.1**, pelo tamanho, pela licença e pelas atualizações da distribuição. Risco a medir no Qt: o Ubuntu 24.04 restringe por AppArmor o isolamento de processos que o Chromium usa |
| **Limite declarado** | O contêiner não tem placa de vídeo: o WebGL roda por software, e fluidez, NVIDIA, GNOME e KDE reais só se conferem numa máquina. Se a tela ficar em branco com NVIDIA, investigar o renderizador DMABUF antes de trocar de motor; `WEBKIT_DISABLE_DMABUF_RENDERER=1` não entra por padrão sem evidência |
| **Não fazer** | Rodar a janela como administrador; desligar o isolamento do navegador para o teste passar |
| **Quando parar** | Se nenhum dos dois motores atender |

#### L1.2 — Fechar a janela encerra tudo

| Item | Detalhe |
|---|---|
| **Arquivos** | Novo: `tests/integration/test_web_encerramento.py`. Mudam: `src/prometeu/web/upload.py`, `src/prometeu/web/server.py` e, se preciso, `entrada_automatica.py` |
| **Teste que falha primeiro** | `test_web_encerramento.py::test_parar_encerra_a_leitura_em_andamento`: com um PDF sintético grande sendo lido, `ServidorWeb.parar()` termina o filho e o worker em até 5 s, e nenhuma nota aparece depois. Falha hoje, como em 0.2 |
| **Outros testes** | `::test_a_leitura_pela_pasta_de_entrada_tambem_para`; `::test_o_documento_interrompido_continua_em_entrada_e_pode_ser_lido_de_novo`; `::test_nao_encerra_processo_alheio` |
| **Critério de aceite** | O servidor guarda o processo da leitura que abriu e encerra só ele e o worker dele: grupo próprio de processos no Linux e no macOS; no Windows, o Job Object do worker fecha com o pai. A publicação já é atômica, então a nota ou existe inteira ou não existe |
| **Não fazer** | Procurar processos por nome; mudar os limites do worker; encerrar a leitura durante "Atualizar agora", que já espera a leitura acabar |

**Verificação do PR 1:** suíte completa; `testar_janela.py` nas três distribuições, em X11 e Wayland, no
contêiner. O CI cobre L1.2 também no Windows e no macOS.

### L2 — Dependências travadas (PR 2; PRO-6)

| Item | Detalhe |
|---|---|
| **Arquivos** | Novos: `apps/linux/requirements-app.lock`, `apps/linux/requirements-montagem.lock` (só para compilar), `tests/unit/test_linux_dependencias.py`. Muda: `docs/dependencies.md` |
| **Teste que falha primeiro** | `test_linux_dependencias.py::test_todo_pacote_do_lock_tem_versao_e_hash` (o arquivo não existe) |
| **Outros testes** | `::test_pywebview_e_o_mesmo_nos_dois_sistemas`; `::test_ferramentas_de_montagem_nao_entram_no_lock_do_aplicativo`; `::test_pywebview_fora_do_pyproject` (guarda) |
| **Critério de aceite** | Instala com `--require-hashes --no-deps`. O PyGObject e o pycairo compilam com `--no-build-isolation` e as ferramentas do segundo lock: com o isolamento padrão, o pip baixaria ferramentas sem versão nem hash fixados |
| **Verificação** | Compilar no contêiner do Ubuntu 22.04 e importar nas três distribuições, como em 0.3 |

### L3 — Pacote `.deb` e menu (PR 3; PRO-7 e PRO-8)

#### L3.1 — `montar.sh`

| Item | Detalhe |
|---|---|
| **Arquivos** | Novos: `apps/linux/montar.sh`, `apps/linux/prometeu` (comando), `apps/linux/debian/control` e `copyright`, `apps/linux/testar_pacote.sh`, `tests/unit/test_linux_pacote.py` |
| **Teste que falha primeiro** | `test_linux_pacote.py::test_python_vem_de_fonte_fixada_com_sha256` (não há `montar.sh`) |
| **Outros testes** | `::test_control_pede_webkitgtk_4_1_e_certificados`; `::test_o_pacote_nao_tem_scripts_que_rodam_como_administrador`; `::test_o_comando_ignora_pythonpath_e_a_pasta_atual` |
| **Passos** | 1. interface web; 2. wheel; 3. no contêiner `ubuntu:22.04`: baixar o Python, conferir o SHA-256, instalar `requirements.lock`, `requirements-mcp.lock`, `requirements-app.lock` e o wheel; 4. cortar o que não é usado e compilar os `.pyc`, porque `/opt` é só leitura para o usuário; 5. conferir as importações; 6. `dpkg-deb`. Saída: `build/linux/prometeu_<versão>_amd64.deb` |
| **Estrutura** | `/opt/prometeu` (Python e aplicativo), `/usr/bin/prometeu`, `/usr/share/applications`, `/usr/share/icons/hicolor`, `/usr/share/metainfo`, `/usr/share/doc/prometeu/copyright` com as licenças de terceiros |
| **Critério de aceite** | Em contêiner limpo de cada distribuição, `testar_pacote.sh` instala com `apt install ./…deb`, roda `prometeu --help`, lê um PDF sintético, abre e fecha a janela, faz o `prometeu mcp serve` responder e desinstala. Depois de remover e de `apt purge`: vault e `~/.config/prometeu/app.json` com os mesmos bytes e nada em `/opt/prometeu` |
| **MCP** | O comando registrado por "Conectar com IA" é `/opt/prometeu/python/bin/python3 -m prometeu …`, caminho que não muda entre versões. O `testar_pacote.sh` confere |
| **Certificados** | O Python próprio lê os certificados em `/etc/ssl/certs`. Sem `ca-certificates`, "Procurar atualizações" falharia; por isso está em `Depends` |
| **Não fazer** | Repositório apt, serviço em segundo plano, `postinst` que mexa na pasta de alguém |

#### L3.2 — Integração com o menu

| Item | Detalhe |
|---|---|
| **Arquivos** | Novos: `apps/linux/io.github.resende_g.Prometeu.desktop` e `.metainfo.xml`, `tests/unit/test_linux_menu.py`. Mudam: `docs/brand/gerar_icones.py` (opção `--linux <pasta>`, como a `--assistente`) e `app.py` |
| **Teste que falha primeiro** | `test_linux_menu.py::test_atalho_metainfo_e_janela_usam_o_mesmo_identificador` |
| **Outros testes** | `::test_o_atalho_so_aponta_para_o_que_o_pacote_instala`; `::test_icones_saem_da_arte_da_marca_com_fundo_transparente` |
| **Critério de aceite** | `desktop-file-validate` e `appstreamcli validate --no-net` sem erro. "Trocar o vault" é uma ação do mesmo atalho, com o `--escolher-vault` que já existe. A janela informa ao sistema o identificador do atalho, senão a barra de tarefas mostra um ícone genérico |
| **Não fazer** | Ícone, cor ou logotipo novo: só tamanhos do busto atual |

### L4 — CI (PR 4; PRO-9)

| Item | Detalhe |
|---|---|
| **Arquivos** | Novos: `.github/workflows/app-linux.yml`, `tests/unit/test_linux_ci.py` |
| **Teste que falha primeiro** | `test_linux_ci.py::test_instala_nas_tres_distribuicoes_com_imagem_fixada` (o workflow não existe) |
| **Outros testes** | `::test_so_le_o_repositorio_e_pode_ser_chamado_pela_release`; `test_actions_do_ci_fixadas_por_sha`, que já existe, cobre o arquivo novo |
| **Desenho** | Job `montar`: `montar.sh`, que compila dentro do `ubuntu:22.04`; validação do atalho e do metainfo; artefato `Prometeu-Linux`. Job `instalar`, em matriz de `ubuntu:22.04`, `ubuntu:24.04` e `debian:12`: `testar_pacote.sh` com usuário comum e `xvfb`. Gatilhos como os do `app-windows`: à mão, por chamada e por caminhos |
| **Critério de aceite** | Run verde no GitHub, com o link no `STATUS.md`. O teste espera o aplicativo responder no endereço local e, ao fechar, confere que a porta e os processos sumiram |
| **Wayland** | Entra na matriz só se for estável em L1; senão fica registrado como conferência de contêiner |

### L5 — Release (PR 5; PRO-10)

| Item | Detalhe |
|---|---|
| **Arquivos** | Novo: `tests/unit/test_release_linux.py`. Muda: `.github/workflows/release.yml` |
| **Teste que falha primeiro** | `test_release_linux.py::test_publicar_espera_os_dois_pacotes` |
| **Outros testes** | `::test_o_mesmo_sha256sums_lista_os_dois_arquivos`; `::test_o_atualizador_do_windows_acha_a_soma_dele_entre_duas` (guarda: quem está na 0.3.6 precisa conseguir atualizar) |
| **Critério de aceite** | `publicar` depende de `conferir`, `instalador` e do job do Linux. `contents: write` continua só em `publicar`. O trecho que baixa e soma os arquivos é exercitado com arquivos de mentira |
| **Limite declarado** | O workflow inteiro só roda quando o mantenedor publicar |

### L6 — Atualizações no Linux (PR 6; PRO-11)

| Item | Detalhe |
|---|---|
| **Arquivos** | Novos: `tests/security/test_seg_web_atualizar_linux.py`, `web/frontend/src/components/paineis/SecaoAtualizacoes.linux.test.tsx`. Mudam: `application/atualizar.py`, `web/integracoes.py`, `SecaoAtualizacoes.tsx`, `SecaoVault.tsx` |
| **Teste que falha primeiro** | `test_seg_web_atualizar_linux.py::test_no_deb_a_resposta_diz_como_atualizar_e_nada_e_baixado` (a resposta ainda não diz de que pacote se trata) |
| **Outros testes** | No front: "no pacote do Linux, mostra a versão, o link da release e o comando" e "sem Atualizar agora". Guarda: `POST /api/atualizacoes/instalar` responde 409 no Linux |
| **Critério de aceite** | Mostra a versão nova, abre a página da release no navegador do sistema e explica: baixar o `.deb` e abri-lo ou rodar `sudo apt install ./prometeu_<versão>_amd64.deb`. O Prometeu não baixa, não instala e não pede senha. A dica de `SecaoVault` deixa de falar só no Windows |
| **Verificação** | O clique no link aberto na janela real, no contêiner, com um navegador de mentira no lugar do `xdg-open` |

### L7 — Documentação e versão 0.4.0 (PR 7; PRO-13)

| Item | Detalhe |
|---|---|
| **Arquivos** | `README.md`, `apps/linux/README.md` (novo), `site/`, `SECURITY.md`, `STATUS.md`, `ROADMAP.md`, `CHANGELOG.md`, `pyproject.toml`, `src/prometeu/__init__.py`; novo `tests/unit/test_linux_documentacao.py` |
| **Teste que falha primeiro** | `test_linux_documentacao.py::test_o_readme_do_linux_cita_o_arquivo_que_o_montar_gera`; em `site/testes/`, um arquivo novo que procura "Baixar para Linux" |
| **Critério de aceite** | `SECURITY.md` ganha o pacote do Linux: sem assinatura, SHA-256 na mesma release, o que o pacote instala e quem atualiza o WebKitGTK. `STATUS.md` separa CI, contêiner e máquina real |
| **Ordem da publicação do site** | `conferir-instalador.mjs` passa a exigir também o `.deb` na release mais recente. Entre o merge deste PR e a 0.4.0, a publicação do site falha de propósito e o site antigo continua no ar. Depois da release, o mantenedor roda o workflow `site` |

**Fechamento da etapa 1, do mantenedor (PRO-14):** instalar o `.deb` numa máquina real, conferir a
lista abaixo e publicar.

- Universo e grafo fluidos com a placa de vídeo real; tela em branco ou não com NVIDIA.
- GNOME ou KDE em Wayland: seletor de pasta, ícone na barra, menu.
- "Conectar com IA" num cliente de verdade.

---

## 3. Etapa 2 — Microsoft Store

Só começa com a etapa 1 na `main` e a confirmação do mantenedor. As tarefas abaixo são o esboço; o
detalhe é revisto depois do M1, porque o resultado dele decide o M2.

### M1 — Viabilidade do MSIX (PRO-17)

| Item | Detalhe |
|---|---|
| **Arquivos** | `apps/windows/testar_msix.ps1`, `docs/design/msix.md` |
| **Teste que falha primeiro** | `testar_msix.ps1`, no `windows-latest`, com um pacote assinado por certificado de teste criado no próprio run: o aplicativo empacotado grava a configuração do Claude Desktop, e um processo **de fora** do pacote precisa vê-la |
| **O que medir** | (a) `AppData`: arquivo que já existe e arquivo novo, separados, porque o "Conectar com IA" grava um temporário e troca com `os.replace`; (b) se um programa de fora consegue abrir o `python.exe` do pacote e o que acontece com o caminho na versão seguinte; (c) o worker com Job Objects: limites de memória e de tempo, e encerramento junto com o pai |
| **Critério de aceite** | Cada risco com o comando, a saída e a conclusão em `msix.md` |
| **Para saber desde já** | Um aplicativo de confiança total declara `runFullTrust`, que também é uma capacidade restrita e pede justificativa no envio. O pedido partiu do mantenedor ("aplicativo de confiança total"); a justificativa entra no rascunho do M5 |

### M2 — MCP estável (PRO-18)

| Item | Detalhe |
|---|---|
| **Teste que falha primeiro** | `tests/unit/test_conectar_ia_msix.py::test_no_pacote_da_loja_o_comando_e_o_alias` |
| **Critério de aceite** | Se o M1 confirmar o problema, o pacote declara um `AppExecutionAlias` e os clientes recebem esse nome. No `testar_msix.ps1`, o mesmo registro responde antes e depois de atualizar o pacote |
| **Quando parar** | Se a saída exigir `unvirtualizedResources`: explico antes de pedir |

### M3 — Atualização pela loja (PRO-19)

| Item | Detalhe |
|---|---|
| **Teste que falha primeiro** | `tests/security/test_seg_web_atualizar_loja.py::test_na_loja_a_interface_diz_que_a_loja_atualiza`. Guarda, no mesmo arquivo: "Atualizar agora" não aparece e a rota responde 409 |
| **Critério de aceite** | Conferido também no pacote instalado pelo `testar_msix.ps1` |

### M4 — Montagem (PRO-20)

| Item | Detalhe |
|---|---|
| **Arquivos** | `apps/windows/montar-msix.ps1`, manifesto, job novo no `app-windows.yml` |
| **Teste que falha primeiro** | `tests/unit/test_msix.py::test_a_identidade_vem_de_variaveis_e_o_exemplo_e_reconhecivel` |
| **Critério de aceite** | O job usa a mesma pasta `app` do `montar.ps1` e publica o pacote como artefato, com identidade de exemplo até a reserva do nome (PRO-16). O `.exe` do GitHub continua igual |

### M5 — Ficha da loja (PRO-21)

| Item | Detalhe |
|---|---|
| **Arquivos** | `docs/loja/`: descrição, palavras-chave, lista de capturas, política de privacidade, justificativa de capacidades |
| **Teste que falha primeiro** | `tests/unit/test_ficha_da_loja.py::test_textos_cabem_nos_limites_da_loja`, com os limites tirados da documentação da Microsoft na hora da tarefa |
| **Critério de aceite** | Toda afirmação aponta para uma linha do `STATUS.md`. Nada é enviado |

---

## 4. Riscos

| Risco | Como aparece | O que faço |
|---|---|---|
| WebKitGTK sem WebGL ou sem desfoque em alguma distribuição | L1.1 | Comparar com Qt; se nenhum atender, parar |
| O Qt exige desligar o isolamento no Ubuntu 24.04 | L1.1 | Conta contra o Qt; não desligo o isolamento |
| Tela em branco com NVIDIA | Só em máquina real | Investigar o renderizador DMABUF; registrar o que foi conferido e onde |
| O WebKitGTK da distribuição muda de versão e quebra algo | `app-linux` | O CI instala a versão do dia; o pacote não fixa uma versão exata |
| O Ubuntu 22.04 perde o suporte padrão em 2027 | Avisos do GitHub e da Canonical | O CI usa a imagem `ubuntu:22.04`, não a máquina do GitHub |
| Encerrar a leitura ao fechar surpreende alguém | L1.2 | O documento continua em `_entrada/` e pode ser lido de novo; está no `CHANGELOG` |

## 5. Decisões que dependem do mantenedor

1. **Ok a este plano.**
2. **Ok às dependências** da tabela da seção 1.
3. **Branches.** A sessão só pode enviar para uma branch. Padrão deste plano: cada PR começa depois do
   merge do anterior, na mesma branch refeita a partir da `main`. Alternativa: autorizar uma branch
   por item (`claude/linux-1-janela` e assim por diante), empilhadas, para o trabalho não parar à
   espera de cada merge.
