"""Tetos e prazos do grafo, num lugar só (arquitetura 3.2, 3.4–3.6, 4.3, 7 e P9).

``mcp`` e ``web`` importam daqui (nunca de ``graph.store``). Exceder um teto nunca é silencioso:
quem aplica devolve aviso, corta de forma determinística ou recusa com código estável.
"""

from typing import Final

KIB: Final = 1024
MIB: Final = 1024 * KIB

# --- indexação, por nota (arquitetura 3.2) ---------------------------------------------------
MAX_NOTA_BYTES: Final = 4 * MIB
MAX_TRECHOS: Final = 20_000
MAX_LINKS: Final = 5_000
MAX_OCORRENCIAS: Final = 10_000  # por nota e regra
MAX_TITULO: Final = 300  # caracteres; cortado com "…"
MAX_TRECHO_FTS: Final = 8_000  # caracteres por trecho no FTS
MAX_CITADO_EM: Final = 500  # itens por nota de entidade
ORCAMENTO_REGRAS_S: Final = 2.0  # por nota

# --- consultas (arquitetura 3.4, 3.5 e P9) ----------------------------------------------------
MAX_CONSULTA_CARACTERES: Final = 200
MAX_TERMOS_CONSULTA: Final = 16
MAX_CURSOR_BYTES: Final = 512

LIMITE_BUSCA_PADRAO: Final = 20
MAX_LIMITE_BUSCA: Final = 50
LIMITE_LISTA_PADRAO: Final = 50
MAX_LIMITE_LISTA: Final = 100

LIMITE_VIZINHANCA_PADRAO: Final = 50
MAX_NOS_VIZINHANCA: Final = 100
SALTOS_VIZINHANCA_PADRAO: Final = 1
MAX_SALTOS_VIZINHANCA: Final = 3

SALTOS_CAMINHO_PADRAO: Final = 4
MAX_SALTOS_CAMINHO: Final = 6
TETO_BFS_NOS: Final = 50_000  # nós visitados por busca em largura

LIMITE_NOS_GRAFO_PADRAO: Final = 2_000
MAX_NOS_GRAFO: Final = 10_000

# mapa do vault (gate J): uma resposta pequena que orienta o agente antes de qualquer busca
LIMITE_MAPA_DOCUMENTOS_PADRAO: Final = 12
MAX_MAPA_DOCUMENTOS: Final = 40
MAX_MAPA_ENTIDADES: Final = 10  # por tipo
MAX_MAPA_TAGS: Final = 15
MAX_MAPA_PASTAS: Final = 60
MAX_PERFIL_LINHAS: Final = 200_000  # linhas por lista no perfil para sugerir assuntos

MAX_CANDIDATOS_RELACIONADOS: Final = 1_000  # documentos comparados por Jaccard
TETO_INTENSIDADE_OCORRENCIAS: Final = 64  # intensidade = log2(1 + n) / log2(1 + 64)
MAX_TEXTO_NOTA: Final = 4_000  # caracteres de `texto` por página de ler_nota (arquitetura 3.5)
MAX_TRECHO_BUSCA: Final = 200  # caracteres do `trecho` (snippet) de cada resultado de buscar

# --- respostas e prazos ------------------------------------------------------------------------
TETO_RESPOSTA_MCP_BYTES: Final = 32 * KIB
TETO_RESPOSTA_WEB_BYTES: Final = 8 * MIB
PRAZO_CONSULTA_MCP_S: Final = 2.0
PRAZO_CONSULTA_WEB_S: Final = 5.0
