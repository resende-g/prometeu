# Dependências e licenças

Decisão de 2026-09-07. Única dependência direta de runtime: pdfplumber, necessária
para caracteres, linhas, fontes e posições; isolada atrás de adapter. Builder,
CLI, XML, ZIP, publicação, supervisão e fixtures usam stdlib. Sem dependência de
OCR/IA/GUI/rede. Versões fixadas em constraints.txt; resolução com hashes será
registrada em requirements.lock (8 pacotes) e requirements-dev.lock (22 pacotes).
Dependências não são copiadas para o wheel do Prometeu.

## Resolução examinada

Fonte oficial: metadados das releases em https://pypi.org/pypi/{nome}/{versão}/json;
URLs dos projetos, data de manutenção, requisitos transitivos e campo vulnerabilities
preservados em dependency-survey.json. Licenças desconhecidas nos metadados de
mypy-extensions e pyproject-hooks foram confirmadas no LICENSE do wheel oficial.

| Pacote | Versão | Licença declarada/verificada |
| --- | --- | --- |
| pdfplumber | 0.11.10 | MIT |
| pytest | 9.1.1 | MIT |
| ruff | 0.16.6 | MIT |
| mypy | 2.3.1 | MIT |
| build | 1.6.0 | MIT |
| setuptools | 84.0.0 | MIT |
| uv | 0.12.10 | MIT OR Apache-2.0 |
| pdfminer.six | 20260107 | MIT |
| pillow | 12.3.0 | MIT-CMU |
| pypdfium2 | 5.13.0 | BSD-3-Clause, Apache-2.0, dependency licenses |
| iniconfig | 2.3.0 | MIT |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| pluggy | 1.6.0 | MIT |
| Pygments | 2.21.0 | BSD-2-Clause |
| typing-extensions | 4.16.0 | PSF-2.0 |
| mypy-extensions | 1.1.0 | MIT (LICENSE do wheel) |
| pathspec | 1.1.1 | MPL-2.0 |
| librt | 0.15.0 | MIT |
| ast-serialize | 0.10.0 | MIT |
| pyproject-hooks | 1.2.0 | MIT |
| charset-normalizer | 3.5.1 | MIT |
| cryptography | 50.0.1 | Apache-2.0 OR BSD-3-Clause |
| cffi | 2.1.1 | MIT-0 |
| pycparser | 3.0 | BSD-3-Clause |

pytest, Ruff, mypy e build são dev solicitadas; setuptools é backend de build.
uv é ferramenta local de bootstrap, não dependência do pacote: wheel macOS arm64
17.238.363 bytes, SHA-256 5dc26c73826d2119292d49d71c5a9d5ba9dd97dd02459d816b8226f47f3dc6bd.
Python gerenciado é somente ambiente de desenvolvimento, não redistribuído.

Transitivas runtime: pdfminer.six, Pillow, pypdfium2, charset-normalizer,
cryptography, cffi, pycparser. Demais pacotes são dev/build. pathspec é MPL-2.0:
ferramenta de desenvolvimento separada, sem modificação/cópia no código do Prometeu;
se redistribuída, preservar licença e disponibilidade do código coberto.

## Componentes nativos e distribuição

Foram examinados wheels macOS arm64 antes da instalação. pdfplumber: 60.047 bytes,
MIT no LICENSE; pdfminer.six é Python, usa criptografia transitiva. pypdfium2 5.13.0
traz PDFium 153.0.7999.0, wheel 3.507.415 bytes, flags vazias (sem V8/XFA).
Pillow 12.3.0: wheel cp311 4.785.266 bytes; cryptography 50.0.1 abi3: 4.010.153 bytes,
Rust/OpenSSL; cffi 2.1.1 cp311: 184.168 bytes, extensão C/libffi. Ruff/uv são binários
Rust; mypy/librt/ast-serialize podem usar extensões compiladas. Não se promete
instalação puramente Python nem footprint constante entre plataformas.

[Licenciamento oficial pypdfium2](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing):
wrapper Apache-2.0/BSD-3-Clause; PDFium BSD e avisos transitivos em BUILD_LICENSES.
Foram identificados abseil (Apache-2.0), agg23 (permissiva), fast_float/simdutf/lcms
(MIT), FreeType (FTL), ICU (Unicode e avisos próprios), libjpeg-turbo (IJG/BSD/zlib),
OpenJPEG (BSD-2), libpng (PNG), libtiff (permissiva), LLVM libc (Apache-2.0 com
exceções), pdfium-binaries (MIT) e zlib. Não usamos exemplos CC-BY como código.

Análise explícita GPL: o aviso ICU inclui script de configuração GPLv3 com exceção
Autoconf, cujo próprio aviso declara condição satisfeita no ICU4C; não incorporamos
esse script no Prometeu. O LICENSE de Pillow distingue liblzma (domínio público)
de ferramentas/scripts/build GPL/LGPL não contidos no binário. FreeType oferece
escolha FTL ou GPL; usamos FTL. Estas menções não justificam rotular toda a árvore
como GPL nem apagar os avisos. As dependências incluem trabalho do FreeType Project
e da Independent JPEG Group; mantenha seus créditos/licenças em redistribuições.

Pillow inclui codecs/bibliotecas nativas (Brotli, lcms2, PNG, JPEG, FreeType,
HarfBuzz, OpenJPEG, AVIF, zlib-ng, WebP, X11, lzma, TIFF); os avisos são preservados
no LICENSE de 70.282 bytes do wheel. O core textual não chama renderização de
PDFium nem decodificação/exportação de imagens. Isso reduz alcance, não elimina
risco de importações/componentes transitivos. Antes de empacotar executável
standalone, revisar novamente licenças e linkage de cada wheel/plataforma.

## Manutenção e segurança

As versões escolhidas têm releases recentes verificadas no inventário; nenhum
advisory apareceu no campo vulnerabilities do PyPI para essas versões na consulta.
Isso não é varredura exaustiva nem garantia de ausência de risco.

Ambos os advisories oficiais do pdfminer.six indicam correção a partir de 20251230;
20260107 está fora das faixas afetadas consultadas:
[GHSA-wf5f-4jwr-ppcp](https://github.com/pdfminer/pdfminer.six/security/advisories/GHSA-wf5f-4jwr-ppcp)
e [GHSA-f83h-ghpp-7wcc](https://github.com/pdfminer/pdfminer.six/security/advisories/GHSA-f83h-ghpp-7wcc).
Não se escolheu versão antiga para reduzir transitivas. Atualizações futuras
exigem revisar árvore, advisories, testes e hashes; não atualizar no runtime.

Instalação/desenvolvimento podem usar PyPI e documentação oficial. Conversão não
instala pacotes/fontes/modelos/schemas e não usa rede. EPUBCheck será ferramenta
local opcional, não incorporada nem baixada automaticamente. A licença Apache-2.0
do código original não licencia livros, logo, fontes ou anexos do usuário.


## Aplicativo do Windows — 2026-12-21 (gate J, J8)

Pedido do Gabriel: um instalável com o ícone do Prometeu e a interface em janela própria.
Dependências **só do aplicativo** (não entram no núcleo nem no `pyproject.toml`), travadas por
hash em `apps/windows/requirements-app.lock` e instaladas com `--no-deps`:

| Pacote | Versão | Licença | Para quê |
|---|---|---|---|
| pywebview | 6.2.1 | BSD-3-Clause | janela nativa com WebView2 (motor do Edge) |
| pythonnet | 3.2.1 | MIT | ponte .NET que o pywebview usa no Windows |
| clr-loader | 0.3.1 | MIT | carregador do runtime .NET do pythonnet |
| bottle | 0.13.5 | MIT | dependência declarada do pywebview |
| proxy-tools | 0.1.0 | MIT | dependência declarada do pywebview (só sdist) |

`cffi`, `pycparser` e `typing-extensions`, também exigidos, já estão em `requirements*.lock`.
O Python embutido é o pacote NuGet oficial `python` 3.13.17, com SHA-256 fixado em
`apps/windows/montar.ps1`; o instalador é compilado pelo Inno Setup 6 no workflow
`app-windows`. Todas as actions dos workflows são fixadas por SHA.

O pywebview traz o WebView2 SDK 1.0.3856.49 da Microsoft (BSD-3-Clause) sem o aviso de licença, e o
proxy-tools não inclui o dele: os dois estão em `apps/windows/licencas-de-terceiros.txt`, que vai no
instalador com os avisos da interface. No `.deb`, as DLLs do WebView2 são retiradas, porque o Linux não
as usa.

## Aplicativo do Linux — 2026-12-24

Aprovadas pelo mantenedor em 2026-12-24, com o plano do Linux. Valem **só para o aplicativo** e
não entram no núcleo nem no `pyproject.toml`. Ficam travadas por hash em
`apps/linux/requirements-app.lock` e são instaladas com `--no-deps`:

| Pacote | Versão | Licença | Tamanho no PyPI | Para quê |
|---|---|---|---|---|
| pywebview | 6.2.1 | BSD-3-Clause | 525 kB | janela nativa com GTK e WebKitGTK |
| bottle | 0.13.5 | MIT | 105 kB | dependência declarada do pywebview |
| proxy-tools | 0.1.0 | MIT no PyPI; o código vem do Werkzeug, BSD-3-Clause | 3 kB (só código-fonte) | dependência declarada do pywebview |
| PyGObject | 3.50.0 | LGPL-2.1 ou posterior | 1,1 MB (só código-fonte) | ponte entre o Python e o GTK |
| pycairo | 1.29.2 | LGPL-2.1 ou MPL-1.1 | 0,7 MB (só código-fonte) | exigido pelo PyGObject |

Os três primeiros são os mesmos arquivos do aplicativo do Windows. `cffi`, `pycparser` e
`typing-extensions`, também exigidos, já estão em `requirements*.lock`.

O PyGObject fica na 3.50.0, a versão que o pywebview 6.2.1 pede. A 3.51 em diante exige GLib 2.80,
que o Ubuntu 22.04 e o Debian 12 não têm.

O PyGObject, o pycairo e o proxy-tools são compilados na montagem, com as ferramentas de
`apps/linux/requirements-montagem.lock`. Elas ficam num ambiente à parte e **não vão no pacote**:

| Ferramenta | Versão | Licença | Para quê |
|---|---|---|---|
| meson-python | 0.22.1 | MIT | monta o PyGObject e o pycairo |
| meson | 1.13.1 | Apache-2.0 | configura a compilação |
| ninja | 1.13.2 | Apache-2.0 | executa a compilação |
| packaging | 26.3 | Apache-2.0 ou BSD-2-Clause | exigido pelo meson-python |
| pyproject-metadata | 0.12.1 | MIT | exigido pelo meson-python |
| setuptools | 84.1.0 | MIT | monta o proxy-tools; mesma versão do `pyproject.toml` |

A compilação usa `--no-build-isolation`. Com o isolamento padrão, o pip baixaria ferramentas sem
versão nem hash fixados. Nenhum desses pacotes tinha aviso no campo `vulnerabilities` do PyPI em
2026-12-24.

O Python do pacote é o CPython 3.13.18 da edição 20261215 do
[python-build-standalone](https://github.com/astral-sh/python-build-standalone) (32 MB de download),
com o SHA-256 `ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7` conferido por
`apps/linux/montar.sh`. As licenças dele e das bibliotecas embutidas estão em
`apps/linux/licencas-do-python.txt` e vão no pacote, com as da interface web. O `montar.sh` retira o
que o Prometeu não usa: Tcl/Tk, pip, a biblioteca para embutir o Python e o módulo `_dbm`. Este sai
também pela licença, porque embute o Berkeley DB (Sleepycat).

GTK, WebKitGTK, GLib e cairo vêm da distribuição e recebem as correções dela
([decisão do motor](design/linux-janela.md)).

## Aplicativo do iPhone — 2026-12-23

Nenhum pacote novo: o motor do celular usa só a biblioteca padrão. O aplicativo embute o
`Python.xcframework` 3.15.3 publicado por python.org (licença PSF-2.0), com SHA-256 fixado em
`apps/ios/montar.sh` e sem os módulos `_ssl` e `_hashlib`. `pdfplumber` e as demais dependências
não vão no aplicativo.

## Fontes da interface web — 2026-12-31

Poppins (400 e 600) e Archivo Black vão como arquivos em `web/frontend/public/fontes/`, sem pacote
novo no `package.json`. Vieram do npm, só o subconjunto latino, sem alteração:

| Fonte | Origem | Licença | Uso |
| --- | --- | --- | --- |
| Poppins | `@fontsource/poppins` 6.0.0 | OFL-1.1 | textos da interface |
| Archivo Black | `@fontsource/archivo-black` 6.0.1 | OFL-1.1 | o nome no menu |

A OFL permite distribuir as fontes junto com o aplicativo desde que a licença vá ao lado, e ela vai.

## Desktop — 2026-09-13

Dependências separadas em apps/desktop; opcionais para usuários da CLI. Nenhuma
mudança nas dependências Python. Versões/licenças consultadas no npm antes de
instalar; confirmadas nos package.json e arquivos LICENSE locais após instalação.
package-lock.json fixa a resolução npm e integridades. Não há CDN em runtime.

| Dependência | Versão | Finalidade | Licença | Necessidade |
| --- | --- | --- | --- | --- |
| @tauri-apps/api | 2.11.1 | IPC e Channel locais | Apache-2.0 OR MIT | Desktop runtime |
| lucide-react | 1.45.0 | Ícones locais | ISC | Desktop runtime |
| react | 19.3.0 | Interface | MIT | Desktop runtime |
| react-dom | 19.3.0 | Renderização DOM | MIT | Desktop runtime |
| @tauri-apps/cli | 2.11.4 | Comandos de desenvolvimento/build nativo | Apache-2.0 OR MIT | Só desenvolvimento |
| @testing-library/react | 16.3.3 | Testes de renderização | MIT | Só desenvolvimento |
| @testing-library/user-event | 14.6.7 | Interações acessíveis nos testes | MIT | Só desenvolvimento |
| @types/node | 26.5.1 | Tipos das ferramentas Node | MIT | Só desenvolvimento |
| @types/react | 19.3.0 | Tipos React | MIT | Só desenvolvimento |
| @types/react-dom | 19.3.0 | Tipos React DOM | MIT | Só desenvolvimento |
| @vitejs/plugin-react | 6.1.1 | Transformação/refresh React | MIT | Só desenvolvimento |
| eslint | 10.10.0 | Lint | MIT | Só desenvolvimento |
| eslint-plugin-react-hooks | 7.1.1 | Regras de hooks | MIT | Só desenvolvimento |
| jsdom | 30.0.1 | DOM de testes | MIT | Só desenvolvimento |
| typescript | 6.0.3 | Tipos e compilação | Apache-2.0 | Só desenvolvimento |
| typescript-eslint | 8.70.0 | Lint TypeScript | MIT | Só desenvolvimento |
| vite | 8.3.0 | Servidor local e bundle | MIT | Só desenvolvimento |
| vitest | 5.0.0 | Executor de testes | MIT | Só desenvolvimento |

Rust: versões e licenças verificadas nos metadados oficiais do crates.io antes de
adicionar. Rust não disponível; Cargo.lock/transitivas e licenças de distribuição
nativa ainda devem ser resolvidos/revisados no próximo incremento.

| Dependência | Versão | Finalidade | Licença | Necessidade |
| --- | --- | --- | --- | --- |
| tauri | 2.11.5 | Janela e IPC | Apache-2.0 OR MIT | Desktop runtime |
| tauri-build | 2.6.3 | Configuração/ACL do shell | Apache-2.0 OR MIT | Build |
| tauri-plugin-dialog | 2.7.3 | Seletor de PDF nativo | Apache-2.0 OR MIT | Desktop runtime, somente Rust |
| serde | 1.0.229 | Contratos tipados de IPC | MIT OR Apache-2.0 | Desktop runtime |
| serde_json | 1.0.151 | Transporte JSON com Python | MIT OR Apache-2.0 | Desktop runtime |

Lucide declara ISC nesta versão; não presumir MIT. TypeScript 7.0.2 foi
descartado antes da instalação por incompatibilidade com typescript-eslint;
6.0.3 satisfaz os peers sem --force. Testing Library/React, Vite, Vitest e
ESLint têm transitivas no lock; nenhum Playwright foi adicionado. Ícones e fontes
externas não são baixados no runtime. Antes de empacotar instaladores, preservar
licenças/avisos transitivos de todas as plataformas, como já exigido para o core.

### Validação nativa — segunda execução (2026-09-13)

Cargo.lock resolvido e versionado; Rust 1.98.1/cargo 1.98.1/rustup 1.29.1 instalados
via fonte oficial, perfil mínimo com rustfmt, sem alterar o perfil do shell.
A toolchain é apenas de desenvolvimento; não é dependência do pacote Python.
O lock seleciona time/time-core/time-macros com MSRV 1.88, verificado nos manifests
locais; Cargo.toml agora declara esse mínimo. O build foi testado com 1.98.1,
não com uma segunda instalação de 1.88.

| Dependência | Versão | Finalidade | Licença | Necessidade |
| --- | --- | --- | --- | --- |
| libc | 0.2.189 | Encerrar somente o grupo de processos possuído pelo app | MIT OR Apache-2.0 | Desktop Unix |

libc já estava no lock como transitiva; tornou-se direta apenas em cfg(unix).
Licença confirmada no Cargo.toml instalado do crate. Nenhuma nova dependência
Python/JS, capability ou plugin de shell foi adicionado. Auditoria de avisos
transitivos e empacotamento por plataforma continuam requisitos de distribuição.

## Site — 2026-12-22

O site (`site/`) não tem dependência de runtime e não acrescenta pacote novo ao
repositório: Vite, TypeScript, Vitest, ESLint, Playwright e graphology são os mesmos,
nas mesmas versões, de `web/frontend`. O graphology só está ali porque
`web/frontend/src/grafo/modelo.ts`, de onde vêm as cores das notas, o importa. O
package-lock.json próprio fixa a resolução; nada disso entra no pacote Python.
As actions `upload-pages-artifact` e `deploy-pages`, do GitHub, são fixadas por SHA.

## Editor de notas — 2026-12-22

O editor de texto da interface web (`web/frontend/src/editor/`) usa o ProseMirror. Escrever um
editor sobre `contenteditable` sem biblioteca erra em seleção, teclado de celular, acentos por
composição e colagem. Foram descartados: editores prontos que o embrulham (mais pacotes, HTML
como formato) e um campo de Markdown puro (não atende ao pedido de um editor em página). Versões
exatas no `package.json` e no lock; `npm audit` sem vulnerabilidades em 2026-12-22. O pacote é
carregado só ao abrir o editor.

| Dependência | Versão | Finalidade | Licença |
| --- | --- | --- | --- |
| prosemirror-model | 1.26.0 | Esquema e documento | MIT |
| prosemirror-state | 1.4.4 | Estado e seleção | MIT |
| prosemirror-transform | 1.13.1 | Mudanças do documento | MIT |
| prosemirror-view | 1.45.0 | Edição no navegador | MIT |
| prosemirror-commands | 1.7.3 | Comandos de edição | MIT |
| prosemirror-keymap | 1.2.3 | Atalhos | MIT |
| prosemirror-history | 1.5.3 | Desfazer e refazer | MIT |
| prosemirror-inputrules | 1.7.0 | Atalhos ao digitar (`# `, `- `) | MIT |
| prosemirror-schema-list | 1.6.1 | Listas | MIT |
| prosemirror-tables | 1.8.5 | Tabelas | MIT |

Transitivas: orderedmap 2.1.1, rope-sequence 1.3.4 e w3c-keyname 2.2.8, todas MIT. O leitor e o
escritor de Markdown são nossos: nenhum pacote que gere HTML entrou. O canvas não tem dependência.
