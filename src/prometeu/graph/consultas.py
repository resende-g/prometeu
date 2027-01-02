"""Consultas do grafo sináptico (arquitetura 3.4, 3.5, 3.6, 4.3 e 7; gate G, tarefa G12).

``ConsultasSQLite`` implementa o ``ConsultasGrafo``: é a **última linha de defesa** dos tetos
(``graph/limites.py``) e o único ponto por onde MCP e web leem o índice. Regras:

- **Somente leitura.** Conexão ``file:<índice>?mode=ro`` (``store.abrir_leitura``), com
  ``query_only`` e ``trusted_schema=OFF``. Nada é escrito, nada é criado. Uma conexão por
  thread (``sqlite3`` não a compartilha), aberta de forma preguiçosa e **reaberta** quando o
  arquivo muda de identidade (reconstrução do índice).
- **Só SQL literal com parâmetros** ``?``. Listas (tipos, ids) viajam como JSON em
  ``json_each(?)``; nenhum texto de documento, id ou filtro entra na montagem de uma instrução
  (teste AST em ``tests/security/test_seg_sql_injecao.py``).
- **Paginação por chave** (keyset): o cursor (``graph/cursor.py``) guarda a última chave de
  ordenação entregue; nunca há deslocamento por linhas. Toda lista tem ordem total e
  determinística (desempate por ``id``).
- **Consistência.** Cada consulta roda numa transação de leitura (``BEGIN``): a ``meta.geracao``
  lida no início e os dados vêm do mesmo instantâneo. Cursor de outra geração é
  ``QUERY_CURSOR_STALE``.
- **Prazo.** ``set_progress_handler`` interrompe o SQLite e os laços em Python conferem o
  relógio entre as etapas: estourou → ``GraphIndexError`` ``QUERY_TIMEOUT``.
- **Texto só onde previsto.** Conteúdo de documento aparece apenas em ``titulo``, ``trecho``
  (``snippet`` de até 200 caracteres) e ``texto`` (até 4.000 por página); os caracteres de
  controle e de formato (``Cc``/``Cf``) saem (ameaça T6). Mensagens de erro e logs não repetem
  consulta, cursor, id nem texto.

Códigos (arquitetura, seção 8): ``QUERY_INVALID``, ``QUERY_NOT_FOUND``, ``QUERY_CURSOR_INVALID``
e ``QUERY_CURSOR_STALE`` são ``InputError`` (exit 2); ``QUERY_TIMEOUT``, ``INDEX_MISSING``,
``INDEX_OUTDATED`` e ``INDEX_CORRUPT`` são ``GraphIndexError`` (exit 8).

Decisões onde a arquitetura não fixa:

- **Id bem formado**: minúsculas, dígitos e hifens, com um ``#<resto>`` opcional (seção e
  trecho); até 512 caracteres. Qualquer outra coisa é ``QUERY_INVALID`` (nunca chega ao SQL).
- **Limites de página**: acima do teto, reduzido ao teto (``limite_aplicado`` diz quanto);
  abaixo de 1, ou que não seja inteiro, ``QUERY_INVALID``. ``saltos`` e ``limite_nos`` fora da
  faixa são ``QUERY_INVALID`` (o web devolve 400).
- **BM25**: ``bm25(trechos_fts, 1, 2)``, com o título pesando o dobro do texto; ``pontuacao`` é
  o BM25 negado (maior = mais relevante). A chave do cursor guarda o ``repr`` exato do número.
- **``nota``** de um resultado é o caminho da nota no vault (``None`` para entidade).
- **Nota de entidade** (``prometeu/normas/`` etc.): o índice guarda o nó ``documento`` dela, que
  resolve wikilinks e tem a seção do usuário, mas ela não é um documento a mais. ``subgrafo``
  junta esse nó ao da entidade (ligações, pasta e pesos), ``mapa`` e ``buscar`` não o listam nem
  contam, e ``ler_nota`` da entidade lê a nota dela. A nota órfã (sem nó de entidade) não aparece
  no subgrafo global; os trechos das anotações continuam na busca. A cópia fora do caminho do
  próprio id é nota do usuário (arquitetura 4.2) e aparece. ``vizinhanca``, ``caminho`` e
  ``estatisticas`` mostram o índice como ele é.
- **Vizinhança e subgrafo com foco**: busca em largura por níveis, com uma consulta SQL por
  nível sobre as sinapses (nos dois sentidos) e a estrutura ``contem``; ela atravessa, ao
  contrário de uma CTE recursiva, a estrutura e as sinapses numa só passada, aplica o teto de
  nós visitados de forma determinística (menores ids do nível) e para assim que a página
  está completa. O nó central entra em ``nos`` (distância 0) e conta no ``limite``. As arestas
  de uma página são as que ligam os nós dela aos já entregues (esta página e as anteriores).
- **Caminho**: não dirigido, só pelas sinapses (``contem`` não é ponte), busca bidirecional em
  níveis; entre os caminhos mínimos vale o lexicográfico pela sequência de ids. Cada passo
  traz a aresta como foi guardada (``invertido`` diz se ela aponta contra o sentido do
  caminho) e a primeira ocorrência por (nota, trecho, posição, regra) como evidência. Teto de
  nós visitados atingido sem achar → ``None``.
- **Peso de nó** (``peso``/``ocorrencias`` de entidade e do subgrafo): soma das ocorrências das
  sinapses incidentes (dois sentidos); ``grau``: número de sinapses incidentes;
  ``documentos`` de uma entidade: arquivos distintos com alguma ocorrência que a toca.
- **Relacionados**: ``E(d)`` = norma, julgado, órgão, obra, pessoa e tag ligados a ``d`` por
  sinapse (nos dois sentidos: ``autor_de`` vai da pessoa ao documento); candidatos são os
  documentos que compartilham alguma entidade, os primeiros 1.000 em ordem de id; o aviso
  ``truncado`` viaja em ``ListaRelacionados.truncado`` (uma ``tuple``, como o Protocol pede).
- **Filtro ``tag``**: título exato da tag (NFC). Na busca, vale para o documento e os trechos
  dele; no subgrafo, restringe a documentos marcados e seus vizinhos de sinapse.
"""

import json
import logging
import math
import os
import re
import sqlite3
import stat
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final, Generic, Protocol, TypeVar, runtime_checkable

from prometeu.document.contracts import GraphIndexError, InputError
from prometeu.graph.cursor import codificar_cursor, decodificar_cursor, hash_consulta
from prometeu.graph.entidades import caminho_da_entidade, id_da_entidade_pelo_caminho
from prometeu.graph.limites import (
    LIMITE_BUSCA_PADRAO,
    LIMITE_LISTA_PADRAO,
    LIMITE_MAPA_DOCUMENTOS_PADRAO,
    LIMITE_NOS_GRAFO_PADRAO,
    LIMITE_VIZINHANCA_PADRAO,
    MAX_CANDIDATOS_RELACIONADOS,
    MAX_CONSULTA_CARACTERES,
    MAX_LIMITE_BUSCA,
    MAX_LIMITE_LISTA,
    MAX_MAPA_DOCUMENTOS,
    MAX_MAPA_ENTIDADES,
    MAX_MAPA_PASTAS,
    MAX_MAPA_TAGS,
    MAX_NOS_GRAFO,
    MAX_NOS_VIZINHANCA,
    MAX_PERFIL_LINHAS,
    MAX_SALTOS_CAMINHO,
    MAX_SALTOS_VIZINHANCA,
    MAX_TERMOS_CONSULTA,
    MAX_TEXTO_NOTA,
    MAX_TITULO,
    MAX_TRECHO_BUSCA,
    PRAZO_CONSULTA_MCP_S,
    SALTOS_CAMINHO_PADRAO,
    SALTOS_VIZINHANCA_PADRAO,
    TETO_BFS_NOS,
    TETO_INTENSIDADE_OCORRENCIAS,
)
from prometeu.graph.modelo import TipoAresta, TipoNo
from prometeu.graph.store import ESQUEMA_VERSAO, abrir_leitura, id_agregado

__all__ = [
    "ArestaSubgrafo",
    "Caminho",
    "ConsultasGrafo",
    "ConsultasSQLite",
    "Estatisticas",
    "EvidenciaPasso",
    "FiltroGrafo",
    "IndiceInfo",
    "ListaRelacionados",
    "MapaVault",
    "MarcoMapa",
    "NoSubgrafo",
    "Pagina",
    "PaginaNota",
    "Passo",
    "PastaMapa",
    "PerfilVault",
    "Relacionado",
    "ResultadoBusca",
    "ResumoEntidade",
    "ResumoTag",
    "Subgrafo",
    "codificar_cursor",
    "decodificar_cursor",
    "intensidade",
]

logger = logging.getLogger(__name__)

T = TypeVar("T")

# --- limites e formatos internos ---------------------------------------------------------------

_MAX_ID: Final = 512
_ID: Final = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*(?:#\^?[a-z0-9]+(?:-[a-z0-9]+)*)?")
_PASSOS_PROGRESSO: Final = 1_000  # instruções do SQLite entre duas conferências do prazo
_FATOR_LINHAS: Final = 4  # linhas de adjacência por nível = fator × teto de nós visitados
_MAX_ARESTAS_PAGINA: Final = 5_000  # arestas por página de vizinhança
_MAX_ARESTAS_GRAFO: Final = 100_000  # arestas de um subgrafo
_MAX_TAGS_NOTA: Final = 100
_LIMITE_PREFIXO: Final = "\U0010ffff"  # maior code point: fecha o intervalo de um prefixo
_ESPACOS_DA_NOTA: Final = "\n\t"
_TIPOS_ENTIDADE_LISTAVEIS: Final = frozenset(
    {TipoNo.NORMA, TipoNo.JULGADO, TipoNo.ORGAO, TipoNo.OBRA, TipoNo.PESSOA, TipoNo.URL}
)
_TIPOS_DO_GRAFO_GLOBAL: Final = frozenset(TipoNo) - {TipoNo.SECAO, TipoNo.TRECHO}

_MENSAGEM_CORROMPIDO: Final = (
    "O índice do grafo está corrompido ou não confere com o esquema esperado. Nada foi apagado; "
    "reconstrua com `prometeu index --rebuild`."
)
_MENSAGEM_DESATUALIZADO: Final = (
    "O índice do grafo é de outra versão do esquema; reconstrua com `prometeu index --rebuild`."
)
_MENSAGEM_AUSENTE: Final = "O índice do grafo não existe; rode `prometeu index` para criá-lo."
_MENSAGEM_CHAVE: Final = "O cursor de paginação é inválido; refaça a consulta sem cursor."

# --- SQL (só literais; os parâmetros entram por `?`) ------------------------------------------

_SQL_NO: Final = "SELECT rid, tipo, titulo, arquivo_id, ancora, atributos FROM nos WHERE id = ?1"
_SQL_CAMINHO_DO_ARQUIVO: Final = "SELECT caminho FROM arquivos WHERE id = ?1"
# Notas geradas de entidade: ``?1`` nulo = todas; senão, só a desse caminho. A cópia fora do
# caminho do próprio id leva ``INDEX_ID_DUPLICATE`` e fica de fora (é nota do usuário).
_SQL_NOTAS_DE_ENTIDADE: Final = (
    "SELECT n.id, a.caminho, a.id FROM arquivos AS a "
    "JOIN nos AS n ON n.arquivo_id = a.id AND n.tipo = 'documento' "
    "WHERE a.origem = 'entidade' AND a.caminho LIKE 'prometeu/%' "
    "AND (?1 IS NULL OR a.caminho = ?1) "
    "AND a.id NOT IN (SELECT d.arquivo_id FROM diagnosticos AS d "
    "WHERE d.codigo = 'INDEX_ID_DUPLICATE' AND d.arquivo_id IS NOT NULL)"
)

_SQL_NOTAS_NO_VAULT: Final = (
    "SELECT n.id, n.titulo, a.caminho FROM arquivos AS a "
    "JOIN nos AS n ON n.arquivo_id = a.id AND n.tipo = 'documento' ORDER BY a.caminho"
)

_SQL_BUSCA: Final = (
    "SELECT n.rid, n.id, n.tipo, n.titulo, n.ancora, a.caminho, r.s "
    "FROM (SELECT rowid AS rid, bm25(trechos_fts, 1.0, 2.0) AS s FROM trechos_fts "
    "WHERE trechos_fts MATCH ?1) AS r "
    "JOIN nos AS n ON n.rid = r.rid "
    "LEFT JOIN arquivos AS a ON a.id = n.arquivo_id "
    "WHERE (?2 = 0 OR n.tipo IN (SELECT value FROM json_each(?3))) "
    "AND (?4 IS NULL OR CASE WHEN instr(n.id, '#') > 0 "
    "THEN substr(n.id, 1, instr(n.id, '#') - 1) ELSE n.id END IN "
    "(SELECT s2.origem FROM sinapses AS s2 JOIN nos AS t ON t.id = s2.destino "
    "WHERE s2.tipo = 'marcado_com' AND t.tipo = 'tag' AND t.titulo = ?4)) "
    "AND (?5 IS NULL OR r.s > ?5 OR (r.s = ?5 AND n.id > ?6)) "
    "AND n.id NOT IN (SELECT value FROM json_each(?8)) "
    "ORDER BY r.s, n.id LIMIT ?7"
)
_SQL_SNIPPET: Final = (
    "SELECT snippet(trechos_fts, -1, '', '', '…', 24) FROM trechos_fts "
    "WHERE trechos_fts MATCH ?1 AND rowid = ?2"
)

_SQL_TEXTO_DO_DOCUMENTO: Final = (
    "SELECT n.rid, f.texto FROM nos AS n JOIN trechos_fts AS f ON f.rowid = n.rid "
    "WHERE n.arquivo_id = ?1 AND n.tipo = 'trecho' AND n.rid >= ?2 AND f.texto <> '' "
    "ORDER BY n.rid LIMIT ?3"
)
_SQL_TEXTO_DO_NO: Final = (
    "SELECT nos.rid, trechos_fts.texto FROM nos JOIN trechos_fts ON trechos_fts.rowid = nos.rid "
    "WHERE nos.rid = ?1 AND nos.rid >= ?2 AND trechos_fts.texto <> ''"
)
_SQL_TAGS_DO_DOCUMENTO: Final = (
    "SELECT t.titulo FROM sinapses AS s JOIN nos AS t ON t.id = s.destino "
    "WHERE s.origem = ?1 AND s.tipo = 'marcado_com' AND t.tipo = 'tag' "
    "ORDER BY t.titulo, t.id LIMIT ?2"
)

_SQL_ADJACENTES: Final = (
    "SELECT DISTINCT a, b FROM ("
    "SELECT s.origem AS a, s.destino AS b FROM sinapses AS s "
    "WHERE s.origem IN (SELECT value FROM json_each(?1)) "
    "AND (?2 = 0 OR s.tipo IN (SELECT value FROM json_each(?3))) AND s.ocorrencias >= ?4 "
    "UNION ALL "
    "SELECT s.destino, s.origem FROM sinapses AS s "
    "WHERE s.destino IN (SELECT value FROM json_each(?1)) "
    "AND (?2 = 0 OR s.tipo IN (SELECT value FROM json_each(?3))) AND s.ocorrencias >= ?4 "
    "UNION ALL "
    "SELECT r.origem, r.destino FROM arestas AS r "
    "WHERE ?5 = 1 AND r.tipo = 'contem' AND r.origem IN (SELECT value FROM json_each(?1)) "
    "UNION ALL "
    "SELECT r.destino, r.origem FROM arestas AS r "
    "WHERE ?5 = 1 AND r.tipo = 'contem' AND r.destino IN (SELECT value FROM json_each(?1))"
    ") ORDER BY a, b LIMIT ?6"
)
_SQL_NOS_POR_ID: Final = (
    "SELECT id, tipo, titulo FROM nos WHERE id IN (SELECT value FROM json_each(?1))"
)
_SQL_PESOS: Final = (
    "SELECT id, COALESCE(SUM(ocorrencias), 0), COUNT(*) FROM ("
    "SELECT s.origem AS id, s.ocorrencias AS ocorrencias FROM sinapses AS s "
    "WHERE s.origem IN (SELECT value FROM json_each(?1)) "
    "UNION ALL "
    "SELECT s.destino, s.ocorrencias FROM sinapses AS s "
    "WHERE s.destino IN (SELECT value FROM json_each(?1))"
    ") GROUP BY id"
)
_SQL_ARESTAS_ENTRE: Final = (
    "WITH a AS MATERIALIZED (SELECT value AS id FROM json_each(?1)), "
    "b AS MATERIALIZED (SELECT value AS id FROM json_each(?2)) "
    "SELECT origem, destino, tipo, MAX(ocorrencias) FROM ("
    "SELECT s.origem AS origem, s.destino AS destino, s.tipo AS tipo, "
    "s.ocorrencias AS ocorrencias FROM sinapses AS s "
    "JOIN a ON a.id = s.origem JOIN b ON b.id = s.destino "
    "WHERE (?3 = 0 OR s.tipo IN (SELECT value FROM json_each(?4))) AND s.ocorrencias >= ?5 "
    "UNION ALL "
    "SELECT s.origem, s.destino, s.tipo, s.ocorrencias FROM sinapses AS s "
    "JOIN a ON a.id = s.destino JOIN b ON b.id = s.origem "
    "WHERE (?3 = 0 OR s.tipo IN (SELECT value FROM json_each(?4))) AND s.ocorrencias >= ?5 "
    "UNION ALL "
    "SELECT r.origem, r.destino, 'contem', 1 FROM arestas AS r "
    "JOIN a ON a.id = r.origem JOIN b ON b.id = r.destino "
    "WHERE ?6 = 1 AND r.tipo = 'contem' "
    "UNION ALL "
    "SELECT r.origem, r.destino, 'contem', 1 FROM arestas AS r "
    "JOIN a ON a.id = r.destino JOIN b ON b.id = r.origem "
    "WHERE ?6 = 1 AND r.tipo = 'contem'"
    ") GROUP BY origem, destino, tipo ORDER BY origem, destino, tipo LIMIT ?7"
)
_SQL_UNIVERSO_DA_TAG: Final = (
    "WITH docs AS (SELECT s.origem AS id FROM sinapses AS s JOIN nos AS t ON t.id = s.destino "
    "WHERE s.tipo = 'marcado_com' AND t.tipo = 'tag' AND t.titulo = ?1) "
    "SELECT id FROM docs "
    "UNION SELECT s.destino FROM sinapses AS s WHERE s.origem IN (SELECT id FROM docs) "
    "UNION SELECT s.origem FROM sinapses AS s WHERE s.destino IN (SELECT id FROM docs) "
    "ORDER BY 1"
)
# ``?8``: notas geradas de entidade, que não são nós à parte; ``?9``: as sinapses delas, já com a
# entidade no lugar da nota (``_NotasDeEntidade``). Só ``IN`` e a chave de ``nos``: nenhuma junção
# depende de o planejador adivinhar o tamanho de uma lista JSON.
_SQL_GRAFO_GLOBAL: Final = (
    "WITH vs AS MATERIALIZED (SELECT n.id AS id FROM nos AS n "
    "WHERE n.tipo IN (SELECT value FROM json_each(?1)) "
    "AND (?2 = 0 OR n.id IN (SELECT value FROM json_each(?3))) "
    "AND n.id NOT IN (SELECT value FROM json_each(?8))), "
    "sn AS (SELECT s.origem AS origem, s.destino AS destino, s.tipo AS tipo, "
    "s.ocorrencias AS ocorrencias FROM sinapses AS s "
    "UNION ALL SELECT json_extract(value, '$[0]'), json_extract(value, '$[1]'), "
    "json_extract(value, '$[2]'), json_extract(value, '$[3]') FROM json_each(?9)), "
    "ar AS MATERIALIZED (SELECT s.origem AS origem, s.destino AS destino, "
    "s.ocorrencias AS ocorrencias FROM sn AS s "
    "WHERE s.origem IN (SELECT id FROM vs) AND s.destino IN (SELECT id FROM vs) "
    "AND (?4 = 0 OR s.tipo IN (SELECT value FROM json_each(?5))) "
    "AND s.ocorrencias >= ?6), "
    "soma AS (SELECT id, SUM(ocorrencias) AS peso, SUM(ligacao) AS grau FROM ("
    "SELECT id, 0 AS ocorrencias, 0 AS ligacao FROM vs "
    "UNION ALL SELECT origem, ocorrencias, 1 FROM ar "
    "UNION ALL SELECT destino, ocorrencias, 1 FROM ar) GROUP BY id "
    "ORDER BY peso DESC, id LIMIT ?7) "
    "SELECT n.id, n.tipo, n.titulo, soma.peso, soma.grau, (SELECT COUNT(*) FROM vs), "
    "(SELECT COUNT(*) FROM ar) FROM soma CROSS JOIN nos AS n ON n.id = soma.id "
    "ORDER BY soma.peso DESC, n.id"
)
# Sinapses que tocam as notas de ``?1`` (a chave primária e ``sinapses_destino`` as acham).
_SQL_SINAPSES_DAS_NOTAS: Final = (
    "SELECT s.origem, s.destino, s.tipo, s.ocorrencias FROM json_each(?1) AS j "
    "CROSS JOIN sinapses AS s ON s.origem = j.value "
    "UNION SELECT s.origem, s.destino, s.tipo, s.ocorrencias FROM json_each(?1) AS j "
    "CROSS JOIN sinapses AS s ON s.destino = j.value"
)

_SQL_PASSO: Final = (
    "SELECT s.origem, s.destino, s.tipo FROM sinapses AS s "
    "WHERE (s.origem = ?1 AND s.destino = ?2) OR (s.origem = ?2 AND s.destino = ?1) "
    "ORDER BY s.tipo, s.origem LIMIT 1"
)
_SQL_EVIDENCIA: Final = (
    "SELECT f.caminho, a.trecho_origem, a.inicio, a.fim, a.regra, a.regra_versao "
    "FROM arestas AS a JOIN arquivos AS f ON f.id = a.arquivo_id "
    "WHERE a.tipo = ?1 AND a.origem >= ?2 AND a.origem < ?2 || '$' "
    "AND a.destino >= ?3 AND a.destino < ?3 || '$' "
    "AND CASE WHEN instr(a.origem, '#') > 0 THEN substr(a.origem, 1, instr(a.origem, '#') - 1) "
    "ELSE a.origem END = ?2 "
    "AND CASE WHEN instr(a.destino, '#') > 0 THEN substr(a.destino, 1, instr(a.destino, '#') - 1) "
    "ELSE a.destino END = ?3 "
    "ORDER BY f.caminho, a.trecho_origem, a.inicio, a.fim, a.regra LIMIT 1"
)

_SQL_ENTIDADES_DO_DOCUMENTO: Final = (
    "SELECT DISTINCT x.ent FROM ("
    "SELECT s.destino AS ent FROM sinapses AS s WHERE s.origem = ?1 "
    "UNION ALL SELECT s.origem FROM sinapses AS s WHERE s.destino = ?1) AS x "
    "JOIN nos AS n ON n.id = x.ent "
    "WHERE n.tipo IN ('norma', 'julgado', 'orgao', 'obra', 'pessoa', 'tag') ORDER BY x.ent"
)
_SQL_CANDIDATOS: Final = (
    "SELECT DISTINCT y.doc FROM ("
    "SELECT s.origem AS doc FROM sinapses AS s "
    "WHERE s.destino IN (SELECT value FROM json_each(?1)) "
    "UNION ALL SELECT s.destino FROM sinapses AS s "
    "WHERE s.origem IN (SELECT value FROM json_each(?1))) AS y "
    "JOIN nos AS n ON n.id = y.doc WHERE n.tipo = 'documento' AND y.doc <> ?2 "
    "ORDER BY y.doc LIMIT ?3"
)
_SQL_ENTIDADES_DOS_CANDIDATOS: Final = (
    "SELECT x.doc, x.ent FROM ("
    "SELECT s.origem AS doc, s.destino AS ent FROM sinapses AS s "
    "WHERE s.origem IN (SELECT value FROM json_each(?1)) "
    "UNION ALL SELECT s.destino, s.origem FROM sinapses AS s "
    "WHERE s.destino IN (SELECT value FROM json_each(?1))) AS x "
    "JOIN nos AS n ON n.id = x.ent "
    "WHERE n.tipo IN ('norma', 'julgado', 'orgao', 'obra', 'pessoa', 'tag')"
)

_SQL_ENTIDADES_POR_PESO: Final = (
    "SELECT id, titulo, peso FROM (SELECT n.id AS id, n.titulo AS titulo, "
    "(SELECT COALESCE(SUM(s.ocorrencias), 0) FROM sinapses AS s "
    "WHERE s.destino = n.id AND s.tipo <> 'parte_de') + "
    "(SELECT COALESCE(SUM(s.ocorrencias), 0) FROM sinapses AS s "
    "WHERE s.origem = n.id AND s.tipo <> 'parte_de') AS peso "
    "FROM nos AS n WHERE n.tipo = ?1 AND (?2 IS NULL OR (n.titulo >= ?2 AND n.titulo < ?3))) "
    "WHERE (?4 IS NULL OR peso < ?4 OR (peso = ?4 AND id > ?5)) "
    "ORDER BY peso DESC, id LIMIT ?6"
)
_SQL_ENTIDADES_POR_NOME: Final = (
    "SELECT n.id, n.titulo FROM nos AS n WHERE n.tipo = ?1 "
    "AND (?2 IS NULL OR (n.titulo >= ?2 AND n.titulo < ?3)) "
    "AND (?4 IS NULL OR (n.titulo, n.id) > "
    "(SELECT c.titulo, c.id FROM nos AS c WHERE c.id = ?4)) "
    "ORDER BY n.titulo, n.id LIMIT ?5"
)
_SQL_RESUMO_DE_ENTIDADES: Final = (
    "SELECT e.value, "
    "(SELECT COALESCE(SUM(s.ocorrencias), 0) FROM sinapses AS s "
    "WHERE s.destino = e.value AND s.tipo <> 'parte_de') + "
    "(SELECT COALESCE(SUM(s.ocorrencias), 0) FROM sinapses AS s "
    "WHERE s.origem = e.value AND s.tipo <> 'parte_de'), "
    "(SELECT COUNT(DISTINCT r.arquivo_id) FROM arestas AS r "
    "WHERE r.tipo <> 'parte_de' AND (r.destino = e.value OR r.origem = e.value)) "
    "FROM json_each(?1) AS e"
)
_SQL_TAGS: Final = (
    "SELECT id, titulo, docs FROM ("
    "SELECT t.id AS id, t.titulo AS titulo, COUNT(*) AS docs FROM sinapses AS s "
    "JOIN nos AS t ON t.id = s.destino "
    "WHERE s.tipo = 'marcado_com' AND t.tipo = 'tag' GROUP BY t.id) "
    "WHERE (?1 IS NULL OR docs < ?1 OR (docs = ?1 AND id > ?2)) "
    "ORDER BY docs DESC, id LIMIT ?3"
)

_SQL_GERACAO: Final = "SELECT valor FROM meta WHERE chave = 'geracao'"
_SQL_VERSAO_META: Final = "SELECT valor FROM meta WHERE chave = 'esquema_versao'"
_SQL_VERSAO_PROMETEU: Final = "SELECT valor FROM meta WHERE chave = 'prometeu_versao'"
_SQL_NOS_POR_TIPO: Final = "SELECT tipo, COUNT(*) FROM nos GROUP BY tipo ORDER BY tipo"
_SQL_ARESTAS_POR_TIPO: Final = "SELECT tipo, COUNT(*) FROM arestas GROUP BY tipo ORDER BY tipo"
_SQL_ARQUIVOS: Final = "SELECT COUNT(*) FROM arquivos"

# --- mapa do vault (gate J) ----------------------------------------------------------------------
# Pasta = o caminho até a última barra (``rtrim`` com o conjunto de caracteres do nome tira o
# nome do arquivo); a raiz do vault fica ``''``. Ordem: mais notas primeiro, depois a pasta.
_SQL_MAPA_PASTAS: Final = (
    "SELECT rtrim(rtrim(caminho, replace(caminho, '/', '')), '/') AS pasta, COUNT(*) AS notas "
    "FROM arquivos GROUP BY pasta ORDER BY notas DESC, pasta LIMIT ?1"
)
_SQL_MAPA_TOTAL_PASTAS: Final = (
    "SELECT COUNT(DISTINCT rtrim(rtrim(caminho, replace(caminho, '/', '')), '/')) FROM arquivos"
)
# Documentos centrais: grau e peso pelas sinapses incidentes, cada lado pelo seu índice
# (chave primária para a origem, ``sinapses_destino`` para o destino).
_SQL_MAPA_DOCUMENTOS: Final = (
    "SELECT id, titulo, caminho, grau, peso FROM ("
    "SELECT n.id AS id, n.titulo AS titulo, a.caminho AS caminho, "
    "(SELECT COUNT(*) FROM sinapses AS s WHERE s.origem = n.id) "
    "+ (SELECT COUNT(*) FROM sinapses AS s WHERE s.destino = n.id) AS grau, "
    "(SELECT COALESCE(SUM(s.ocorrencias), 0) FROM sinapses AS s WHERE s.origem = n.id) "
    "+ (SELECT COALESCE(SUM(s.ocorrencias), 0) FROM sinapses AS s WHERE s.destino = n.id) AS peso "
    "FROM nos AS n LEFT JOIN arquivos AS a ON a.id = n.arquivo_id "
    "WHERE n.tipo = 'documento' AND n.id NOT IN (SELECT value FROM json_each(?2))) "
    "ORDER BY peso DESC, grau DESC, id LIMIT ?1"
)
# Perfil do vault para sugerir assuntos (gate J, J7): três listas cruas, agregadas em Python.
_SQL_PERFIL_DOCUMENTOS: Final = (
    "SELECT n.id, a.caminho FROM nos AS n JOIN arquivos AS a ON a.id = n.arquivo_id "
    "WHERE n.tipo = 'documento' ORDER BY n.id LIMIT ?1"
)
_SQL_PERFIL_CITACOES: Final = (
    "SELECT s.origem, s.destino FROM sinapses AS s JOIN nos AS d ON d.id = s.destino "
    "WHERE s.tipo = 'cita' AND d.tipo = 'norma' ORDER BY s.origem, s.destino LIMIT ?1"
)
_SQL_PERFIL_TAGS: Final = (
    "SELECT s.origem, t.titulo FROM sinapses AS s JOIN nos AS t ON t.id = s.destino "
    "WHERE s.tipo = 'marcado_com' AND t.tipo = 'tag' ORDER BY s.origem, t.titulo LIMIT ?1"
)
_SQL_PERFIL_NORMAS: Final = (
    "SELECT id, titulo FROM nos WHERE tipo = 'norma' AND id IN (SELECT value FROM json_each(?1))"
)
_SQL_PASTAS_DOS_NOS: Final = (
    "SELECT n.id, a.caminho FROM nos AS n JOIN arquivos AS a ON a.id = n.arquivo_id "
    "WHERE n.id IN (SELECT value FROM json_each(?1))"
)
_SQL_AVISOS: Final = (
    "SELECT codigo, SUM(contagem) FROM diagnosticos GROUP BY codigo ORDER BY codigo"
)


# --- resultados --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Pagina(Generic[T]):
    itens: tuple[T, ...]
    proxima_pagina: str | None  # cursor opaco; None quando não há mais itens
    limite_aplicado: int  # pedido acima do teto é reduzido ao teto


@dataclass(frozen=True, slots=True)
class ResultadoBusca:
    id: str
    tipo: TipoNo
    titulo: str
    nota: str | None  # caminho da nota no vault; None para entidade compartilhada
    ancora: str | None
    trecho: str  # snippet do FTS, até 200 caracteres
    pontuacao: float  # BM25 negado: maior = mais relevante


@dataclass(frozen=True, slots=True)
class PaginaNota:
    id: str
    titulo: str
    caminho: str | None
    tipo: TipoNo
    tags: tuple[str, ...]
    texto: str  # até 4.000 caracteres por página
    proxima_pagina: str | None
    atributos: Mapping[str, str | int | tuple[str, ...]] = field(hash=False)


@dataclass(frozen=True, slots=True)
class NotaNoVault:
    """Onde está o arquivo de um nó; ``caminho`` é o do índice, sem limpeza nem corte."""

    id: str
    titulo: str
    tipo: TipoNo
    caminho: str | None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class NoSubgrafo:
    id: str
    tipo: TipoNo
    titulo: str
    distancia: int  # do nó central; 0 no subgrafo global
    grau: int  # sinapses incidentes
    peso: int  # soma das ocorrências das sinapses incidentes
    # pasta da nota no vault (POSIX, ``''`` = raiz), inclusive a da entidade; None se não há nota
    pasta: str | None = None


@dataclass(frozen=True, slots=True)
class ArestaSubgrafo:
    origem: str
    destino: str
    tipo: TipoAresta
    ocorrencias: int  # o peso (P1); a estrutura ``contem`` vale 1
    intensidade: float  # 0 a 1, ``intensidade(ocorrencias)``


@dataclass(frozen=True, slots=True)
class Subgrafo:
    centro: str | None
    nos: tuple[NoSubgrafo, ...]
    arestas: tuple[ArestaSubgrafo, ...]
    truncado: bool  # algum teto ou limite cortou o resultado
    proxima_pagina: str | None
    visitados: int  # nós visitados pela busca (teto: TETO_BFS_NOS)
    total_nos: int
    total_arestas: int
    geracao: int
    limite_aplicado: int

    @property
    def parcial(self) -> bool:
        """Nome do contrato web (``/api/grafo``) para ``truncado``."""
        return self.truncado


@dataclass(frozen=True, slots=True)
class EvidenciaPasso:
    nota: str  # caminho da nota onde a ocorrência está
    ancora: str | None
    inicio: int
    fim: int
    regra: str
    regra_versao: int


@dataclass(frozen=True, slots=True)
class Passo:
    origem: str  # a aresta como foi guardada
    destino: str
    tipo: TipoAresta
    invertido: bool  # a aresta aponta contra o sentido do caminho
    evidencia: EvidenciaPasso | None


@dataclass(frozen=True, slots=True)
class Caminho:
    origem: str
    destino: str
    passos: tuple[Passo, ...]
    visitados: int


@dataclass(frozen=True, slots=True)
class Relacionado:
    id: str
    titulo: str
    jaccard: float  # 4 casas
    compartilhadas: int  # |E(a) ∩ E(b)|


class ListaRelacionados(tuple[Relacionado, ...]):
    """``tuple`` de ``Relacionado`` que carrega o aviso ``truncado`` (candidatos cortados)."""

    truncado: bool

    def __new__(
        cls, itens: Iterable[Relacionado] = (), truncado: bool = False
    ) -> "ListaRelacionados":
        lista = super().__new__(cls, itens)
        lista.truncado = truncado
        return lista


@dataclass(frozen=True, slots=True)
class ResumoEntidade:
    id: str
    titulo: str
    documentos: int
    ocorrencias: int


@dataclass(frozen=True, slots=True)
class ResumoTag:
    id: str
    tag: str
    documentos: int


@dataclass(frozen=True, slots=True)
class IndiceInfo:
    esquema: int
    prometeu: str
    geracao: int


@dataclass(frozen=True, slots=True)
class Estatisticas:
    nos_por_tipo: Mapping[str, int]
    arestas_por_tipo: Mapping[str, int]
    arquivos: int
    avisos_por_codigo: Mapping[str, int]
    indice: IndiceInfo


@dataclass(frozen=True, slots=True)
class PastaMapa:
    pasta: str  # caminho POSIX relativo ao vault; ``''`` é a raiz
    notas: int


@dataclass(frozen=True, slots=True)
class MarcoMapa:
    """Documento central do mapa: onde ele está e quão ligado é."""

    id: str
    titulo: str
    caminho: str | None  # caminho da nota no vault, pronto para abrir sem busca
    grau: int
    peso: int


@dataclass(frozen=True, slots=True)
class MapaVault:
    """Orientação de uma chamada só: onde está cada coisa no vault e por onde começar."""

    pastas: tuple[PastaMapa, ...]
    total_pastas: int
    documentos: tuple[MarcoMapa, ...]
    entidades: Mapping[str, tuple[ResumoEntidade, ...]]
    tags: tuple[ResumoTag, ...]
    nos_por_tipo: Mapping[str, int]
    arquivos: int
    geracao: int


@dataclass(frozen=True, slots=True)
class PerfilVault:
    """Matéria-prima para sugerir assuntos: quem é cada documento, o que cita e como é marcado.

    ``citacoes`` e ``tags`` são por documento (id agregado); ``normas`` dá o título de cada
    norma citada, já no id base (``norma-lei-8078-1990``, sem artigo).
    """

    caminhos: Mapping[str, str]
    citacoes: Mapping[str, frozenset[str]]
    tags: Mapping[str, frozenset[str]]
    normas: Mapping[str, str]
    truncado: bool


@dataclass(frozen=True, slots=True)
class FiltroGrafo:
    tipos: frozenset[TipoNo] = frozenset()
    tipos_aresta: frozenset[TipoAresta] = frozenset()
    tag: str | None = None
    intensidade_min: float = 0.0
    foco: str | None = None
    saltos: int = SALTOS_VIZINHANCA_PADRAO


@runtime_checkable
class ConsultasGrafo(Protocol):
    """Contrato único de leitura do grafo (arquitetura 3.4); MCP e web só conhecem isto."""

    def buscar(
        self,
        consulta: str,
        *,
        tipos: frozenset[TipoNo] = frozenset(),
        tag: str | None = None,
        limite: int = LIMITE_BUSCA_PADRAO,
        cursor: str | None = None,
        prefixo: bool = False,
    ) -> Pagina[ResultadoBusca]: ...

    def ler_nota(self, id: str, *, cursor: str | None = None) -> PaginaNota: ...

    def localizar_nota(self, id: str) -> NotaNoVault: ...

    def notas_no_vault(self) -> tuple[NotaNoVault, ...]: ...

    def vizinhanca(
        self,
        id: str,
        *,
        saltos: int = SALTOS_VIZINHANCA_PADRAO,
        tipos_aresta: frozenset[TipoAresta] = frozenset(),
        limite: int = LIMITE_VIZINHANCA_PADRAO,
        cursor: str | None = None,
    ) -> Subgrafo: ...

    def caminho(
        self, origem: str, destino: str, *, saltos_max: int = SALTOS_CAMINHO_PADRAO
    ) -> Caminho | None: ...

    def relacionados(self, id_documento: str, *, limite: int = 10) -> tuple[Relacionado, ...]: ...

    def listar_entidades(
        self,
        tipo: TipoNo,
        *,
        prefixo: str | None = None,
        ordem: str = "peso",
        limite: int = LIMITE_LISTA_PADRAO,
        cursor: str | None = None,
    ) -> Pagina[ResumoEntidade]: ...

    def listar_tags(
        self, *, limite: int = LIMITE_LISTA_PADRAO, cursor: str | None = None
    ) -> Pagina[ResumoTag]: ...

    def estatisticas(self) -> Estatisticas: ...

    def mapa(
        self, *, documentos: int = LIMITE_MAPA_DOCUMENTOS_PADRAO, entidades: int = 5
    ) -> MapaVault: ...

    def subgrafo(
        self, filtro: FiltroGrafo, *, limite_nos: int = LIMITE_NOS_GRAFO_PADRAO
    ) -> Subgrafo: ...


# --- intensidade (P1) --------------------------------------------------------------------------


def intensidade(ocorrencias: int) -> float:
    """``round(min(1, log2(1 + n) / log2(1 + 64)), 3)``: teto fixo, sem depender do resto."""
    if isinstance(ocorrencias, bool) or not isinstance(ocorrencias, int) or ocorrencias < 1:
        raise ValueError("As ocorrências de uma sinapse são um inteiro positivo.")
    razao = math.log2(1 + ocorrencias) / math.log2(1 + TETO_INTENSIDADE_OCORRENCIAS)
    return round(min(1.0, razao), 3)


def _ocorrencias_minimas(intensidade_min: float) -> int:
    """Menor número de ocorrências cuja intensidade (3 casas) alcança ``intensidade_min``."""
    for ocorrencias in range(1, TETO_INTENSIDADE_OCORRENCIAS + 1):
        if intensidade(ocorrencias) >= intensidade_min:
            return ocorrencias
    return TETO_INTENSIDADE_OCORRENCIAS


# --- validação ---------------------------------------------------------------------------------


def _invalido(mensagem: str) -> InputError:
    return InputError("QUERY_INVALID", mensagem)


def _cursor_invalido() -> InputError:
    return InputError("QUERY_CURSOR_INVALID", _MENSAGEM_CHAVE)


def _validar_id(valor: object) -> str:
    if not isinstance(valor, str) or len(valor) > _MAX_ID or not _ID.fullmatch(valor):
        raise _invalido("O id informado não tem o formato de um id de nó do grafo.")
    return valor


def _validar_inteiro(valor: object, minimo: int, maximo: int, mensagem: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or not minimo <= valor <= maximo:
        raise _invalido(mensagem)
    return valor


def _validar_limite(valor: object, teto: int) -> int:
    """Inteiro >= 1; acima do teto, reduzido ao teto."""
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
        raise _invalido("O limite deve ser um inteiro maior ou igual a 1.")
    return min(valor, teto)


def _sem_controles(texto: str) -> bool:
    return not any(unicodedata.category(c).startswith("C") for c in texto)


def _validar_texto_livre(valor: object, maximo: int, nome: str) -> str:
    if not isinstance(valor, str):
        raise _invalido(f"{nome} deve ser um texto.")
    texto = unicodedata.normalize("NFC", valor).strip()
    if not texto or len(texto) > maximo or not _sem_controles(texto):
        raise _invalido(f"{nome} é inválido (vazio, longo demais ou com caracteres de controle).")
    return texto


def _validar_tag(tag: object) -> str | None:
    return None if tag is None else _validar_texto_livre(tag, MAX_TITULO, "O filtro de tag")


def _validar_prefixo(prefixo: object) -> str | None:
    if prefixo is None:
        return None
    if not isinstance(prefixo, str) or not prefixo or len(prefixo) > MAX_CONSULTA_CARACTERES:
        raise _invalido("O prefixo é inválido (vazio ou longo demais).")
    if not _sem_controles(prefixo):
        raise _invalido("O prefixo tem caracteres de controle.")
    return unicodedata.normalize("NFC", prefixo)


E = TypeVar("E", TipoNo, TipoAresta)


def _como_enum(enum: type[E], itens: object, nome: str) -> list[E]:
    if not isinstance(itens, (frozenset, set, list, tuple)):
        raise _invalido(f"{nome} deve ser um conjunto.")
    try:
        return sorted({enum(item) for item in itens})
    except ValueError:
        raise _invalido(f"{nome} tem um valor fora da ontologia.") from None


def _tipos_no(tipos: object) -> list[TipoNo]:
    return _como_enum(TipoNo, tipos, "O filtro de tipos")


def _tipos_aresta(tipos: object) -> list[TipoAresta]:
    return _como_enum(TipoAresta, tipos, "O filtro de tipos de aresta")


def _compilar_fts5(consulta: str, *, prefixo: bool = False) -> str:
    """Compila o texto do usuário para o ``MATCH`` do FTS5 (ameaça T5).

    Divide em termos (espaço em branco), cita cada um entre aspas duplas dobrando as aspas
    internas e junta com espaço (AND implícito). Operadores (``OR``, ``NOT``, ``NEAR(``, ``*``,
    ``^``, ``:``, ``-``) viram texto literal. Só recusa consulta vazia, com mais de 16 termos ou
    com mais de 200 caracteres; a mensagem nunca repete a consulta. Com ``prefixo``, o último
    termo também casa com palavras que começam por ele (busca enquanto se digita); o ``*`` é
    posto aqui, fora das aspas, e nunca vem do texto.
    """
    if not isinstance(consulta, str):
        raise _invalido("A consulta deve ser um texto.")
    if len(consulta) > MAX_CONSULTA_CARACTERES:
        raise _invalido(f"A consulta passa de {MAX_CONSULTA_CARACTERES} caracteres.")
    termos = consulta.split()
    if not termos:
        raise _invalido("A consulta está vazia.")
    if len(termos) > MAX_TERMOS_CONSULTA:
        raise _invalido(f"A consulta tem mais de {MAX_TERMOS_CONSULTA} termos.")
    compilada = " ".join('"' + termo.replace('"', '""') + '"' for termo in termos)
    return compilada + "*" if prefixo else compilada


# --- texto de saída ----------------------------------------------------------------------------


def _como_texto(valor: object) -> str:
    if isinstance(valor, str):
        return valor
    return "" if valor is None else str(valor)


def _limpar_linha(valor: object, maximo: int) -> str:
    """Uma linha sem controles nem formatos invisíveis, com espaços colapsados e no teto."""
    pedacos: list[str] = []
    for caractere in _como_texto(valor):
        categoria = unicodedata.category(caractere)
        if caractere.isspace() or categoria in ("Cc", "Zl", "Zp"):
            pedacos.append(" ")
        elif not categoria.startswith("C"):
            pedacos.append(caractere)
    texto = " ".join("".join(pedacos).split())
    return texto if len(texto) <= maximo else texto[: maximo - 1] + "…"


def _limpar_texto(valor: object) -> str:
    """Texto de nota: mantém ``\\n`` e ``\\t``; remove os demais controles e formatos."""
    return "".join(
        c
        for c in _como_texto(valor)
        if c in _ESPACOS_DA_NOTA or not unicodedata.category(c).startswith("C")
    )


def _ancora_de(trecho_origem: str) -> str | None:
    resto = trecho_origem.partition("#")[2].lstrip("^")
    return resto or None


def _atributos(bruto: object) -> dict[str, str | int | tuple[str, ...]]:
    """Só str, int e lista de str entram (o índice pode ter sido adulterado)."""
    try:
        dados = json.loads(_como_texto(bruto))
    except (ValueError, RecursionError):
        return {}
    if not isinstance(dados, dict):
        return {}
    saida: dict[str, str | int | tuple[str, ...]] = {}
    for chave in sorted(dados):
        valor = dados[chave]
        if isinstance(valor, bool):
            continue
        if isinstance(valor, str):
            saida[_limpar_linha(chave, MAX_TITULO)] = _limpar_linha(valor, MAX_TITULO)
        elif isinstance(valor, int):
            saida[_limpar_linha(chave, MAX_TITULO)] = valor
        elif isinstance(valor, list) and all(isinstance(i, str) for i in valor):
            saida[_limpar_linha(chave, MAX_TITULO)] = tuple(
                _limpar_linha(i, MAX_TITULO) for i in valor
            )
    return saida


# --- sessão, prazo e transação -----------------------------------------------------------------


class _Sessao(threading.local):
    """Estado de uma thread: a conexão (``sqlite3`` não a compartilha) e o prazo corrente."""

    conexao: sqlite3.Connection | None = None
    identidade: tuple[int, int] | None = None
    fim: float = math.inf
    estourou: bool = False


def _estouro(prazo_s: float) -> GraphIndexError:
    return GraphIndexError("QUERY_TIMEOUT", f"A consulta passou do prazo de {prazo_s:g} s.")


class _Execucao:
    """Contexto de uma consulta: a conexão em transação, a geração e o relógio."""

    __slots__ = ("_prazo_s", "_sessao", "c", "geracao")

    def __init__(
        self, c: sqlite3.Connection, sessao: _Sessao, prazo_s: float, geracao: int
    ) -> None:
        self.c = c
        self.geracao = geracao
        self._sessao = sessao
        self._prazo_s = prazo_s

    def checar(self) -> None:
        if time.perf_counter() > self._sessao.fim:
            self._sessao.estourou = True
            raise _estouro(self._prazo_s)


def _vigiar(sessao: _Sessao) -> Callable[[], int]:
    def verificar() -> int:
        if time.perf_counter() > sessao.fim:
            sessao.estourou = True
            return 1  # interrompe o SQLite: a consulta vira QUERY_TIMEOUT
        return 0

    return verificar


def _geracao_de(conexao: sqlite3.Connection) -> int:
    linha = conexao.execute(_SQL_GERACAO).fetchone()
    try:
        return int(linha[0]) if linha is not None else 0
    except (TypeError, ValueError):
        raise GraphIndexError("INDEX_CORRUPT", _MENSAGEM_CORROMPIDO) from None


def _json_de(valores: Iterable[object]) -> str:
    return json.dumps(list(valores), ensure_ascii=True, separators=(",", ":"))


def _chave_do_cursor(cursor: object, consulta: str, geracao: int) -> str | None:
    if cursor is None:
        return None
    if not isinstance(cursor, str):
        raise _cursor_invalido()
    return str(decodificar_cursor(cursor, consulta, geracao_atual=geracao)["chave"])


def _inteiro_da_chave(texto: str) -> int:
    if not texto.isascii() or not texto.isdigit() or len(texto) > 18:
        raise _cursor_invalido()
    return int(texto)


def _inteiro_com_sinal(texto: str) -> int:
    return -_inteiro_da_chave(texto[1:]) if texto.startswith("-") else _inteiro_da_chave(texto)


def _id_da_chave(texto: str) -> str:
    if len(texto) > _MAX_ID or not _ID.fullmatch(texto):
        raise _cursor_invalido()
    return texto


# --- notas de entidade -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _NotasDeEntidade:
    """As notas geradas de entidade do índice, para trocar o nó de cada uma pelo da entidade."""

    entidade_de: dict[str, str] = field(default_factory=dict)  # id do documento → da entidade
    nota_de: dict[str, str] = field(default_factory=dict)  # o inverso
    caminho_de: dict[str, str] = field(default_factory=dict)  # id da entidade → caminho da nota
    # preenchidos por ``carregar_sinapses``: as sinapses das notas com a entidade no lugar da nota
    # e o que elas somam ao (peso, grau) que ``_pesos`` dá à entidade
    sinapses: list[tuple[str, str, str, int]] = field(default_factory=list)
    acrescimo: dict[str, tuple[int, int]] = field(default_factory=dict)

    def trocar(self, id_no: str) -> str | None:
        """O nó que aparece no lugar de ``id_no``: a entidade, ele mesmo, ou ``None`` se é uma
        seção ou um trecho de nota de entidade."""
        doc = id_agregado(id_no)
        if doc not in self.entidade_de:
            return id_no
        return self.entidade_de[doc] if id_no == doc else None

    def com_notas(self, ids: Iterable[str]) -> list[str]:
        """``ids`` mais as notas das entidades que estão entre eles."""
        lista = list(ids)
        return lista + [self.nota_de[i] for i in lista if i in self.nota_de]

    def carregar_sinapses(self, ex: _Execucao) -> None:
        """Passa as sinapses das notas para as entidades; a que ligaria uma entidade a ela mesma
        (a anotação cita a própria lei) sai. Não há soma a fazer com as sinapses da própria
        entidade: os tipos que saem de documento ou chegam a documento são outros."""
        ex.checar()
        linhas = ex.c.execute(_SQL_SINAPSES_DAS_NOTAS, (_json_de(self.entidade_de),)).fetchall()
        for origem, destino, tipo, ocorrencias in linhas:
            de, para = self.entidade_de.get(origem, origem), self.entidade_de.get(destino, destino)
            if de == para:
                if origem != destino:  # nota ↔ entidade: ``_pesos`` a contou na entidade
                    self._somar(de, -ocorrencias, -1)
                continue
            self.sinapses.append((de, para, tipo, ocorrencias))
            if de != origem:
                self._somar(de, ocorrencias, 1)
            if para != destino:
                self._somar(para, ocorrencias, 1)

    def _somar(self, entidade: str, peso: int, grau: int) -> None:
        antes = self.acrescimo.get(entidade, (0, 0))
        self.acrescimo[entidade] = (antes[0] + peso, antes[1] + grau)


def _ids_das_notas_de_entidade(ex: _Execucao) -> list[str]:
    ex.checar()
    return [doc for doc, _, _ in ex.c.execute(_SQL_NOTAS_DE_ENTIDADE, (None,)).fetchall()]


def _notas_de_entidade(ex: _Execucao) -> _NotasDeEntidade:
    ex.checar()
    notas = _NotasDeEntidade()
    for doc, caminho, _arquivo in ex.c.execute(_SQL_NOTAS_DE_ENTIDADE, (None,)).fetchall():
        entidade = id_da_entidade_pelo_caminho(_como_texto(caminho))
        if entidade is not None:
            notas.entidade_de[doc] = entidade
            notas.nota_de[entidade] = doc
            notas.caminho_de[entidade] = caminho
    return notas


# --- busca em largura --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _FiltroArestas:
    usa_tipos: int
    tipos_json: str
    min_ocorrencias: int
    contem: int  # 1: a estrutura ``contem`` também é atravessada


def _filtro_arestas(tipos: Sequence[TipoAresta], min_ocorrencias: int) -> _FiltroArestas:
    contem = (not tipos or TipoAresta.CONTEM in tipos) and min_ocorrencias <= 1
    return _FiltroArestas(
        1 if tipos else 0,
        _json_de(t.value for t in tipos),
        min_ocorrencias,
        1 if contem else 0,
    )


_FILTRO_CAMINHO: Final = _FiltroArestas(0, "[]", 0, 0)  # só sinapses: ``contem`` não é ponte


def _adjacentes(
    ex: _Execucao, fronteira: Sequence[str], filtro: _FiltroArestas, limite_linhas: int
) -> list[tuple[str, str]]:
    """Pares ``(a, b)`` distintos, ``a`` na fronteira e ``b`` vizinho (nos dois sentidos)."""
    ex.checar()
    linhas = ex.c.execute(
        _SQL_ADJACENTES,
        (
            _json_de(fronteira),
            filtro.usa_tipos,
            filtro.tipos_json,
            filtro.min_ocorrencias,
            filtro.contem,
            limite_linhas,
        ),
    ).fetchall()
    return [(a, b) for a, b in linhas if a != b]


@dataclass(slots=True)
class _Expansao:
    distancia: dict[str, int]
    ordem: list[tuple[int, str]]  # (distância, id): a ordem total da vizinhança
    corte: bool  # o teto de nós visitados cortou a busca


def _expandir(
    ex: _Execucao,
    centro: str,
    saltos: int,
    filtro: _FiltroArestas,
    *,
    depois: tuple[int, str] | None,
    parar_apos: int | None,
    notas: _NotasDeEntidade | None = None,
) -> _Expansao:
    """Busca em largura por níveis a partir de ``centro`` (até ``saltos``).

    Para ao fechar o nível em que já há ``parar_apos`` nós depois da chave ``depois`` (a página
    está decidida: níveis maiores só trazem chaves maiores). O teto de nós visitados corta pelos
    menores ids do nível, de forma determinística. Com ``notas``, a nota de entidade e a entidade
    contam como um nó só (o da entidade).
    """
    distancia: dict[str, int] = {centro: 0}
    fronteira = [centro]
    corte = False
    linhas_max = TETO_BFS_NOS * _FATOR_LINHAS
    for nivel in range(1, saltos + 1):
        if notas is None:
            pares = _adjacentes(ex, fronteira, filtro, linhas_max)
            achados = {b for _, b in pares}
        else:
            pares = _adjacentes(ex, notas.com_notas(fronteira), filtro, linhas_max)
            achados = {t for _, b in pares if (t := notas.trocar(b)) is not None}
        novos = sorted(achados - distancia.keys())
        folga = max(TETO_BFS_NOS - len(distancia), 0)
        if len(novos) > folga:
            novos = novos[:folga]
            corte = True
        if len(pares) >= linhas_max:
            corte = True
        for id_no in novos:
            distancia[id_no] = nivel
        fronteira = novos
        if corte or not novos:
            break
        if parar_apos is not None:
            depois_da_chave = sum(
                1 for i, d in distancia.items() if depois is None or (d, i) > depois
            )
            if depois_da_chave >= parar_apos:
                break
    return _Expansao(distancia, sorted((d, i) for i, d in distancia.items()), corte)


_NORMA_BASE: Final = re.compile(r"norma-(?:constituicao-1988|[a-z]+(?:-[a-z]+)*-\d+-\d{4})")


def _norma_base(id_no: str) -> str | None:
    """``norma-lei-13709-2018-art-7-paragrafo-1`` → ``norma-lei-13709-2018``."""
    achado = _NORMA_BASE.match(id_no)
    return None if achado is None else achado.group(0)


def _pasta_de(caminho: object) -> str:
    texto = _como_texto(caminho)
    corte = texto.rfind("/")
    return "" if corte < 0 else _limpar_linha(texto[:corte], MAX_TITULO)


def _com_pastas(ex: "_Execucao", sub: Subgrafo, notas: _NotasDeEntidade) -> Subgrafo:
    """Preenche ``pasta`` de cada nó com arquivo ou, na entidade, com a pasta da nota dela."""
    if not sub.nos:
        return sub
    caminhos = {n.id: notas.caminho_de[n.id] for n in sub.nos if n.id in notas.caminho_de}
    caminhos.update(
        ex.c.execute(_SQL_PASTAS_DOS_NOS, (_json_de(n.id for n in sub.nos),)).fetchall()
    )
    if not caminhos:
        return sub
    nos = tuple(
        n if n.id not in caminhos else replace(n, pasta=_pasta_de(caminhos[n.id])) for n in sub.nos
    )
    return replace(sub, nos=nos)


def _nos_por_id(ex: _Execucao, ids: Sequence[str]) -> dict[str, tuple[str, str]]:
    ex.checar()
    linhas = ex.c.execute(_SQL_NOS_POR_ID, (_json_de(ids),)).fetchall()
    return {id_no: (tipo, titulo) for id_no, tipo, titulo in linhas}


def _pesos(ex: _Execucao, ids: Sequence[str]) -> dict[str, tuple[int, int]]:
    """``id -> (peso, grau)``: soma das ocorrências e número das sinapses incidentes."""
    ex.checar()
    linhas = ex.c.execute(_SQL_PESOS, (_json_de(ids),)).fetchall()
    return {id_no: (int(peso), int(grau)) for id_no, peso, grau in linhas}


def _arestas_entre(
    ex: _Execucao,
    de: Sequence[str],
    para: Sequence[str],
    filtro: _FiltroArestas,
    limite: int,
) -> tuple[tuple[ArestaSubgrafo, ...], bool]:
    """Arestas com um extremo em ``de`` e o outro em ``para``; devolve também se cortou."""
    ex.checar()
    linhas = ex.c.execute(
        _SQL_ARESTAS_ENTRE,
        (
            _json_de(de),
            _json_de(para),
            filtro.usa_tipos,
            filtro.tipos_json,
            filtro.min_ocorrencias,
            filtro.contem,
            limite + 1,
        ),
    ).fetchall()
    arestas = tuple(
        ArestaSubgrafo(origem, destino, TipoAresta(tipo), int(peso), intensidade(int(peso)))
        for origem, destino, tipo, peso in linhas[:limite]
    )
    return arestas, len(linhas) > limite


def _arestas_do_subgrafo(
    ex: _Execucao, ids: Sequence[str], filtro: _FiltroArestas, notas: _NotasDeEntidade
) -> tuple[tuple[ArestaSubgrafo, ...], bool]:
    """Arestas entre ``ids``, mais as das notas de entidade, já passadas para as entidades."""
    arestas, cortou = _arestas_entre(ex, ids, ids, filtro, _MAX_ARESTAS_GRAFO)
    presentes = set(ids)
    tipos = set(json.loads(filtro.tipos_json))
    das_notas = [
        ArestaSubgrafo(origem, destino, TipoAresta(tipo), n, intensidade(n))
        for origem, destino, tipo, n in notas.sinapses
        if origem in presentes
        and destino in presentes
        and (not filtro.usa_tipos or tipo in tipos)
        and n >= filtro.min_ocorrencias
    ]
    if not das_notas:
        return arestas, cortou
    todas = sorted((*arestas, *das_notas), key=lambda a: (a.origem, a.destino, a.tipo.value))
    return tuple(todas[:_MAX_ARESTAS_GRAFO]), cortou or len(todas) > _MAX_ARESTAS_GRAFO


def _pesos_do_subgrafo(
    ex: _Execucao, ids: Sequence[str], notas: _NotasDeEntidade
) -> dict[str, tuple[int, int]]:
    """``_pesos`` com as sinapses da nota de entidade somadas às da entidade."""
    pesos = _pesos(ex, ids)
    for i in ids:
        if i in notas.acrescimo:
            peso, grau = pesos.get(i, (0, 0))
            pesos[i] = (peso + notas.acrescimo[i][0], grau + notas.acrescimo[i][1])
    return pesos


class _Lado:
    """Um lado da busca bidirecional: distâncias, fronteira e predecessores (mais perto da raiz)."""

    __slots__ = ("distancia", "fronteira", "nivel", "pred")

    def __init__(self, raiz: str) -> None:
        self.distancia: dict[str, int] = {raiz: 0}
        self.fronteira: list[str] = [raiz]
        self.nivel = 0
        self.pred: dict[str, set[str]] = {}


def _fecho(inicio: Iterable[str], pred: Mapping[str, set[str]]) -> set[str]:
    visto = set(inicio)
    pilha = list(visto)
    while pilha:
        for x in pred.get(pilha.pop(), ()):
            if x not in visto:
                visto.add(x)
                pilha.append(x)
    return visto


def _bfs_bidirecional(
    ex: _Execucao, origem: str, destino: str, saltos_max: int
) -> tuple[list[str], int] | None:
    """Sequência de ids do caminho mínimo lexicograficamente menor e nós visitados, ou ``None``."""
    frente, tras = _Lado(origem), _Lado(destino)
    linhas_max = TETO_BFS_NOS * _FATOR_LINHAS
    while frente.nivel + tras.nivel < saltos_max and frente.fronteira and tras.fronteira:
        lado, outro = (
            (frente, tras) if len(frente.fronteira) <= len(tras.fronteira) else (tras, frente)
        )
        pares = _adjacentes(ex, lado.fronteira, _FILTRO_CAMINHO, linhas_max)
        novos = sorted({y for _, y in pares if y not in lado.distancia})
        folga = max(TETO_BFS_NOS - len(frente.distancia) - len(tras.distancia), 0)
        corte = len(pares) >= linhas_max
        if len(novos) > folga:
            novos, corte = novos[:folga], True
        conjunto = set(novos)
        for x, y in pares:
            if y in conjunto:
                lado.pred.setdefault(y, set()).add(x)
        lado.nivel += 1
        for y in novos:
            lado.distancia[y] = lado.nivel
        lado.fronteira = novos
        if any(y in outro.distancia for y in novos):
            return _reconstruir(frente, tras, origem), len(frente.distancia) + len(tras.distancia)
        if corte:
            logger.debug("caminho: teto de nós visitados atingido (%d)", TETO_BFS_NOS)
            return None
    return None


def _reconstruir(frente: _Lado, tras: _Lado, origem: str) -> list[str]:
    """Caminho mínimo lexicograficamente menor, dado o encontro dos dois lados.

    Com os dois lados expandidos por níveis completos até ``a`` e ``b`` (``a + b`` = comprimento
    do caminho mínimo), os nós de encontro são os do nível ``a`` da frente que estão no nível
    ``b`` de trás. Os nós que estão em algum caminho mínimo, do lado da frente, são os
    ancestrais deles; do lado de trás, todo predecessor já serve (continua até o destino em
    ``distância - 1`` passos). Em cada posição escolhe-se o menor id entre os que continuam.
    """
    encontro = [
        y
        for y, d in frente.distancia.items()
        if d == frente.nivel and tras.distancia.get(y) == tras.nivel
    ]
    sucessores: dict[str, set[str]] = {}
    for y in _fecho(encontro, frente.pred):
        for x in frente.pred.get(y, ()):
            sucessores.setdefault(x, set()).add(y)
    atual = origem
    sequencia = [atual]
    for _ in range(frente.nivel):
        atual = min(sucessores[atual])
        sequencia.append(atual)
    for _ in range(tras.nivel):
        atual = min(tras.pred[atual])
        sequencia.append(atual)
    return sequencia


# --- a classe ----------------------------------------------------------------------------------


class ConsultasSQLite:
    """``ConsultasGrafo`` sobre o índice SQLite, somente leitura (ver o docstring do módulo)."""

    def __init__(self, db: Path | str, *, prazo_s: float = PRAZO_CONSULTA_MCP_S) -> None:
        if (
            isinstance(prazo_s, bool)
            or not isinstance(prazo_s, (int, float))
            or not math.isfinite(prazo_s)
            or prazo_s <= 0
        ):
            raise ValueError("O prazo da consulta deve ser um número positivo e finito.")
        self._db = Path(db)
        self._prazo_s = float(prazo_s)
        self._sessao = _Sessao()
        self._verificada: tuple[int, int] | None = None  # identidade já passada pelo quick_check
        self._conexao_da_thread()  # falha cedo: INDEX_MISSING, INDEX_OUTDATED, INDEX_CORRUPT

    # --- conexão ---

    def fechar(self) -> None:
        """Fecha a conexão desta thread; a próxima consulta a reabre."""
        sessao = self._sessao
        if sessao.conexao is not None:
            try:
                sessao.conexao.close()
            finally:
                sessao.conexao = None
                sessao.identidade = None

    def __enter__(self) -> "ConsultasSQLite":
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    def _identidade_do_arquivo(self) -> tuple[int, int]:
        try:
            info = self._db.stat()
        except OSError:
            raise GraphIndexError("INDEX_MISSING", _MENSAGEM_AUSENTE) from None
        if not stat.S_ISREG(info.st_mode):
            raise GraphIndexError("INDEX_MISSING", _MENSAGEM_AUSENTE)
        if info.st_size == 0 and not _tem_wal(self._db):
            raise GraphIndexError("INDEX_MISSING", _MENSAGEM_AUSENTE)
        return (info.st_dev, info.st_ino)

    def _conexao_da_thread(self) -> sqlite3.Connection:
        identidade = self._identidade_do_arquivo()
        sessao = self._sessao
        if sessao.conexao is not None and sessao.identidade == identidade:
            return sessao.conexao
        self.fechar()  # o arquivo foi trocado (reconstrução): reabre
        conexao = self._abrir(identidade)
        conexao.isolation_level = None  # transação manual: BEGIN/ROLLBACK de cada consulta
        conexao.set_progress_handler(_vigiar(sessao), _PASSOS_PROGRESSO)
        sessao.conexao, sessao.identidade = conexao, identidade
        self._verificada = identidade
        return conexao

    def _abrir(self, identidade: tuple[int, int]) -> sqlite3.Connection:
        try:
            conexao = abrir_leitura(self._db, verificar_integridade=self._verificada != identidade)
        except GraphIndexError as erro:
            if erro.code == "INDEX_CORRUPT" and self._outro_esquema():
                raise GraphIndexError("INDEX_OUTDATED", _MENSAGEM_DESATUALIZADO) from erro
            raise
        except sqlite3.OperationalError as erro:
            if getattr(erro, "sqlite_errorcode", None) == sqlite3.SQLITE_CANTOPEN:
                raise GraphIndexError("INDEX_MISSING", _MENSAGEM_AUSENTE) from None
            raise
        try:
            versao = conexao.execute("PRAGMA user_version").fetchone()[0]
            linha = conexao.execute(_SQL_VERSAO_META).fetchone()
            if versao != ESQUEMA_VERSAO or linha is None or linha[0] != str(ESQUEMA_VERSAO):
                raise GraphIndexError("INDEX_OUTDATED", _MENSAGEM_DESATUALIZADO)
        except BaseException:
            conexao.close()
            raise
        return conexao

    def _outro_esquema(self) -> bool:
        """``user_version`` diferente do esperado (lê só o cabeçalho, sem confiar no esquema)."""
        try:
            conexao = sqlite3.connect(self._db.resolve().as_uri() + "?mode=ro", uri=True)
        except sqlite3.Error:
            return False
        try:
            return bool(conexao.execute("PRAGMA user_version").fetchone()[0] != ESQUEMA_VERSAO)
        except sqlite3.Error:
            return False
        finally:
            conexao.close()

    @contextmanager
    def _consulta(self) -> Iterator[_Execucao]:
        conexao = self._conexao_da_thread()
        sessao = self._sessao
        sessao.estourou = False
        sessao.fim = time.perf_counter() + self._prazo_s
        try:
            conexao.execute("BEGIN")
            try:
                yield _Execucao(conexao, sessao, self._prazo_s, _geracao_de(conexao))
            finally:
                if conexao.in_transaction:
                    try:
                        conexao.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
        except sqlite3.DatabaseError as erro:
            traduzida = self._traduzir(erro)
            if traduzida is None:
                raise
            raise traduzida from None
        finally:
            sessao.fim = math.inf

    def _traduzir(self, erro: sqlite3.DatabaseError) -> GraphIndexError | None:
        if self._sessao.estourou:
            return _estouro(self._prazo_s)
        codigo = getattr(erro, "sqlite_errorcode", None)
        if isinstance(codigo, int) and (codigo & 0xFF) in (
            sqlite3.SQLITE_CORRUPT,
            sqlite3.SQLITE_NOTADB,
        ):
            return GraphIndexError("INDEX_CORRUPT", _MENSAGEM_CORROMPIDO)
        return None

    # --- consultas ---

    def buscar(
        self,
        consulta: str,
        *,
        tipos: frozenset[TipoNo] = frozenset(),
        tag: str | None = None,
        limite: int = LIMITE_BUSCA_PADRAO,
        cursor: str | None = None,
        prefixo: bool = False,
    ) -> Pagina[ResultadoBusca]:
        """BM25 com ``snippet``, filtros de tipo e tag, paginação por chave (pontuação, id).

        ``prefixo`` faz o último termo casar com o começo das palavras.
        """
        match = _compilar_fts5(consulta, prefixo=prefixo)
        tipos_validos = _tipos_no(tipos)
        tag_valida = _validar_tag(tag)
        aplicado = _validar_limite(limite, MAX_LIMITE_BUSCA)
        vinculo = hash_consulta(
            "buscar", match=match, tipos=[t.value for t in tipos_validos], tag=tag_valida
        )
        with self._consulta() as ex:
            chave = _chave_do_cursor(cursor, vinculo, ex.geracao)
            # a entidade já aparece por ela mesma; com filtro de tag, não: a tag é da nota dela
            repetidas = _ids_das_notas_de_entidade(ex) if tag_valida is None else []
            pontuacao_cursor: float | None = None
            id_cursor = ""
            if chave is not None:
                pontuacao_cursor, id_cursor = _chave_da_busca(chave)
            linhas = ex.c.execute(
                _SQL_BUSCA,
                (
                    match,
                    1 if tipos_validos else 0,
                    _json_de(t.value for t in tipos_validos),
                    tag_valida,
                    pontuacao_cursor,
                    id_cursor,
                    aplicado + 1,
                    _json_de(repetidas),
                ),
            ).fetchall()
            ex.checar()
            itens: list[ResultadoBusca] = []
            for rid, id_no, tipo, titulo, ancora, caminho, pontuacao in linhas[:aplicado]:
                ex.checar()
                trecho = ex.c.execute(_SQL_SNIPPET, (match, rid)).fetchone()
                itens.append(
                    ResultadoBusca(
                        id=id_no,
                        tipo=TipoNo(tipo),
                        titulo=_limpar_linha(titulo, MAX_TITULO),
                        nota=None if caminho is None else _limpar_linha(caminho, MAX_TITULO),
                        ancora=None if ancora is None else _limpar_linha(ancora, MAX_TITULO),
                        trecho=_limpar_linha(
                            None if trecho is None else trecho[0], MAX_TRECHO_BUSCA
                        ),
                        pontuacao=-float(pontuacao),
                    )
                )
            proxima = None
            if len(linhas) > aplicado:
                ultimo = linhas[aplicado - 1]
                proxima = codificar_cursor(
                    consulta_sha256=vinculo,
                    geracao=ex.geracao,
                    chave=f"{float(ultimo[6])!r}|{ultimo[1]}",
                )
            return Pagina(tuple(itens), proxima, aplicado)

    def ler_nota(self, id: str, *, cursor: str | None = None) -> PaginaNota:
        """Texto do documento (trechos na ordem da nota) ou de um trecho, até 4.000 por página.

        Entidade com nota gerada: o caminho, as tags e o texto são os da nota dela (o que o índice
        lê dela é a seção do usuário).
        """
        id_no = _validar_id(id)
        vinculo = hash_consulta("ler_nota", id=id_no)
        with self._consulta() as ex:
            no = _no_ou_erro(ex, id_no)
            rid, tipo, titulo, arquivo_id, _ancora, atributos = no
            chave = _chave_do_cursor(cursor, vinculo, ex.geracao)
            rid_inicial, deslocamento = 0, 0
            if chave is not None:
                rid_inicial, deslocamento = _chave_da_leitura(chave)
            caminho = None
            doc, tipo_lido = id_agregado(id_no), tipo
            if arquivo_id is not None:
                linha = ex.c.execute(_SQL_CAMINHO_DO_ARQUIVO, (arquivo_id,)).fetchone()
                caminho = None if linha is None else _limpar_linha(linha[0], MAX_TITULO)
            elif (esperado := caminho_da_entidade(id_no)) is not None:
                nota = ex.c.execute(_SQL_NOTAS_DE_ENTIDADE, (esperado,)).fetchone()
                if nota is not None:
                    doc, caminho, arquivo_id = nota[0], _limpar_linha(nota[1], MAX_TITULO), nota[2]
                    tipo_lido = TipoNo.DOCUMENTO.value
            trechos = _leitor_de_trechos(ex, tipo_lido, rid, arquivo_id)
            texto, seguinte = _paginar_texto(ex, trechos, rid_inicial, deslocamento)
            proxima = None
            if seguinte is not None:
                proxima = codificar_cursor(
                    consulta_sha256=vinculo,
                    geracao=ex.geracao,
                    chave=f"{seguinte[0]}:{seguinte[1]}",
                )
            tags = tuple(
                _limpar_linha(t, MAX_TITULO)
                for (t,) in ex.c.execute(_SQL_TAGS_DO_DOCUMENTO, (doc, _MAX_TAGS_NOTA)).fetchall()
            )
            return PaginaNota(
                id=id_no,
                titulo=_limpar_linha(titulo, MAX_TITULO),
                caminho=caminho,
                tipo=TipoNo(tipo),
                tags=tags,
                texto=texto,
                proxima_pagina=proxima,
                atributos=_atributos(atributos),
            )

    def localizar_nota(self, id: str) -> NotaNoVault:
        """Arquivo, título e tags da nota de um nó (de seção e de trecho, a nota inteira).

        Na entidade, as tags são as da nota gerada dela; o ``caminho`` fica ``None``, porque o nó
        não tem arquivo (``web/leitor.py`` o deduz do id e trata a nota que saiu do disco).
        """
        id_no = _validar_id(id)
        with self._consulta() as ex:
            _rid, tipo, titulo, arquivo_id, _ancora, _atributos_ = _no_ou_erro(ex, id_no)
            linha, doc = None, id_agregado(id_no)
            if arquivo_id is not None:
                linha = ex.c.execute(_SQL_CAMINHO_DO_ARQUIVO, (arquivo_id,)).fetchone()
            elif (esperado := caminho_da_entidade(id_no)) is not None:
                gerada = ex.c.execute(_SQL_NOTAS_DE_ENTIDADE, (esperado,)).fetchone()
                doc = doc if gerada is None else gerada[0]
            tags = ex.c.execute(_SQL_TAGS_DO_DOCUMENTO, (doc, _MAX_TAGS_NOTA)).fetchall()
            return NotaNoVault(
                id_no,
                _limpar_linha(titulo, MAX_TITULO),
                TipoNo(tipo),
                None if linha is None else str(linha[0]),
                tuple(_limpar_linha(t, MAX_TITULO) for (t,) in tags),
            )

    def notas_no_vault(self) -> tuple[NotaNoVault, ...]:
        """Todas as notas do índice com o caminho, para resolver os links de uma nota aberta."""
        with self._consulta() as ex:
            ex.checar()
            return tuple(
                NotaNoVault(i, _limpar_linha(t, MAX_TITULO), TipoNo.DOCUMENTO, str(c))
                for i, t, c in ex.c.execute(_SQL_NOTAS_NO_VAULT)
            )

    def vizinhanca(
        self,
        id: str,
        *,
        saltos: int = SALTOS_VIZINHANCA_PADRAO,
        tipos_aresta: frozenset[TipoAresta] = frozenset(),
        limite: int = LIMITE_VIZINHANCA_PADRAO,
        cursor: str | None = None,
    ) -> Subgrafo:
        """Vizinhos até ``saltos`` (sinapses nos dois sentidos e estrutura ``contem``)."""
        centro = _validar_id(id)
        profundidade = _validar_inteiro(
            saltos, 1, MAX_SALTOS_VIZINHANCA, f"Os saltos devem ir de 1 a {MAX_SALTOS_VIZINHANCA}."
        )
        tipos = _tipos_aresta(tipos_aresta)
        aplicado = _validar_limite(limite, MAX_NOS_VIZINHANCA)
        vinculo = hash_consulta(
            "vizinhanca", id=centro, saltos=profundidade, tipos_aresta=[t.value for t in tipos]
        )
        with self._consulta() as ex:
            _no_ou_erro(ex, centro)
            chave = _chave_do_cursor(cursor, vinculo, ex.geracao)
            depois = None if chave is None else _chave_da_vizinhanca(chave)
            filtro = _filtro_arestas(tipos, 0)
            exp = _expandir(
                ex, centro, profundidade, filtro, depois=depois, parar_apos=aplicado + 1
            )
            restantes = [k for k in exp.ordem if depois is None or k > depois]
            pagina = restantes[:aplicado]
            proxima = None
            if len(restantes) > aplicado:
                proxima = codificar_cursor(
                    consulta_sha256=vinculo,
                    geracao=ex.geracao,
                    chave=f"{pagina[-1][0]}:{pagina[-1][1]}",
                )
            nos, arestas, cortou_arestas = self._montar_pagina(ex, exp, pagina, filtro)
            return Subgrafo(
                centro=centro,
                nos=nos,
                arestas=arestas,
                truncado=proxima is not None or exp.corte or cortou_arestas,
                proxima_pagina=proxima,
                visitados=len(exp.distancia),
                total_nos=len(exp.distancia),
                total_arestas=len(arestas),
                geracao=ex.geracao,
                limite_aplicado=aplicado,
            )

    def _montar_pagina(
        self,
        ex: _Execucao,
        exp: _Expansao,
        pagina: Sequence[tuple[int, str]],
        filtro: _FiltroArestas,
    ) -> tuple[tuple[NoSubgrafo, ...], tuple[ArestaSubgrafo, ...], bool]:
        if not pagina:
            return (), (), False
        ids = [i for _, i in pagina]
        dados = _nos_por_id(ex, ids)
        pesos = _pesos(ex, ids)
        nos = tuple(
            NoSubgrafo(
                id=i,
                tipo=TipoNo(dados[i][0]),
                titulo=_limpar_linha(dados[i][1], MAX_TITULO),
                distancia=d,
                grau=pesos.get(i, (0, 0))[1],
                peso=pesos.get(i, (0, 0))[0],
            )
            for d, i in pagina
            if i in dados
        )
        entregues = [i for d, i in exp.ordem if (d, i) <= pagina[-1]]
        arestas, cortou = _arestas_entre(ex, ids, entregues, filtro, _MAX_ARESTAS_PAGINA)
        return nos, arestas, cortou

    def caminho(
        self, origem: str, destino: str, *, saltos_max: int = SALTOS_CAMINHO_PADRAO
    ) -> Caminho | None:
        """Caminho mínimo, não dirigido, entre dois nós, com a evidência de cada passo."""
        de = _validar_id(origem)
        para = _validar_id(destino)
        saltos = _validar_inteiro(
            saltos_max, 1, MAX_SALTOS_CAMINHO, f"Os saltos devem ir de 1 a {MAX_SALTOS_CAMINHO}."
        )
        with self._consulta() as ex:
            _no_ou_erro(ex, de)
            _no_ou_erro(ex, para)
            if de == para:
                return Caminho(de, para, (), 1)
            achado = _bfs_bidirecional(ex, de, para, saltos)
            if achado is None:
                return None
            sequencia, visitados = achado
            passos = tuple(_passo(ex, a, b) for a, b in zip(sequencia, sequencia[1:], strict=False))
            return Caminho(de, para, passos, visitados)

    def relacionados(self, id_documento: str, *, limite: int = 10) -> tuple[Relacionado, ...]:
        """Documentos com entidades em comum, por Jaccard (4 casas), desempate por id."""
        doc = _validar_id(id_documento)
        aplicado = _validar_limite(limite, MAX_LIMITE_LISTA)
        if "#" in doc:  # seção e trecho nunca são documentos: nem chega ao banco
            raise _invalido("O id informado não é de um documento.")
        with self._consulta() as ex:
            tipo = _no_ou_erro(ex, doc)[1]
            if tipo != TipoNo.DOCUMENTO.value:
                raise _invalido("O id informado não é de um documento.")
            minhas = [e for (e,) in ex.c.execute(_SQL_ENTIDADES_DO_DOCUMENTO, (doc,)).fetchall()]
            if not minhas:
                return ListaRelacionados()
            ex.checar()
            candidatos = [
                c
                for (c,) in ex.c.execute(
                    _SQL_CANDIDATOS, (_json_de(minhas), doc, MAX_CANDIDATOS_RELACIONADOS + 1)
                ).fetchall()
            ]
            truncado = len(candidatos) > MAX_CANDIDATOS_RELACIONADOS
            candidatos = candidatos[:MAX_CANDIDATOS_RELACIONADOS]
            if not candidatos:
                return ListaRelacionados()
            ex.checar()
            deles: dict[str, set[str]] = {c: set() for c in candidatos}
            for candidato, entidade in ex.c.execute(
                _SQL_ENTIDADES_DOS_CANDIDATOS, (_json_de(candidatos),)
            ).fetchall():
                if candidato in deles:
                    deles[candidato].add(entidade)
            meu = set(minhas)
            pontuados: list[tuple[float, str, int]] = []
            for candidato, entidades in deles.items():
                em_comum = len(meu & entidades)
                if em_comum:
                    pontuados.append(
                        (round(em_comum / len(meu | entidades), 4), candidato, em_comum)
                    )
            pontuados.sort(key=lambda p: (-p[0], p[1]))
            escolhidos = pontuados[:aplicado]
            titulos = _nos_por_id(ex, [c for _, c, _ in escolhidos]) if escolhidos else {}
            return ListaRelacionados(
                (
                    Relacionado(c, _limpar_linha(titulos.get(c, ("", ""))[1], MAX_TITULO), j, n)
                    for j, c, n in escolhidos
                ),
                truncado,
            )

    def listar_entidades(
        self,
        tipo: TipoNo,
        *,
        prefixo: str | None = None,
        ordem: str = "peso",
        limite: int = LIMITE_LISTA_PADRAO,
        cursor: str | None = None,
    ) -> Pagina[ResumoEntidade]:
        """Entidades de um tipo, por peso (soma das ocorrências) ou por nome, com prefixo."""
        try:
            tipo_valido = TipoNo(tipo)
        except ValueError:
            raise _invalido("O tipo de entidade é inválido.") from None
        if tipo_valido not in _TIPOS_ENTIDADE_LISTAVEIS:
            raise _invalido("O tipo de entidade é inválido.")
        if ordem not in ("peso", "nome"):
            raise _invalido("A ordem deve ser 'peso' ou 'nome'.")
        inicio_prefixo = _validar_prefixo(prefixo)
        fim_prefixo = None if inicio_prefixo is None else inicio_prefixo + _LIMITE_PREFIXO
        aplicado = _validar_limite(limite, MAX_LIMITE_LISTA)
        vinculo = hash_consulta(
            "listar_entidades", tipo=tipo_valido.value, prefixo=inicio_prefixo, ordem=ordem
        )
        with self._consulta() as ex:
            chave = _chave_do_cursor(cursor, vinculo, ex.geracao)
            pesos_da_chave: dict[str, int] = {}
            if ordem == "peso":
                peso_cursor: int | None = None
                id_cursor = ""
                if chave is not None:
                    peso_cursor, id_cursor = _chave_da_lista(chave)
                linhas = ex.c.execute(
                    _SQL_ENTIDADES_POR_PESO,
                    (
                        tipo_valido.value,
                        inicio_prefixo,
                        fim_prefixo,
                        peso_cursor,
                        id_cursor,
                        aplicado + 1,
                    ),
                ).fetchall()
                base = [(i, t) for i, t, _ in linhas]
                pesos_da_chave.update({i: int(peso) for i, _, peso in linhas})
            else:
                id_do_cursor = None if chave is None else _id_da_chave(chave)
                linhas = ex.c.execute(
                    _SQL_ENTIDADES_POR_NOME,
                    (tipo_valido.value, inicio_prefixo, fim_prefixo, id_do_cursor, aplicado + 1),
                ).fetchall()
                base = [(i, t) for i, t in linhas]
            pagina = base[:aplicado]
            resumo = {
                i: (int(peso), int(docs))
                for i, peso, docs in ex.c.execute(
                    _SQL_RESUMO_DE_ENTIDADES, (_json_de(i for i, _ in pagina),)
                ).fetchall()
            }
            itens = tuple(
                ResumoEntidade(
                    i,
                    _limpar_linha(t, MAX_TITULO),
                    resumo.get(i, (0, 0))[1],
                    resumo.get(i, (0, 0))[0],
                )
                for i, t in pagina
            )
            proxima = None
            if len(base) > aplicado:
                ultimo = pagina[-1][0]
                chave_nova = f"{pesos_da_chave[ultimo]}|{ultimo}" if ordem == "peso" else ultimo
                proxima = codificar_cursor(
                    consulta_sha256=vinculo, geracao=ex.geracao, chave=chave_nova
                )
            return Pagina(itens, proxima, aplicado)

    def listar_tags(
        self, *, limite: int = LIMITE_LISTA_PADRAO, cursor: str | None = None
    ) -> Pagina[ResumoTag]:
        """Tags por número de documentos (desc.) e id."""
        aplicado = _validar_limite(limite, MAX_LIMITE_LISTA)
        vinculo = hash_consulta("listar_tags")
        with self._consulta() as ex:
            chave = _chave_do_cursor(cursor, vinculo, ex.geracao)
            docs_cursor: int | None = None
            id_cursor = ""
            if chave is not None:
                docs_cursor, id_cursor = _chave_da_lista(chave)
            linhas = ex.c.execute(_SQL_TAGS, (docs_cursor, id_cursor, aplicado + 1)).fetchall()
            pagina = linhas[:aplicado]
            itens = tuple(ResumoTag(i, _limpar_linha(t, MAX_TITULO), int(d)) for i, t, d in pagina)
            proxima = None
            if len(linhas) > aplicado:
                proxima = codificar_cursor(
                    consulta_sha256=vinculo,
                    geracao=ex.geracao,
                    chave=f"{pagina[-1][2]}|{pagina[-1][0]}",
                )
            return Pagina(itens, proxima, aplicado)

    def estatisticas(self) -> Estatisticas:
        with self._consulta() as ex:
            ex.checar()
            versao = ex.c.execute(_SQL_VERSAO_PROMETEU).fetchone()
            nos_por_tipo = {t: int(n) for t, n in ex.c.execute(_SQL_NOS_POR_TIPO).fetchall()}
            ex.checar()
            arestas_por_tipo = {
                t: int(n) for t, n in ex.c.execute(_SQL_ARESTAS_POR_TIPO).fetchall()
            }
            arquivos = int(ex.c.execute(_SQL_ARQUIVOS).fetchone()[0])
            ex.checar()
            avisos = {
                _limpar_linha(c, MAX_TITULO): int(n)
                for c, n in ex.c.execute(_SQL_AVISOS).fetchall()
            }
            ex.checar()
            return Estatisticas(
                nos_por_tipo=nos_por_tipo,
                arestas_por_tipo=arestas_por_tipo,
                arquivos=arquivos,
                avisos_por_codigo=avisos,
                indice=IndiceInfo(
                    esquema=ESQUEMA_VERSAO,
                    prometeu=_limpar_linha(None if versao is None else versao[0], MAX_TITULO),
                    geracao=ex.geracao,
                ),
            )

    def mapa(
        self, *, documentos: int = LIMITE_MAPA_DOCUMENTOS_PADRAO, entidades: int = 5
    ) -> MapaVault:
        """Mapa do vault: pastas, documentos centrais com caminho, entidades e tags de topo.

        É a primeira chamada de um agente: em vez de varrer o vault, ele sabe de saída em que
        pasta cada tipo de nota mora, quais documentos concentram as ligações (com o caminho do
        arquivo) e quais entidades e tags servem de porta de entrada para ``buscar`` e
        ``vizinhanca``. ``pastas`` e ``arquivos`` contam o que está no disco, inclusive as notas
        geradas de entidade; ``documentos`` e ``nos_por_tipo`` não as tratam como documentos.
        """
        n_docs = _validar_limite(documentos, MAX_MAPA_DOCUMENTOS)
        n_ent = _validar_inteiro(
            entidades,
            0,
            MAX_MAPA_ENTIDADES,
            f"O número de entidades por tipo deve ir de 0 a {MAX_MAPA_ENTIDADES}.",
        )
        with self._consulta() as ex:
            ex.checar()
            pastas = tuple(
                PastaMapa(_limpar_linha(p, MAX_TITULO), int(n))
                for p, n in ex.c.execute(_SQL_MAPA_PASTAS, (MAX_MAPA_PASTAS,)).fetchall()
            )
            total_pastas = int(ex.c.execute(_SQL_MAPA_TOTAL_PASTAS).fetchone()[0])
            geradas = _ids_das_notas_de_entidade(ex)
            ex.checar()
            marcos = tuple(
                MarcoMapa(
                    i,
                    _limpar_linha(t, MAX_TITULO),
                    None if c is None else _limpar_linha(c, MAX_TITULO),
                    int(g),
                    int(p),
                )
                for i, t, c, g, p in ex.c.execute(
                    _SQL_MAPA_DOCUMENTOS, (n_docs, _json_de(geradas))
                ).fetchall()
            )
            ex.checar()
            nos_por_tipo = {t: int(n) for t, n in ex.c.execute(_SQL_NOS_POR_TIPO).fetchall()}
            if geradas:
                nos_por_tipo[TipoNo.DOCUMENTO.value] -= len(geradas)
            arquivos = int(ex.c.execute(_SQL_ARQUIVOS).fetchone()[0])
            geracao = ex.geracao
        por_tipo: dict[str, tuple[ResumoEntidade, ...]] = {}
        if n_ent > 0:
            for tipo in sorted(_TIPOS_ENTIDADE_LISTAVEIS, key=lambda t: t.value):
                if nos_por_tipo.get(tipo.value, 0) == 0:
                    continue
                por_tipo[tipo.value] = self.listar_entidades(tipo, limite=n_ent).itens
        tags = self.listar_tags(limite=MAX_MAPA_TAGS).itens if nos_por_tipo.get("tag") else ()
        return MapaVault(
            pastas=pastas,
            total_pastas=total_pastas,
            documentos=marcos,
            entidades=por_tipo,
            tags=tags,
            nos_por_tipo=nos_por_tipo,
            arquivos=arquivos,
            geracao=geracao,
        )

    def perfil(self) -> PerfilVault:
        """Documentos (com caminho), normas que cada um cita e tags de cada um; tetos fixos."""
        with self._consulta() as ex:
            ex.checar()
            docs = ex.c.execute(_SQL_PERFIL_DOCUMENTOS, (MAX_PERFIL_LINHAS + 1,)).fetchall()
            ex.checar()
            cita = ex.c.execute(_SQL_PERFIL_CITACOES, (MAX_PERFIL_LINHAS + 1,)).fetchall()
            ex.checar()
            marcas = ex.c.execute(_SQL_PERFIL_TAGS, (MAX_PERFIL_LINHAS + 1,)).fetchall()
            truncado = any(len(x) > MAX_PERFIL_LINHAS for x in (docs, cita, marcas))
            citacoes: dict[str, set[str]] = {}
            for origem, destino in cita[:MAX_PERFIL_LINHAS]:
                base = _norma_base(_como_texto(destino))
                if base is not None:
                    citacoes.setdefault(id_agregado(_como_texto(origem)), set()).add(base)
            tags: dict[str, set[str]] = {}
            for origem, titulo in marcas[:MAX_PERFIL_LINHAS]:
                tags.setdefault(id_agregado(_como_texto(origem)), set()).add(
                    _limpar_linha(titulo, MAX_TITULO)
                )
            todas = sorted({n for ns in citacoes.values() for n in ns})
            ex.checar()
            titulos = {
                _como_texto(i): _limpar_linha(t, MAX_TITULO)
                for i, t in ex.c.execute(_SQL_PERFIL_NORMAS, (_json_de(todas),)).fetchall()
            }
        return PerfilVault(
            caminhos={_como_texto(i): _como_texto(c) for i, c in docs[:MAX_PERFIL_LINHAS]},
            citacoes={k: frozenset(v) for k, v in citacoes.items()},
            tags={k: frozenset(v) for k, v in tags.items()},
            normas={n: titulos.get(n, n.removeprefix("norma-")) for n in todas},
            truncado=truncado,
        )

    def subgrafo(
        self, filtro: FiltroGrafo, *, limite_nos: int = LIMITE_NOS_GRAFO_PADRAO
    ) -> Subgrafo:
        """Subgrafo para a web: global (maiores pesos primeiro) ou com ``foco`` e ``saltos``.

        A nota gerada de uma entidade não é um nó à parte: as ligações dela aparecem na entidade,
        e o ``foco`` nela vale pelo da entidade.
        """
        maximo = _validar_inteiro(
            limite_nos, 1, MAX_NOS_GRAFO, f"O limite de nós deve ir de 1 a {MAX_NOS_GRAFO}."
        )
        tipos = frozenset(_tipos_no(filtro.tipos))
        tipos_aresta = _tipos_aresta(filtro.tipos_aresta)
        tag = _validar_tag(filtro.tag)
        minimo = self._ocorrencias_minimas_do_filtro(filtro.intensidade_min)
        saltos = _validar_inteiro(
            filtro.saltos,
            1,
            MAX_SALTOS_VIZINHANCA,
            f"Os saltos devem ir de 1 a {MAX_SALTOS_VIZINHANCA}.",
        )
        foco = None if filtro.foco is None else _validar_id(filtro.foco)
        with self._consulta() as ex:
            notas = _notas_de_entidade(ex)
            universo = None if tag is None else _universo_da_tag(ex, tag)
            if universo is not None:
                universo = sorted({t for i in universo if (t := notas.trocar(i)) is not None})
            if foco is not None:
                _no_ou_erro(ex, foco)
                foco = _foco_exibido(ex, foco, notas)
            notas.carregar_sinapses(ex)
            if foco is None:
                sub = self._subgrafo_global(
                    ex, tipos, tipos_aresta, universo, minimo, maximo, notas
                )
            else:
                sub = self._subgrafo_com_foco(
                    ex, foco, saltos, tipos, tipos_aresta, universo, minimo, maximo, notas
                )
            return _com_pastas(ex, sub, notas)

    @staticmethod
    def _ocorrencias_minimas_do_filtro(valor: object) -> int:
        if (
            isinstance(valor, bool)
            or not isinstance(valor, (int, float))
            or not math.isfinite(valor)
            or not 0.0 <= valor <= 1.0
        ):
            raise _invalido("A intensidade mínima deve ficar entre 0 e 1.")
        return _ocorrencias_minimas(float(valor))

    def _subgrafo_global(
        self,
        ex: _Execucao,
        tipos: frozenset[TipoNo],
        tipos_aresta: Sequence[TipoAresta],
        universo: list[str] | None,
        minimo: int,
        maximo: int,
        notas: _NotasDeEntidade,
    ) -> Subgrafo:
        permitidos = sorted((tipos or _TIPOS_DO_GRAFO_GLOBAL) & _TIPOS_DO_GRAFO_GLOBAL)
        sem_nada = Subgrafo(None, (), (), False, None, 0, 0, 0, ex.geracao, maximo)
        if not permitidos or universo == []:
            return sem_nada
        linhas = ex.c.execute(
            _SQL_GRAFO_GLOBAL,
            (
                _json_de(t.value for t in permitidos),
                0 if universo is None else 1,
                _json_de(universo or ()),
                1 if tipos_aresta else 0,
                _json_de(t.value for t in tipos_aresta),
                minimo,
                maximo,
                _json_de(notas.entidade_de),
                _json_de(notas.sinapses),
            ),
        ).fetchall()
        if not linhas:
            return sem_nada
        total_nos, total_arestas = int(linhas[0][5]), int(linhas[0][6])
        nos = tuple(
            NoSubgrafo(i, TipoNo(t), _limpar_linha(titulo, MAX_TITULO), 0, int(grau), int(peso))
            for i, t, titulo, peso, grau, _tn, _ta in linhas
        )
        ids = [n.id for n in nos]
        filtro = _filtro_arestas(tipos_aresta, minimo)
        sem_estrutura = _FiltroArestas(
            filtro.usa_tipos, filtro.tipos_json, filtro.min_ocorrencias, 0
        )
        arestas, cortou = _arestas_do_subgrafo(ex, ids, sem_estrutura, notas)
        return Subgrafo(
            centro=None,
            nos=nos,
            arestas=arestas,
            truncado=total_nos > len(nos) or cortou,
            proxima_pagina=None,
            visitados=total_nos,
            total_nos=total_nos,
            total_arestas=total_arestas,
            geracao=ex.geracao,
            limite_aplicado=maximo,
        )

    def _subgrafo_com_foco(
        self,
        ex: _Execucao,
        foco: str,
        saltos: int,
        tipos: frozenset[TipoNo],
        tipos_aresta: Sequence[TipoAresta],
        universo: list[str] | None,
        minimo: int,
        maximo: int,
        notas: _NotasDeEntidade,
    ) -> Subgrafo:
        filtro = _filtro_arestas(tipos_aresta, minimo)
        exp = _expandir(ex, foco, saltos, filtro, depois=None, parar_apos=None, notas=notas)
        dados = _nos_por_id(ex, [i for _, i in exp.ordem])
        permitidos = None if universo is None else set(universo)
        candidatos = [
            (d, i)
            for d, i in exp.ordem
            if i in dados
            and (i == foco or not tipos or TipoNo(dados[i][0]) in tipos)
            and (i == foco or permitidos is None or i in permitidos or id_agregado(i) in permitidos)
        ]
        escolhidos = candidatos[:maximo]
        ids = [i for _, i in escolhidos]
        pesos = _pesos_do_subgrafo(ex, ids, notas) if ids else {}
        nos = tuple(
            NoSubgrafo(
                i,
                TipoNo(dados[i][0]),
                _limpar_linha(dados[i][1], MAX_TITULO),
                d,
                pesos.get(i, (0, 0))[1],
                pesos.get(i, (0, 0))[0],
            )
            for d, i in escolhidos
        )
        arestas, cortou = _arestas_do_subgrafo(ex, ids, filtro, notas)
        return Subgrafo(
            centro=foco,
            nos=nos,
            arestas=arestas,
            truncado=len(candidatos) > maximo or exp.corte or cortou,
            proxima_pagina=None,
            visitados=len(exp.distancia),
            total_nos=len(candidatos),
            total_arestas=len(arestas),
            geracao=ex.geracao,
            limite_aplicado=maximo,
        )


# --- apoio das consultas -----------------------------------------------------------------------


def _tem_wal(db: Path) -> bool:
    try:
        return os.stat(f"{db}-wal").st_size > 0
    except OSError:
        return False


def _no_ou_erro(ex: _Execucao, id_no: str) -> tuple[Any, ...]:
    ex.checar()
    linha = ex.c.execute(_SQL_NO, (id_no,)).fetchone()
    if linha is None:
        raise InputError("QUERY_NOT_FOUND", "Não existe nó com o id informado.")
    return tuple(linha)


def _foco_exibido(ex: _Execucao, foco: str, notas: _NotasDeEntidade) -> str:
    """O foco numa nota de entidade (ou numa parte dela) vale pela entidade; se a entidade não
    existe mais (nota órfã), a nota é mostrada como está: sai de ``notas``."""
    doc = id_agregado(foco)
    entidade = notas.entidade_de.get(doc)
    if entidade is None:
        return foco
    if ex.c.execute(_SQL_NO, (entidade,)).fetchone() is not None:
        return entidade
    del notas.entidade_de[doc], notas.nota_de[entidade], notas.caminho_de[entidade]
    return foco


def _universo_da_tag(ex: _Execucao, tag: str) -> list[str]:
    ex.checar()
    return [i for (i,) in ex.c.execute(_SQL_UNIVERSO_DA_TAG, (tag,)).fetchall()]


def _chave_da_busca(chave: str) -> tuple[float, str]:
    pontuacao, separador, id_no = chave.partition("|")
    try:
        valor = float(pontuacao)
    except ValueError:
        raise _cursor_invalido() from None
    if not separador or not math.isfinite(valor) or repr(valor) != pontuacao:
        raise _cursor_invalido()
    return valor, _id_da_chave(id_no)


def _chave_da_leitura(chave: str) -> tuple[int, int]:
    rid, separador, deslocamento = chave.partition(":")
    if not separador:
        raise _cursor_invalido()
    return _inteiro_da_chave(rid), _inteiro_da_chave(deslocamento)


def _chave_da_vizinhanca(chave: str) -> tuple[int, str]:
    distancia, separador, id_no = chave.partition(":")
    if not separador:
        raise _cursor_invalido()
    return _inteiro_da_chave(distancia), _id_da_chave(id_no)


def _chave_da_lista(chave: str) -> tuple[int, str]:
    numero, separador, id_no = chave.partition("|")
    if not separador:
        raise _cursor_invalido()
    return _inteiro_da_chave(numero), _id_da_chave(id_no)


def _leitor_de_trechos(
    ex: _Execucao, tipo: str, rid: int, arquivo_id: int | None
) -> Callable[[int, int], list[tuple[int, str]]]:
    """Fonte do texto de um nó: os trechos do documento, ou o texto do próprio nó."""

    def do_documento(rid_minimo: int, quantos: int) -> list[tuple[int, str]]:
        linhas = ex.c.execute(_SQL_TEXTO_DO_DOCUMENTO, (arquivo_id, rid_minimo, quantos))
        return [(int(r), _como_texto(texto)) for r, texto in linhas.fetchall()]

    def do_no(rid_minimo: int, quantos: int) -> list[tuple[int, str]]:
        del quantos
        linhas = ex.c.execute(_SQL_TEXTO_DO_NO, (rid, rid_minimo))
        return [(int(r), _como_texto(texto)) for r, texto in linhas.fetchall()]

    return do_documento if tipo == TipoNo.DOCUMENTO.value else do_no


def _paginar_texto(
    ex: _Execucao,
    trechos: Callable[[int, int], list[tuple[int, str]]],
    rid_inicial: int,
    deslocamento: int,
) -> tuple[str, tuple[int, int] | None]:
    """Junta trechos (``\\n\\n`` entre eles) até 4.000 caracteres; devolve o texto e a posição
    ``(rid, deslocamento)`` da próxima página, ou ``None`` no fim."""
    partes: list[str] = []
    usado = 0
    rid_minimo = rid_inicial
    while True:
        ex.checar()
        linhas = trechos(rid_minimo, 50)
        if not linhas:
            return "\n\n".join(partes), None
        for rid, bruto in linhas:
            texto = _limpar_texto(bruto)
            base = deslocamento if rid == rid_inicial else 0
            resto = texto[base:]
            if not resto:
                continue
            separador = 2 if partes else 0
            livre = MAX_TEXTO_NOTA - usado - separador
            if livre <= 0:
                return "\n\n".join(partes), (rid, base)
            if len(resto) > livre:
                partes.append(resto[:livre])
                return "\n\n".join(partes), (rid, base + livre)
            partes.append(resto)
            usado += separador + len(resto)
        rid_minimo = linhas[-1][0] + 1


def _passo(ex: _Execucao, x: str, y: str) -> Passo:
    ex.checar()
    linha = ex.c.execute(_SQL_PASSO, (x, y)).fetchone()
    if linha is None:  # a adjacência veio das sinapses: faltar a linha é índice inconsistente
        raise GraphIndexError("INDEX_CORRUPT", _MENSAGEM_CORROMPIDO)
    origem, destino, tipo = linha
    achada = ex.c.execute(_SQL_EVIDENCIA, (tipo, origem, destino)).fetchone()
    evidencia = None
    if achada is not None:
        nota, trecho_origem, inicio, fim, regra, regra_versao = achada
        evidencia = EvidenciaPasso(
            nota=_limpar_linha(nota, MAX_TITULO),
            ancora=_ancora_de(_como_texto(trecho_origem)),
            inicio=int(inicio),
            fim=int(fim),
            regra=_limpar_linha(regra, MAX_TITULO),
            regra_versao=int(regra_versao),
        )
    return Passo(origem, destino, TipoAresta(tipo), origem != x, evidencia)
