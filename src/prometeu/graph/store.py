"""Store SQLite + FTS5 do grafo sináptico (arquitetura, seção 4.4).

O índice (``.prometeu/indice.sqlite``) é **derivado** do Markdown: pode ser reconstruído, mas
nunca é apagado em silêncio. Este módulo só oferece:

- ``criar_esquema`` / ``abrir_escrita``: a conexão do único escritor (o indexador), com os
  PRAGMAs da arquitetura, conferência do esquema esperado e ``quick_check``;
- ``abrir_leitura``: a conexão dos leitores (``file:...?mode=ro``, ``query_only``, mesma
  conferência do esquema e ``quick_check`` da escrita);
- as operações de escrita mínimas do indexador, em ``IndiceEscrita``.

**Só SQL literal com parâmetros ``?``.** Nenhum texto de documento, id ou filtro entra na
montagem de uma instrução (teste AST em ``tests/security/test_seg_sql_injecao.py``). Os
nomes de tipo vêm dos ``StrEnum`` de ``modelo`` e as listas fechadas do esquema são
conferidas contra eles nos testes.

Ids de seção e de trecho têm a forma ``<documento>#<resto>`` (arquitetura 4.2); ids de
documento e de entidade nunca têm ``#``. Por isso a *origem agregada* de uma sinapse
(P1) é o id até o primeiro ``#``, uma função pura do próprio id.
"""

import json
import sqlite3
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, NamedTuple, Self

import prometeu
from prometeu.document.contracts import Diagnostic, GraphIndexError, Severity
from prometeu.graph.limites import MAX_TRECHO_FTS
from prometeu.graph.modelo import Aresta, Link, No, Origem, TipoAresta, TipoNo

ESQUEMA_VERSAO: Final = 1
BUSY_TIMEOUT_MS: Final = 2000  # o PRAGMA abaixo repete o valor: PRAGMA não aceita parâmetro
_SQLITE_MINIMO: Final = (3, 27, 0)  # remove_diacritics 2 (P12)
_TOKENIZADOR: Final = "unicode61 remove_diacritics 2"

# Esquema da arquitetura 4.4. Sem STRICT (exige SQLite >= 3.37) e sem chave estrangeira de
# `arestas` para `nos`: a integridade "toda aresta tem nós existentes" é invariante testada
# (`IndiceEscrita.arestas_sem_no`). A transação fica aberta de propósito: `_aplicar_esquema`
# grava os dados de `meta` e só então confirma.
ESQUEMA_SQL: Final = """
BEGIN;
PRAGMA user_version = 1;

CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);

CREATE TABLE arquivos (
  id INTEGER PRIMARY KEY,
  caminho TEXT NOT NULL UNIQUE,
  mtime_ns INTEGER NOT NULL,
  tamanho INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  origem TEXT NOT NULL CHECK (origem IN ('prometeu', 'entidade', 'usuario')));

CREATE TABLE nos (
  rid INTEGER PRIMARY KEY,
  id TEXT NOT NULL UNIQUE,
  tipo TEXT NOT NULL CHECK (tipo IN ('documento', 'secao', 'trecho', 'norma', 'julgado',
    'orgao', 'obra', 'pessoa', 'tag', 'url')),
  titulo TEXT NOT NULL,
  arquivo_id INTEGER REFERENCES arquivos(id) ON DELETE CASCADE,
  ancora TEXT,
  atributos TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(atributos)));
CREATE INDEX nos_tipo ON nos(tipo, titulo);
CREATE INDEX nos_arquivo ON nos(arquivo_id);

CREATE TABLE arestas (
  id INTEGER PRIMARY KEY,
  origem TEXT NOT NULL,
  destino TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('contem', 'cita', 'parte_de', 'linka', 'menciona',
    'autor_de', 'marcado_com', 'julgado_por', 'emitida_por', 'exemplar_de')),
  arquivo_id INTEGER NOT NULL REFERENCES arquivos(id) ON DELETE CASCADE,
  trecho_origem TEXT NOT NULL,
  inicio INTEGER NOT NULL,
  fim INTEGER NOT NULL,
  regra TEXT NOT NULL,
  regra_versao INTEGER NOT NULL,
  prometeu_versao TEXT NOT NULL,
  UNIQUE (origem, destino, tipo, trecho_origem, inicio, fim, regra));
CREATE INDEX arestas_origem ON arestas(origem, tipo);
CREATE INDEX arestas_destino ON arestas(destino, tipo);
CREATE INDEX arestas_arquivo ON arestas(arquivo_id);

CREATE TABLE links (
  arquivo_id INTEGER NOT NULL REFERENCES arquivos(id) ON DELETE CASCADE,
  trecho TEXT NOT NULL,
  alvo_chave TEXT NOT NULL,
  ancora_alvo TEXT,
  inicio INTEGER NOT NULL,
  fim INTEGER NOT NULL);
CREATE INDEX links_alvo ON links(alvo_chave);

CREATE TABLE sinapses (
  origem TEXT NOT NULL,
  destino TEXT NOT NULL,
  tipo TEXT NOT NULL,
  ocorrencias INTEGER NOT NULL CHECK (ocorrencias > 0),
  documentos INTEGER NOT NULL CHECK (documentos > 0),
  PRIMARY KEY (origem, destino, tipo)) WITHOUT ROWID;
CREATE INDEX sinapses_destino ON sinapses(destino, tipo);

CREATE VIRTUAL TABLE trechos_fts USING fts5(
  texto, titulo, tokenize = 'unicode61 remove_diacritics 2');

CREATE TABLE diagnosticos (
  arquivo_id INTEGER REFERENCES arquivos(id) ON DELETE CASCADE,
  codigo TEXT NOT NULL,
  severidade TEXT NOT NULL,
  ancora TEXT,
  contagem INTEGER NOT NULL);
"""

_ERROS_DE_ARQUIVO_INVALIDO: Final = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})

# "Citado em" de uma entidade (passo 8), tudo no SQL para o teto valer antes do Python. Três
# parâmetros: o id da entidade como destino, como origem e o ``LIMIT`` (negativo = sem teto).
# ``unicas``: um item por trecho (``<doc>#<âncora>``, o caminho menor se houver dois), sem
# trecho vazio ou sem documento. ``ordenadas``: a ordem de ``entidades._ordenadas`` (documento;
# âncora ``<letras>-<número>`` por letras e número, as demais pelo texto, antes; caminho). A
# última coluna é o total de itens antes do ``LIMIT`` (janela), para o "e mais N".
_SQL_CITACOES: Final = """
WITH brutas(caminho, trecho) AS (
  SELECT a.caminho, r.trecho_origem FROM arestas AS r
    JOIN arquivos AS a ON a.id = r.arquivo_id WHERE r.destino = ?
  UNION ALL
  SELECT a.caminho, r.trecho_origem FROM arestas AS r
    JOIN arquivos AS a ON a.id = r.arquivo_id WHERE r.origem = ?),
unicas(caminho, trecho) AS (
  SELECT MIN(caminho), trecho FROM brutas
  WHERE trecho <> '' AND substr(trecho, 1, 1) <> '#' GROUP BY trecho),
partes AS (
  SELECT caminho, trecho,
    CASE WHEN instr(trecho, '#') = 0 THEN trecho
         ELSE substr(trecho, 1, instr(trecho, '#') - 1) END AS doc,
    CASE WHEN instr(trecho, '#') = 0 THEN ''
         WHEN substr(trecho, instr(trecho, '#') + 1, 1) = '^'
           THEN substr(trecho, instr(trecho, '#') + 2)
         ELSE substr(trecho, instr(trecho, '#') + 1) END AS anc
  FROM unicas),
numeradas AS (
  SELECT caminho, trecho, doc, anc, instr(anc, '-') AS h,
    (instr(anc, '-') > 1 AND substr(anc, 1, instr(anc, '-') - 1) NOT GLOB '*[^a-z]*'
     AND substr(anc, instr(anc, '-') + 1) <> ''
     AND substr(anc, instr(anc, '-') + 1) NOT GLOB '*[^0-9]*') AS num
  FROM partes),
ordenadas AS (
  SELECT caminho, trecho, doc,
    CASE WHEN num THEN substr(anc, 1, h - 1) ELSE anc END AS k1,
    CASE WHEN num THEN CAST(substr(anc, h + 1) AS INTEGER) ELSE -1 END AS k2,
    anc AS k3
  FROM numeradas)
SELECT caminho, trecho, COUNT(*) OVER () FROM ordenadas
ORDER BY doc, k1, k2, k3, caminho LIMIT ?
"""
_MASCARA_CODIGO_PRIMARIO: Final = 0xFF

_MENSAGEM_CORROMPIDO: Final = (
    "O índice do grafo está corrompido ou não confere com o esquema esperado. Nada foi apagado; "
    "reconstrua com `prometeu index --rebuild`."
)


class ParSinapse(NamedTuple):
    """Chave de uma sinapse: origem e destino já agregados nos documentos, mais o tipo."""

    origem: str
    destino: str
    tipo: TipoAresta


@dataclass(frozen=True, slots=True)
class ArquivoIndexado:
    id: int
    caminho: str
    mtime_ns: int
    tamanho: int
    sha256: str
    origem: Origem


class DocumentoIndexado(NamedTuple):
    """Nota que está no índice: o arquivo e o id do seu nó documento."""

    arquivo_id: int
    caminho: str
    id: str


class LinkCru(NamedTuple):
    """Link como o parser o entregou; ``origem`` é o id do nó trecho e o alvo não foi resolvido."""

    origem: str
    alvo_chave: str
    ancora_alvo: str | None
    inicio: int
    fim: int


def id_agregado(id_no: str) -> str:
    """Documento que contém um trecho ou seção; para os demais ids, o próprio id."""
    posicao = id_no.find("#")
    return id_no if posicao < 0 else id_no[:posicao]


def chave_do_alvo(alvo: str) -> str:
    """Chave de busca de um link cru: NFC, sem espaços nas pontas, minúscula, sem ``.md``.

    A resolução do link (caminho exato, depois nome único; ambíguo não liga) é do indexador:
    ele só precisa de uma chave estável para achar quem aponta para uma nota que surgiu,
    sumiu ou foi renomeada.
    """
    chave = unicodedata.normalize("NFC", alvo).strip().casefold()
    return chave[:-3] if chave.endswith(".md") else chave


# --- verificações de ambiente ------------------------------------------------------------------


def _criar_tabela_fts5_de_teste(conexao: sqlite3.Connection) -> None:
    conexao.execute(
        "CREATE VIRTUAL TABLE temp.fts5_teste USING fts5(x, "
        "tokenize = 'unicode61 remove_diacritics 2')"
    )


def verificar_fts5_disponivel() -> None:
    """Falha com ``INDEX_FTS5_MISSING`` se o SQLite não tem FTS5 com o tokenizador pedido (P12)."""
    if sqlite3.sqlite_version_info < _SQLITE_MINIMO:
        raise GraphIndexError(
            "INDEX_FTS5_MISSING",
            f"O SQLite {sqlite3.sqlite_version} é antigo demais para o índice do grafo; "
            "é preciso o SQLite 3.27 ou mais novo, com FTS5.",
        )
    conexao = sqlite3.connect(":memory:")
    try:
        _criar_tabela_fts5_de_teste(conexao)
    except sqlite3.Error as erro:
        raise GraphIndexError(
            "INDEX_FTS5_MISSING",
            "Este SQLite não tem a extensão FTS5 com o tokenizador unicode61; "
            "o índice do grafo precisa dela para a busca de texto.",
        ) from erro
    finally:
        conexao.close()


# --- esquema esperado --------------------------------------------------------------------------


def _assinatura(conexao: sqlite3.Connection) -> frozenset[tuple[str, str, str, str | None]]:
    """(tipo, nome, tabela, SQL) de todo objeto do esquema, menos os internos do SQLite.

    Inclui as tabelas de apoio do FTS5 (``trechos_fts_content``, ``_data``...): o SQL delas
    depende da versão do SQLite, então a esperada não é um texto fixo; ``_assinatura_esperada``
    a lê de uma conexão em memória com a mesma DDL, criada pelo SQLite que está rodando.
    """
    linhas = conexao.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE substr(name, 1, 7) <> 'sqlite_'"
    ).fetchall()
    return frozenset((tipo, nome, tabela, sql) for tipo, nome, tabela, sql in linhas)


@cache
def _assinatura_esperada() -> frozenset[tuple[str, str, str, str | None]]:
    conexao = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conexao.executescript(ESQUEMA_SQL)
        conexao.execute("COMMIT")
        return _assinatura(conexao)
    finally:
        conexao.close()


def _conferir_assinatura(conexao: sqlite3.Connection) -> None:
    if _assinatura(conexao) != _assinatura_esperada():
        raise _corrompido()


def _conferir_integridade(conexao: sqlite3.Connection) -> None:
    if conexao.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise _corrompido()


def _tem_objetos(conexao: sqlite3.Connection) -> bool:
    return bool(conexao.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0])


def _aplicar_esquema(conexao: sqlite3.Connection) -> None:
    conexao.executescript(ESQUEMA_SQL)
    conexao.executemany(
        "INSERT INTO meta (chave, valor) VALUES (?, ?)",
        [
            ("esquema_versao", str(ESQUEMA_VERSAO)),
            ("prometeu_versao", prometeu.__version__),
            ("regras", "{}"),
            ("geracao", "0"),
        ],
    )
    conexao.execute("COMMIT")


def _corrompido(causa: BaseException | None = None) -> GraphIndexError:
    erro = GraphIndexError("INDEX_CORRUPT", _MENSAGEM_CORROMPIDO)
    erro.__cause__ = causa
    return erro


def _e_arquivo_invalido(erro: sqlite3.Error) -> bool:
    codigo = getattr(erro, "sqlite_errorcode", None)
    return isinstance(codigo, int) and (codigo & _MASCARA_CODIGO_PRIMARIO) in (
        _ERROS_DE_ARQUIVO_INVALIDO
    )


# --- abertura ----------------------------------------------------------------------------------


def abrir_escrita(caminho: Path) -> "IndiceEscrita":
    """Abre (ou cria) o índice para escrita; é a conexão do indexador.

    Índice novo (ou arquivo vazio) recebe o esquema. Índice existente passa pela conferência
    do esquema esperado e, só se ela bater, por ``PRAGMA quick_check``, **antes** de qualquer
    escrita; divergência vira ``INDEX_CORRUPT`` e o arquivo fica como estava (a
    reconstrução é decisão do usuário, ``--rebuild``). Outros erros do SQLite (pasta
    inexistente, disco cheio) sobem como ``sqlite3.Error``.
    """
    verificar_fts5_disponivel()
    existia = caminho.exists()
    conexao = sqlite3.connect(caminho, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000)
    try:
        conexao.execute("PRAGMA trusted_schema = OFF")
        conexao.execute("PRAGMA foreign_keys = ON")
        conexao.execute("PRAGMA busy_timeout = 2000")
        novo = True
        if existia:
            novo = not _tem_objetos(conexao)
            if not novo:
                _conferir_assinatura(conexao)  # antes do quick_check: objeto hostil não roda
                _conferir_integridade(conexao)
        conexao.execute("PRAGMA journal_mode = WAL")
        conexao.execute("PRAGMA synchronous = NORMAL")
        if novo:
            _aplicar_esquema(conexao)
    except BaseException as erro:
        conexao.close()
        if isinstance(erro, sqlite3.Error) and _e_arquivo_invalido(erro):
            raise _corrompido(erro) from erro
        raise
    return IndiceEscrita(conexao)


def criar_esquema(caminho: Path) -> None:
    """Cria o índice com o esquema completo; num índice já válido não muda nada."""
    abrir_escrita(caminho).fechar()


def abrir_leitura(caminho: Path, *, verificar_integridade: bool = True) -> sqlite3.Connection:
    """Conexão de leitura: ``file:<caminho>?mode=ro``, ``trusted_schema=OFF`` e ``query_only``.

    Antes de devolver a conexão confere a assinatura do esquema (a mesma da escrita) e, se
    ``verificar_integridade``, roda ``PRAGMA quick_check``; divergência fecha a conexão e
    lança ``INDEX_CORRUPT``, sem que o chamador tenha consultado nada. Quem abre uma vez no
    início (MCP, web) deixa o padrão; quem abre a cada consulta passa ``False`` (a assinatura
    é sempre conferida: é barata e é ela que barra visão, gatilho e índice com expressão).

    Nunca cria o arquivo (arquivo ausente → ``sqlite3.OperationalError``). Quem consulta
    (G12) traduz isso, e a versão do esquema, em ``INDEX_MISSING``/``INDEX_OUTDATED``.
    """
    destino = caminho.resolve().as_uri() + "?mode=ro"
    conexao = sqlite3.connect(destino, uri=True, timeout=BUSY_TIMEOUT_MS / 1000)
    try:
        conexao.execute("PRAGMA trusted_schema = OFF")
        conexao.execute("PRAGMA query_only = ON")
        conexao.execute("PRAGMA busy_timeout = 2000")
        _conferir_assinatura(conexao)
        if verificar_integridade:
            _conferir_integridade(conexao)
    except BaseException as erro:
        conexao.close()
        if isinstance(erro, sqlite3.Error) and _e_arquivo_invalido(erro):
            raise _corrompido(erro) from erro
        raise
    return conexao


# --- escrita -----------------------------------------------------------------------------------


def _json_canonico(atributos: Mapping[str, str | int | tuple[str, ...]]) -> str:
    normalizados = {
        chave: sorted(valor) if isinstance(valor, (tuple, list)) else valor
        for chave, valor in atributos.items()
    }
    return json.dumps(normalizados, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _validar_id(no: No) -> None:
    """Ids de trecho e seção são ``<doc>#...``; os demais nunca têm ``#`` (arquitetura 4.2)."""
    posicao = no.id.find("#")
    dentro_de_documento = no.tipo in (TipoNo.SECAO, TipoNo.TRECHO)
    if dentro_de_documento and posicao < 1:
        raise ValueError("O id de seção ou trecho deve ter a forma '<documento>#<resto>'.")
    if not dentro_de_documento and posicao >= 0:
        raise ValueError("O id de documento ou entidade não pode conter '#'.")
    if no.tipo in (TipoNo.DOCUMENTO, TipoNo.SECAO, TipoNo.TRECHO) and no.arquivo is None:
        raise ValueError("Documento, seção e trecho pertencem a um arquivo (id sem arquivo).")


class IndiceEscrita:
    """Conexão do indexador com as operações de escrita que a arquitetura (seção 5) pede.

    Cada operação que escreve é atômica sozinha e também compõe uma transação maior aberta
    com ``transacao()`` (passo 5: ``BEGIN IMMEDIATE`` por arquivo).
    """

    __slots__ = ("_conexao",)

    def __init__(self, conexao: sqlite3.Connection) -> None:
        self._conexao = conexao

    @property
    def conexao(self) -> sqlite3.Connection:
        """Conexão crua, para leituras do indexador e dos testes."""
        return self._conexao

    def fechar(self) -> None:
        self._conexao.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    @contextmanager
    def transacao(self) -> Iterator[None]:
        if self._conexao.in_transaction:
            raise RuntimeError("Já existe uma transação aberta neste índice.")
        self._conexao.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._conexao.execute("COMMIT")
        except BaseException:
            if self._conexao.in_transaction:
                self._conexao.execute("ROLLBACK")
            raise

    @contextmanager
    def _atomico(self) -> Iterator[None]:
        if self._conexao.in_transaction:
            yield
        else:
            with self.transacao():
                yield

    # --- meta ---

    def ler_meta(self, chave: str) -> str | None:
        linha = self._conexao.execute("SELECT valor FROM meta WHERE chave = ?", (chave,)).fetchone()
        return None if linha is None else str(linha[0])

    def meta(self) -> dict[str, str]:
        linhas = self._conexao.execute("SELECT chave, valor FROM meta ORDER BY chave").fetchall()
        return {chave: valor for chave, valor in linhas}

    def gravar_meta(self, chave: str, valor: str) -> None:
        self._conexao.execute(
            "INSERT INTO meta (chave, valor) VALUES (?, ?) "
            "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
            (chave, valor),
        )

    def incrementar_geracao(self) -> int:
        with self._atomico():
            self._conexao.execute(
                "INSERT INTO meta (chave, valor) VALUES ('geracao', '1') "
                "ON CONFLICT(chave) DO UPDATE SET valor = CAST(CAST(valor AS INTEGER) + 1 AS TEXT)"
            )
            return int(self.ler_meta("geracao") or 0)

    # --- arquivos ---

    def arquivos(self) -> dict[str, ArquivoIndexado]:
        linhas = self._conexao.execute(
            "SELECT id, caminho, mtime_ns, tamanho, sha256, origem FROM arquivos ORDER BY caminho"
        ).fetchall()
        return {
            caminho: ArquivoIndexado(id_, caminho, mtime_ns, tamanho, sha256, Origem(origem))
            for id_, caminho, mtime_ns, tamanho, sha256, origem in linhas
        }

    def gravar_arquivo(
        self, caminho: str, *, mtime_ns: int, tamanho: int, sha256: str, origem: Origem | str
    ) -> int:
        """Insere ou atualiza o arquivo; o id (``arquivos.id``) é mantido numa atualização."""
        try:
            origem_valida = Origem(origem)
        except ValueError:
            raise ValueError("A origem do arquivo é desconhecida.") from None
        with self._atomico():
            self._conexao.execute(
                "INSERT INTO arquivos (caminho, mtime_ns, tamanho, sha256, origem) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(caminho) DO UPDATE SET "
                "mtime_ns = excluded.mtime_ns, tamanho = excluded.tamanho, "
                "sha256 = excluded.sha256, origem = excluded.origem",
                (caminho, mtime_ns, tamanho, sha256, origem_valida.value),
            )
            linha = self._conexao.execute(
                "SELECT id FROM arquivos WHERE caminho = ?", (caminho,)
            ).fetchone()
        return int(linha[0])

    def _caminho_do_arquivo(self, arquivo_id: int) -> str:
        linha = self._conexao.execute(
            "SELECT caminho FROM arquivos WHERE id = ?", (arquivo_id,)
        ).fetchone()
        if linha is None:
            raise ValueError("O arquivo não está registrado no índice.")
        return str(linha[0])

    def apagar_derivado(self, arquivo_id: int) -> frozenset[ParSinapse]:
        """Apaga nós, ocorrências, links e diagnósticos do arquivo (e as linhas do FTS).

        Entidades compartilhadas (``arquivo_id`` nulo) ficam. Devolve os pares de sinapse
        que perderam ocorrências; o indexador os recalcula (``recalcular_sinapses``).
        """
        with self._atomico():
            linhas = self._conexao.execute(
                "SELECT DISTINCT origem, destino, tipo FROM arestas "
                "WHERE arquivo_id = ? AND tipo <> 'contem'",
                (arquivo_id,),
            ).fetchall()
            pares = frozenset(
                ParSinapse(id_agregado(origem), id_agregado(destino), TipoAresta(tipo))
                for origem, destino, tipo in linhas
            )
            self._conexao.execute(
                "DELETE FROM trechos_fts WHERE rowid IN (SELECT rid FROM nos WHERE arquivo_id = ?)",
                (arquivo_id,),
            )
            self._conexao.execute("DELETE FROM arestas WHERE arquivo_id = ?", (arquivo_id,))
            self._conexao.execute("DELETE FROM links WHERE arquivo_id = ?", (arquivo_id,))
            self._conexao.execute("DELETE FROM diagnosticos WHERE arquivo_id = ?", (arquivo_id,))
            self._conexao.execute("DELETE FROM nos WHERE arquivo_id = ?", (arquivo_id,))
        return pares

    def apagar_arquivo(self, arquivo_id: int) -> frozenset[ParSinapse]:
        """``apagar_derivado`` e a própria linha de ``arquivos`` (nota removida do vault)."""
        with self._atomico():
            pares = self.apagar_derivado(arquivo_id)
            self._conexao.execute("DELETE FROM arquivos WHERE id = ?", (arquivo_id,))
        return pares

    # --- nós, ocorrências, links, diagnósticos ---

    def gravar_nos(
        self, arquivo_id: int, nos: Iterable[No], *, textos: Mapping[str, str] | None = None
    ) -> int:
        """Grava os nós de uma nota e uma linha de FTS (``rowid`` = ``nos.rid``) por nó novo.

        ``textos`` mapeia o id do nó ao texto plano indexado (cortado em ``MAX_TRECHO_FTS``);
        nó sem texto entra só pelo título. Entidade compartilhada (``arquivo`` nulo) que já
        existe é mantida (``ON CONFLICT DO NOTHING``, a primeira vence); id repetido de nó
        de arquivo é erro do chamador (``sqlite3.IntegrityError``). Devolve quantos nós nasceram.
        """
        caminho = self._caminho_do_arquivo(arquivo_id)
        textos = textos or {}
        criados = 0
        with self._atomico():
            for no in nos:
                _validar_id(no)
                if no.arquivo is not None and no.arquivo != caminho:
                    raise ValueError("O arquivo do nó não confere com o arquivo gravado.")
                valores = (
                    no.id,
                    no.tipo.value,
                    no.titulo,
                    None if no.arquivo is None else arquivo_id,
                    no.ancora,
                    _json_canonico(no.atributos),
                )
                if no.arquivo is None:
                    cursor = self._conexao.execute(
                        "INSERT INTO nos (id, tipo, titulo, arquivo_id, ancora, atributos) "
                        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                        valores,
                    )
                else:
                    cursor = self._conexao.execute(
                        "INSERT INTO nos (id, tipo, titulo, arquivo_id, ancora, atributos) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        valores,
                    )
                if cursor.rowcount != 1:
                    continue
                self._conexao.execute(
                    "INSERT INTO trechos_fts (rowid, texto, titulo) VALUES (?, ?, ?)",
                    (cursor.lastrowid, textos.get(no.id, "")[:MAX_TRECHO_FTS], no.titulo),
                )
                criados += 1
        return criados

    def gravar_arestas(self, arquivo_id: int, arestas: Iterable[Aresta]) -> frozenset[ParSinapse]:
        """Grava as ocorrências (uma linha cada); a repetição idêntica vira uma só.

        Devolve os pares de sinapse tocados (as arestas ``contem`` não agregam).
        """
        caminho = self._caminho_do_arquivo(arquivo_id)
        linhas: list[tuple[object, ...]] = []
        pares: set[ParSinapse] = set()
        for aresta in arestas:
            evidencia = aresta.evidencia
            if evidencia.arquivo != caminho:
                raise ValueError("O arquivo da evidência não confere com o arquivo gravado.")
            linhas.append(
                (
                    aresta.origem,
                    aresta.destino,
                    aresta.tipo.value,
                    arquivo_id,
                    evidencia.trecho,
                    evidencia.inicio,
                    evidencia.fim,
                    evidencia.regra,
                    evidencia.regra_versao,
                    evidencia.prometeu_versao,
                )
            )
            if aresta.tipo is not TipoAresta.CONTEM:
                pares.add(
                    ParSinapse(id_agregado(aresta.origem), id_agregado(aresta.destino), aresta.tipo)
                )
        with self._atomico():
            self._conexao.executemany(
                "INSERT INTO arestas (origem, destino, tipo, arquivo_id, trecho_origem, inicio, "
                "fim, regra, regra_versao, prometeu_versao) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                linhas,
            )
        return frozenset(pares)

    def gravar_links(self, arquivo_id: int, links: Iterable[Link]) -> int:
        """Grava os links crus (alvo como escrito, mais a chave de busca ``chave_do_alvo``).

        ``trecho`` guarda a âncora local do trecho de origem (``Link.trecho``).
        """
        linhas = [
            (
                arquivo_id,
                link.trecho,
                chave_do_alvo(link.alvo),
                link.ancora_alvo,
                link.inicio,
                link.fim,
            )
            for link in links
        ]
        with self._atomico():
            self._conexao.executemany(
                "INSERT INTO links (arquivo_id, trecho, alvo_chave, ancora_alvo, inicio, fim) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                linhas,
            )
        return len(linhas)

    def arquivos_com_link_para(self, chave: str) -> tuple[int, ...]:
        """Ids dos arquivos que têm um link cuja chave de alvo é ``chave``."""
        linhas = self._conexao.execute(
            "SELECT DISTINCT arquivo_id FROM links WHERE alvo_chave = ? ORDER BY arquivo_id",
            (chave,),
        ).fetchall()
        return tuple(int(arquivo_id) for (arquivo_id,) in linhas)

    def gravar_diagnosticos(self, arquivo_id: int, diagnosticos: Iterable[Diagnostic]) -> None:
        """Guarda só código, severidade e contagem (somada por código): nunca a mensagem."""
        contagens: Counter[tuple[str, str]] = Counter()
        for diagnostico in diagnosticos:
            contagens[(diagnostico.code, str(diagnostico.severity.value))] += diagnostico.count
        linhas = [
            (arquivo_id, codigo, severidade, None, contagem)
            for (codigo, severidade), contagem in sorted(contagens.items())
        ]
        with self._atomico():
            self._conexao.executemany(
                "INSERT INTO diagnosticos (arquivo_id, codigo, severidade, ancora, contagem) "
                "VALUES (?, ?, ?, ?, ?)",
                linhas,
            )

    # --- sinapses (P1) ---

    def recalcular_sinapses(self, pares: Iterable[ParSinapse]) -> None:
        """Refaz só as sinapses dos ``pares``: ``GROUP BY`` sobre as ocorrências desses pares.

        Ocorrências = linhas de ``arestas`` cujo tipo, origem agregada e destino agregado
        batem; documentos = arquivos distintos entre elas. Sem ocorrência, a sinapse some.
        O filtro de intervalo (``>= x AND < x || '$'``, e ``#`` < ``$``) só deixa o índice de
        ``arestas`` achar as candidatas; a igualdade com o id agregado é que decide.
        """
        validos = sorted({ParSinapse(p.origem, p.destino, TipoAresta(p.tipo)) for p in pares})
        if any(par.tipo is TipoAresta.CONTEM for par in validos):
            raise ValueError("Arestas 'contem' não viram sinapse.")
        with self._atomico():
            for origem, destino, tipo in validos:
                ocorrencias, documentos = self._conexao.execute(
                    "SELECT COUNT(*), COUNT(DISTINCT arquivo_id) FROM arestas "
                    "WHERE tipo = ?1 "
                    "AND origem >= ?2 AND origem < ?2 || '$' "
                    "AND destino >= ?3 AND destino < ?3 || '$' "
                    "AND CASE WHEN instr(origem, '#') > 0 "
                    "THEN substr(origem, 1, instr(origem, '#') - 1) ELSE origem END = ?2 "
                    "AND CASE WHEN instr(destino, '#') > 0 "
                    "THEN substr(destino, 1, instr(destino, '#') - 1) ELSE destino END = ?3",
                    (tipo.value, origem, destino),
                ).fetchone()
                if ocorrencias:
                    self._conexao.execute(
                        "INSERT INTO sinapses (origem, destino, tipo, ocorrencias, documentos) "
                        "VALUES (?, ?, ?, ?, ?) ON CONFLICT(origem, destino, tipo) DO UPDATE SET "
                        "ocorrencias = excluded.ocorrencias, documentos = excluded.documentos",
                        (origem, destino, tipo.value, ocorrencias, documentos),
                    )
                else:
                    self._conexao.execute(
                        "DELETE FROM sinapses WHERE origem = ? AND destino = ? AND tipo = ?",
                        (origem, destino, tipo.value),
                    )

    # --- consultas do indexador (resolução de links, identidade, reprocesso) ---

    def marcar_para_reprocessar(self, arquivo_id: int) -> None:
        """Invalida a assinatura do arquivo (``mtime_ns = -1``, hash vazio).

        Sobrevive a uma queda do processo: a próxima passada vê a diferença e refaz o derivado.
        """
        with self._atomico():
            self._conexao.execute(
                "UPDATE arquivos SET mtime_ns = -1, sha256 = '' WHERE id = ?", (arquivo_id,)
            )

    def documentos(self) -> tuple[DocumentoIndexado, ...]:
        """Notas que estão no índice (as que têm nó ``documento``), em ordem de caminho."""
        linhas = self._conexao.execute(
            "SELECT n.arquivo_id, a.caminho, n.id FROM nos AS n "
            "JOIN arquivos AS a ON a.id = n.arquivo_id WHERE n.tipo = 'documento' "
            "ORDER BY a.caminho"
        ).fetchall()
        return tuple(DocumentoIndexado(int(i), caminho, id_no) for i, caminho, id_no in linhas)

    def id_do_documento(self, arquivo_id: int) -> str | None:
        linha = self._conexao.execute(
            "SELECT id FROM nos WHERE arquivo_id = ? AND tipo = 'documento'", (arquivo_id,)
        ).fetchone()
        return None if linha is None else str(linha[0])

    def dono_do_id(self, id_no: str) -> tuple[int, str] | None:
        """``(arquivo_id, caminho)`` da nota cujo nó documento tem este id, se houver."""
        linha = self._conexao.execute(
            "SELECT a.id, a.caminho FROM nos AS n JOIN arquivos AS a ON a.id = n.arquivo_id "
            "WHERE n.id = ? AND n.tipo = 'documento'",
            (id_no,),
        ).fetchone()
        return None if linha is None else (int(linha[0]), str(linha[1]))

    def reivindicadores_do_id(self, id_no: str) -> tuple[tuple[int, str], ...]:
        """Notas que perderam este id para outra (``INDEX_ID_DUPLICATE``), em ordem de caminho."""
        linhas = self._conexao.execute(
            "SELECT a.id, a.caminho FROM diagnosticos AS d JOIN arquivos AS a "
            "ON a.id = d.arquivo_id WHERE d.codigo = 'INDEX_ID_DUPLICATE' AND d.ancora = ? "
            "ORDER BY a.caminho",
            (id_no,),
        ).fetchall()
        return tuple((int(i), str(caminho)) for i, caminho in linhas)

    def gravar_diagnostico_ancorado(
        self, arquivo_id: int, codigo: str, severidade: Severity, ancora: str, contagem: int = 1
    ) -> None:
        """Diagnóstico com âncora (``INDEX_ID_DUPLICATE`` guarda o id que a nota perdeu)."""
        with self._atomico():
            self._conexao.execute(
                "INSERT INTO diagnosticos (arquivo_id, codigo, severidade, ancora, contagem) "
                "VALUES (?, ?, ?, ?, ?)",
                (arquivo_id, codigo, severidade.value, ancora, contagem),
            )

    def apagar_diagnosticos(self, arquivo_id: int, codigo: str) -> None:
        with self._atomico():
            self._conexao.execute(
                "DELETE FROM diagnosticos WHERE arquivo_id = ? AND codigo = ?",
                (arquivo_id, codigo),
            )

    def apagar_arestas_do_tipo(self, arquivo_id: int, tipo: TipoAresta) -> frozenset[ParSinapse]:
        """Apaga as ocorrências de um tipo num arquivo; devolve os pares de sinapse tocados."""
        if tipo is TipoAresta.CONTEM:
            raise ValueError("Arestas 'contem' não viram sinapse.")
        with self._atomico():
            linhas = self._conexao.execute(
                "SELECT DISTINCT origem, destino FROM arestas WHERE arquivo_id = ? AND tipo = ?",
                (arquivo_id, tipo.value),
            ).fetchall()
            self._conexao.execute(
                "DELETE FROM arestas WHERE arquivo_id = ? AND tipo = ?", (arquivo_id, tipo.value)
            )
        return frozenset(
            ParSinapse(id_agregado(origem), id_agregado(destino), tipo)
            for origem, destino in linhas
        )

    def links_do_arquivo(self, arquivo_id: int) -> tuple[LinkCru, ...]:
        """Links crus do arquivo, com o id do nó trecho de origem, na ordem de gravação."""
        linhas = self._conexao.execute(
            "SELECT n.id, l.alvo_chave, l.ancora_alvo, l.inicio, l.fim FROM links AS l "
            "JOIN nos AS n ON n.arquivo_id = l.arquivo_id AND n.tipo = 'trecho' "
            "AND n.ancora = l.trecho WHERE l.arquivo_id = ? ORDER BY l.rowid",
            (arquivo_id,),
        ).fetchall()
        return tuple(LinkCru(*linha) for linha in linhas)

    def secoes_do_documento(self, arquivo_id: int) -> tuple[tuple[str, str], ...]:
        """``(título, id)`` das seções da nota, na ordem do texto (id ``<doc>#s-NNNN``)."""
        linhas = self._conexao.execute(
            "SELECT titulo, id FROM nos WHERE arquivo_id = ? AND tipo = 'secao' ORDER BY id",
            (arquivo_id,),
        ).fetchall()
        return tuple((str(titulo), str(id_no)) for titulo, id_no in linhas)

    def trecho_por_ancora(self, arquivo_id: int, ancora: str) -> str | None:
        linha = self._conexao.execute(
            "SELECT id FROM nos WHERE arquivo_id = ? AND tipo = 'trecho' AND ancora = ?",
            (arquivo_id, ancora),
        ).fetchone()
        return None if linha is None else str(linha[0])

    # --- notas de entidade (passo 8) ---

    def entidades_do_arquivo(self, arquivo_id: int) -> frozenset[str]:
        """Ids das entidades com nota (norma, julgado, órgão, obra, pessoa) que as ocorrências
        deste arquivo tocam, como origem ou destino."""
        linhas = self._conexao.execute(
            "SELECT n.id FROM nos AS n WHERE n.arquivo_id IS NULL "
            "AND n.tipo IN ('norma', 'julgado', 'orgao', 'obra', 'pessoa') "
            "AND (EXISTS (SELECT 1 FROM arestas AS r WHERE r.arquivo_id = ? AND r.destino = n.id) "
            "OR EXISTS (SELECT 1 FROM arestas AS r WHERE r.arquivo_id = ? AND r.origem = n.id))",
            (arquivo_id, arquivo_id),
        ).fetchall()
        return frozenset(str(id_no) for (id_no,) in linhas)

    def titulo_da_entidade(self, id_no: str) -> str | None:
        """Título do nó entidade, ou ``None`` se ele não existe (ou não é de um tipo com nota)."""
        linha = self._conexao.execute(
            "SELECT titulo FROM nos WHERE id = ? AND arquivo_id IS NULL "
            "AND tipo IN ('norma', 'julgado', 'orgao', 'obra', 'pessoa')",
            (id_no,),
        ).fetchone()
        return None if linha is None else str(linha[0])

    def citacoes_da_entidade(
        self, id_no: str, limite: int | None = None
    ) -> tuple[tuple[str, str], ...]:
        """``(caminho da nota, trecho de origem)`` de cada ocorrência da entidade, sem repetir
        (um item por trecho), na ordem da nota: documento, âncora (``p-9`` antes de ``p-10``)
        e caminho. O trecho tem a forma ``<doc>#^<âncora>``, ``<doc>#b-NNNN`` ou
        ``<doc>#@autores``.

        Dedupe, ordem e ``limite`` são do SQL: só o teto vira objeto Python, por maior que
        seja o número de arestas (``total_de_citacoes_da_entidade`` conta o que passou do teto).
        """
        linhas = self._conexao.execute(
            _SQL_CITACOES, (id_no, id_no, -1 if limite is None else max(limite, 0))
        ).fetchall()
        return tuple((str(caminho), str(trecho)) for caminho, trecho, _ in linhas)

    def total_de_citacoes_da_entidade(self, id_no: str) -> int:
        """Quantos itens ``citacoes_da_entidade`` devolveria sem ``limite``, sem materializá-los."""
        linha = self._conexao.execute(_SQL_CITACOES, (id_no, id_no, 1)).fetchone()
        return 0 if linha is None else int(linha[2])

    # --- invariantes e limpeza ---

    def arestas_sem_no(self) -> tuple[tuple[str, str, str], ...]:
        """(origem, destino, tipo) das arestas cuja origem ou destino não é um nó (invariante)."""
        linhas = self._conexao.execute(
            "SELECT DISTINCT a.origem, a.destino, a.tipo FROM arestas AS a "
            "WHERE NOT EXISTS (SELECT 1 FROM nos WHERE nos.id = a.origem) "
            "OR NOT EXISTS (SELECT 1 FROM nos WHERE nos.id = a.destino) "
            "ORDER BY a.origem, a.destino, a.tipo"
        ).fetchall()
        return tuple((origem, destino, tipo) for origem, destino, tipo in linhas)

    def remover_entidades_orfas(self) -> int:
        """Remove entidades (``arquivo_id`` nulo) sem ocorrência como origem ou destino."""
        with self._atomico():
            orfas = self._conexao.execute(
                "SELECT rid, id FROM nos WHERE arquivo_id IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM arestas WHERE arestas.origem = nos.id) "
                "AND NOT EXISTS (SELECT 1 FROM arestas WHERE arestas.destino = nos.id)"
            ).fetchall()
            for rid, id_no in orfas:
                self._conexao.execute("DELETE FROM trechos_fts WHERE rowid = ?", (rid,))
                self._conexao.execute(
                    "DELETE FROM sinapses WHERE origem = ? OR destino = ?", (id_no, id_no)
                )
                self._conexao.execute("DELETE FROM nos WHERE rid = ?", (rid,))
        return len(orfas)

    def concluir_passada(self) -> None:
        """Fim da passada (passo 9): ``PRAGMA optimize`` e checkpoint passivo do WAL."""
        self._conexao.execute("PRAGMA optimize")
        self._conexao.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
