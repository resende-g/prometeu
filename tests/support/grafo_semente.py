"""Constrói índices pequenos e exatos para os testes das consultas (G12).

Cria o esquema real (``criar_esquema``) e insere linhas pelas colunas da arquitetura 4.4, sem
passar pelo indexador: cada teste monta o grafo mínimo de que precisa e confere números exatos.
Este arquivo não contém testes.
"""

import sqlite3
from pathlib import Path

from prometeu.graph.store import criar_esquema


class Semente:
    """Índice SQLite em ``db`` com ajudantes para inserir nós, sinapses, ocorrências e texto."""

    def __init__(self, db: Path) -> None:
        criar_esquema(db)
        self.db = db
        self.conexao = sqlite3.connect(db, isolation_level=None)
        self._arquivos: dict[str, int] = {}

    def fechar(self) -> None:
        self.conexao.close()

    def arquivo(self, caminho: str, origem: str = "prometeu") -> int:
        if caminho not in self._arquivos:
            cursor = self.conexao.execute(
                "INSERT INTO arquivos (caminho, mtime_ns, tamanho, sha256, origem) "
                "VALUES (?, 0, 0, ?, ?)",
                (caminho, "0" * 64, origem),
            )
            assert cursor.lastrowid is not None
            self._arquivos[caminho] = cursor.lastrowid
        return self._arquivos[caminho]

    def no(
        self,
        id_no: str,
        tipo: str = "documento",
        titulo: str | None = None,
        *,
        texto: str = "",
        arquivo: str | None = None,
        ancora: str | None = None,
        atributos: str = "{}",
    ) -> int:
        """Insere o nó e a linha do FTS (``rowid`` = ``rid``); devolve o ``rid``."""
        titulo = id_no if titulo is None else titulo
        arquivo_id = None if arquivo is None else self.arquivo(arquivo)
        cursor = self.conexao.execute(
            "INSERT INTO nos (id, tipo, titulo, arquivo_id, ancora, atributos) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (id_no, tipo, titulo, arquivo_id, ancora, atributos),
        )
        rid = cursor.lastrowid
        assert rid is not None
        self.conexao.execute(
            "INSERT INTO trechos_fts (rowid, texto, titulo) VALUES (?, ?, ?)", (rid, texto, titulo)
        )
        return rid

    def sinapse(
        self,
        origem: str,
        destino: str,
        tipo: str = "linka",
        ocorrencias: int = 1,
        documentos: int = 1,
    ) -> None:
        self.conexao.execute(
            "INSERT INTO sinapses (origem, destino, tipo, ocorrencias, documentos) "
            "VALUES (?, ?, ?, ?, ?)",
            (origem, destino, tipo, ocorrencias, documentos),
        )

    def aresta(
        self,
        origem: str,
        destino: str,
        tipo: str,
        arquivo: str,
        trecho_origem: str,
        inicio: int = 0,
        fim: int = 1,
        regra: str = "links",
        regra_versao: int = 1,
    ) -> None:
        self.conexao.execute(
            "INSERT INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, inicio, fim, "
            "regra, regra_versao, prometeu_versao) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '0.0.0')",
            (
                origem,
                destino,
                tipo,
                self.arquivo(arquivo),
                trecho_origem,
                inicio,
                fim,
                regra,
                regra_versao,
            ),
        )

    def diagnostico(self, arquivo: str, codigo: str, contagem: int = 1) -> None:
        self.conexao.execute(
            "INSERT INTO diagnosticos (arquivo_id, codigo, severidade, ancora, contagem) "
            "VALUES (?, ?, 'WARNING', NULL, ?)",
            (self.arquivo(arquivo), codigo, contagem),
        )

    def avancar_geracao(self) -> None:
        self.conexao.execute(
            "UPDATE meta SET valor = CAST(CAST(valor AS INTEGER) + 1 AS TEXT) "
            "WHERE chave = 'geracao'"
        )

    def ligar(self, a: str, b: str, tipo: str = "linka", ocorrencias: int = 1) -> None:
        """Sinapse ``a → b`` com uma ocorrência de evidência por unidade de peso."""
        self.sinapse(a, b, tipo, ocorrencias)
        for i in range(ocorrencias):
            self.aresta(a, b, tipo, f"notas/{a}.md", f"{a}#^p-0001", i * 10, i * 10 + 5)
