"""Dump canônico do índice do grafo (arquitetura, seção 5, "Invariante incremental == do zero").

Regra única (vale para ``tdd.md`` seção 6 e para a G10): chaves substitutas (``arquivos.id``,
``arestas.id``, ``rid`` do FTS e qualquer ``INTEGER PRIMARY KEY`` sem significado) são
**trocadas pela chave natural** (``arquivo_id`` vira o caminho do arquivo; o ``rid`` do FTS vira
o id do nó), e ``meta.atualizado_em`` e ``meta.geracao`` ficam fora. Tudo o mais entra: cada
tabela vira uma lista de linhas, ordenada pela serialização da própria linha (que começa pela
chave natural) e serializada em JSON canônico (``sort_keys``, sem espaços, UTF-8). Duas
indexações do mesmo vault dão exatamente os mesmos bytes, qualquer que seja a ordem em que as
chaves substitutas foram atribuídas.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

_META_FORA = frozenset({"atualizado_em", "geracao"})


def _linha(valores: tuple[Any, ...] | list[Any]) -> str:
    return json.dumps(list(valores), ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _ordenadas(linhas: list[list[Any]]) -> list[list[Any]]:
    return [json.loads(texto) for texto in sorted(_linha(linha) for linha in linhas)]


def dump_canonico(db: Path) -> bytes:
    """Bytes do dump canônico do índice em ``db`` (aberto só para leitura)."""
    conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        caminhos = {
            int(id_): caminho
            for id_, caminho in conexao.execute("SELECT id, caminho FROM arquivos")
        }

        def arquivo(id_: int | None) -> str | None:
            return None if id_ is None else caminhos[id_]

        ids_dos_nos = {int(rid): id_no for rid, id_no in conexao.execute("SELECT rid, id FROM nos")}
        tabelas: dict[str, list[list[Any]]] = {
            "meta": [
                [chave, valor]
                for chave, valor in conexao.execute("SELECT chave, valor FROM meta")
                if chave not in _META_FORA
            ],
            "arquivos": [
                [caminho, mtime_ns, tamanho, sha256, origem]
                for caminho, mtime_ns, tamanho, sha256, origem in conexao.execute(
                    "SELECT caminho, mtime_ns, tamanho, sha256, origem FROM arquivos"
                )
            ],
            "nos": [
                [id_no, tipo, titulo, arquivo(arquivo_id), ancora, json.loads(atributos)]
                for id_no, tipo, titulo, arquivo_id, ancora, atributos in conexao.execute(
                    "SELECT id, tipo, titulo, arquivo_id, ancora, atributos FROM nos"
                )
            ],
            "arestas": [
                [origem, destino, tipo, arquivo(arquivo_id), trecho, inicio, fim, regra, rv, pv]
                for origem, destino, tipo, arquivo_id, trecho, inicio, fim, regra, rv, pv in (
                    conexao.execute(
                        "SELECT origem, destino, tipo, arquivo_id, trecho_origem, inicio, fim, "
                        "regra, regra_versao, prometeu_versao FROM arestas"
                    )
                )
            ],
            "links": [
                [arquivo(arquivo_id), trecho, chave, ancora, inicio, fim]
                for arquivo_id, trecho, chave, ancora, inicio, fim in conexao.execute(
                    "SELECT arquivo_id, trecho, alvo_chave, ancora_alvo, inicio, fim FROM links"
                )
            ],
            "sinapses": [
                list(linha)
                for linha in conexao.execute(
                    "SELECT origem, destino, tipo, ocorrencias, documentos FROM sinapses"
                )
            ],
            "diagnosticos": [
                [arquivo(arquivo_id), codigo, severidade, ancora, contagem]
                for arquivo_id, codigo, severidade, ancora, contagem in conexao.execute(
                    "SELECT arquivo_id, codigo, severidade, ancora, contagem FROM diagnosticos"
                )
            ],
            "trechos_fts": [
                [ids_dos_nos[int(rid)], texto, titulo]
                for rid, texto, titulo in conexao.execute(
                    "SELECT rowid, texto, titulo FROM trechos_fts"
                )
            ],
        }
    finally:
        conexao.close()
    canonico = {nome: _ordenadas(linhas) for nome, linhas in sorted(tabelas.items())}
    return json.dumps(canonico, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )


def diferencas(a: bytes, b: bytes) -> list[str]:
    """Tabelas cujas linhas diferem entre dois dumps (mensagem de diagnóstico do teste)."""
    lado_a, lado_b = json.loads(a), json.loads(b)
    achados: list[str] = []
    for nome in sorted(set(lado_a) | set(lado_b)):
        linhas_a = {_linha(linha) for linha in lado_a.get(nome, [])}
        linhas_b = {_linha(linha) for linha in lado_b.get(nome, [])}
        for so_a in sorted(linhas_a - linhas_b)[:3]:
            achados.append(f"{nome}: só no incremental: {so_a[:160]}")
        for so_b in sorted(linhas_b - linhas_a)[:3]:
            achados.append(f"{nome}: só do zero: {so_b[:160]}")
    return achados
