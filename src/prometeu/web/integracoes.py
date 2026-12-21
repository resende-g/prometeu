"""Rotas de ``/api/integracoes`` (gate J, J9): conectar as IAs e instalar as skills num clique.

A lógica fica em ``application.conectar_ia`` e ``application.integracao``; aqui só se traduz
para JSON e para os códigos de erro estáveis da API. Nenhum caminho vem da requisição: o alvo é
um nome da lista fechada de clientes ou ``skills``.
"""

from dataclasses import asdict
from pathlib import Path
from typing import Any

from prometeu.application import atualizacoes, conectar_ia
from prometeu.application.integracao import detectar, instalar_skills, skills_empacotadas
from prometeu.web.middleware import ErroWeb

__all__ = ["executar", "listar", "procurar_atualizacoes"]


def listar(vault: Path) -> dict[str, Any]:
    sistemas = detectar(vault=vault)
    agentes = [
        {"id": s.id, "nome": s.nome} for s in sistemas if s.encontrado and s.skills is not None
    ]
    return {
        "clientes": [asdict(e) for e in conectar_ia.estados(vault)],
        "skills": {"disponiveis": list(skills_empacotadas()), "agentes": agentes},
    }


def executar(vault: Path, alvo: str) -> dict[str, Any]:
    if alvo == "skills":
        resultados = instalar_skills(detectar(vault=vault))
        return {
            "instaladas": [
                {"agente": r.sistema, "skill": r.skill, "estado": r.estado.value}
                for r in resultados
            ]
        }
    if alvo not in conectar_ia.CLIENTES:
        raise ErroWeb(404, "WEB_NOT_FOUND", "Recurso não encontrado.")
    try:
        estado = conectar_ia.conectar(alvo, vault)
    except conectar_ia.ConexaoRecusada as erro:
        raise ErroWeb(409, "AI_CONNECT_REFUSED", str(erro)) from None
    return {"cliente": asdict(estado)}


def procurar_atualizacoes() -> dict[str, Any]:
    """``POST /api/atualizacoes``: a única consulta à internet, feita só neste clique."""
    try:
        return asdict(atualizacoes.procurar())
    except atualizacoes.AtualizacaoIndisponivel as erro:
        raise ErroWeb(503, "UPDATE_CHECK_UNAVAILABLE", str(erro)) from None
