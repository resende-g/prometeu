# Contribuição

Use Python 3.11+ e o ambiente isolado descrito no README. Execute Ruff lint/format,
mypy estrito, pytest e build antes de entregar um pacote de trabalho. Cada mudança
de comportamento exige teste; regressões devem ser reproduzidas antes da correção.

Preserve alterações alheias e use commits locais pequenos, com caminhos explícitos.
Não versione livros, documentos reais, logs de conteúdo ou segredos. Fixtures devem
ser sintéticas originais, com gerador e expectativa revisável independente.

O domínio não importa parser/CLI/exporter. Mudanças nos contratos exigem reconciliar
todos os consumidores; não criar um segundo modelo nem dependência sem análise.
Contribuições intencionais ao código original seguem Apache-2.0 (LICENSE).

## Issues e pull requests

Para relatar um erro ou sugerir uma melhoria, abra uma issue com o modelo
correspondente. Issues e pull requests são públicos: não anexe documentos reais e
leia [SECURITY.md](SECURITY.md) antes de escrever sobre uma falha de segurança.

Envie a mudança por pull request para a `main`. O CI do GitHub roda em cada PR; só
o run concluído com sucesso vale como evidência, não a matriz em si.

## Estado dos gates

Todo PR que muda o estado de um gate (uma tarefa concluída, um gate fechado, um merge
que traz trabalho de outra branch) atualiza, no mesmo PR, `STATUS.md` (estado,
evidência e run de CI), `ROADMAP.md` (tarefas marcadas) e `CHANGELOG.md` (entrada
datada). Os registros detalhados em `docs/execution-status.md` e `docs/gates.md`
continuam sendo atualizados no fechamento de cada gate.
