"""Ferramenta ``mapa``: a rota mapeada do vault para o agente (gate J).

Um agente que só tem o Obsidian precisa listar pastas, abrir notas e procurar links para se
orientar. Com ``mapa`` ele recebe, numa resposta pequena (teto de 32 KiB), onde mora cada tipo
de nota, quais documentos concentram as ligações (com o caminho do arquivo, pronto para abrir)
e por quais entidades e tags vale começar. O ``roteiro`` diz qual ferramenta usar em seguida.
Nada aqui loga ou executa texto de documento.
"""

from typing import Any, Final

from prometeu.graph.consultas import ConsultasGrafo
from prometeu.graph.limites import LIMITE_MAPA_DOCUMENTOS_PADRAO

__all__ = ["ROTEIRO", "mapa"]

ROTEIRO: Final = (
    "1. Escolha a porta de entrada: um documento central (abra `caminho` direto ou use"
    " `ler_nota` com o `id`), uma entidade ou uma tag.",
    "2. Para um assunto, use `buscar`: cada resultado traz `nota` (caminho) e `ancora`.",
    "3. Para expandir a partir de um nó, use `vizinhanca` (até 3 saltos) ou `relacionados`.",
    "4. Para explicar como dois nós se ligam, use `caminho`: cada passo traz a evidência.",
    "5. Leia só o trecho necessário com `ler_nota` e cite `nota#^ancora`.",
)


def mapa(
    consultas: ConsultasGrafo,
    *,
    limite: int = LIMITE_MAPA_DOCUMENTOS_PADRAO,
    entidades: int = 5,
) -> dict[str, Any]:
    """Pastas, documentos centrais, entidades e tags de topo, mais o roteiro de navegação."""
    m = consultas.mapa(documentos=limite, entidades=entidades)
    return {
        "arquivos": m.arquivos,
        "nos_por_tipo": dict(m.nos_por_tipo),
        "pastas": [{"pasta": p.pasta, "notas": p.notas} for p in m.pastas],
        "total_pastas": m.total_pastas,
        "documentos_centrais": [
            {"id": d.id, "titulo": d.titulo, "caminho": d.caminho, "grau": d.grau, "peso": d.peso}
            for d in m.documentos
        ],
        "entidades_centrais": {
            tipo: [{"id": e.id, "titulo": e.titulo, "documentos": e.documentos} for e in itens]
            for tipo, itens in m.entidades.items()
        },
        "tags": [{"tag": t.tag, "documentos": t.documentos} for t in m.tags],
        "roteiro": list(ROTEIRO),
        "geracao": m.geracao,
    }
