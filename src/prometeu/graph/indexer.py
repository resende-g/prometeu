"""Indexador incremental do grafo (arquitetura, seção 5, passos 1 a 9; gate G, G10 e G11).

É o **único escritor** do índice (``.prometeu/indice.sqlite``) e só escreve em ``.prometeu/``
e, no passo 8, nas notas de entidade (``prometeu/{normas,julgados,orgaos,obras,pessoas}/``,
por ``graph.entidades``).
O vault é entrada hostil (zona Z2): a varredura não segue link simbólico nem junção, a leitura
tem teto de bytes e confere ``fstat`` antes e depois, e uma nota ruim vira aviso — o indexador
nunca para por causa dela. Logs e avisos só têm código, contagens e caminho relativo da nota:
nunca texto de nota, nem o alvo de um link.

Passos (os números são os da arquitetura):

1. **Trava** do SO (``TravaIndice``): não bloqueante; ocupada → ``INDEX_LOCKED``.
2. **Versões**: ``esquema_versao``, ``prometeu_versao`` ou o mapa de regras diferente do código
   (ou ``reconstruir=True``) → reconstrução em arquivo novo e ``os.replace`` ao final, com o
   aviso ``INDEX_SCHEMA_REBUILT``. Um índice ilegível ou adulterado **não** é apagado sozinho
   (``INDEX_CORRUPT``): só ``reconstruir=True`` o substitui.
3. **Varredura** (``varrer_vault``): ``os.scandir``, sem seguir links, em ordem de caminho.
4. **Detecção**: ``(mtime_ns, tamanho)`` → SHA-256 (hash igual só atualiza o ``mtime``).
5. **Transação por arquivo** (``BEGIN IMMEDIATE``): apaga o derivado, parseia, roda as regras
   em ordem fixa, grava nós, ocorrências, links crus, FTS e diagnósticos e recalcula as
   sinapses dos pares tocados.
6. **Resolução de links**: as ocorrências ``linka`` **não** vêm da regra (que só entrega o
   alvo cru): são recalculadas aqui, a partir de ``links``, para todas as notas processadas e
   para **todas** as que apontam para uma nota criada, removida, renomeada ou editada.
7. **Órfãos**: entidades sem ocorrência saem, com as suas sinapses.
8. **Notas de entidade** (``_notas_de_entidade``): fora das transações, só para as entidades
   afetadas na passada (as que um arquivo processado ou removido citava ou passou a citar, e
   as de notas de entidade relidas ou removidas). Cada nota é regenerada com a proteção por
   hash; as escritas entram no índice na mesma passada, sem contar como mudança do usuário.
9. **Fim**: ``atualizado_em`` (só se algo mudou), ``PRAGMA optimize`` e checkpoint passivo.

A CLI é da G13.

Decisões onde a arquitetura não fixa (revisáveis):

* **Resolução de link**: a chave do alvo é ``chave_do_alvo`` (NFC, minúscula, sem ``.md``).
  1) caminho exato da nota (sem ``.md``); 2) sufixo de caminho em fronteira de pasta — para um
  nome simples, "nome único sem distinguir maiúsculas"; mais de uma nota → ambíguo, não liga
  (``LINK_TARGET_AMBIGUOUS``); nenhuma → ``LINK_TARGET_MISSING``. Só ``./`` e ``../`` são
  relativos à pasta da nota que escreve o link (sem forma guardada, o resto é do vault). Link
  com esquema (``https://``, ``mailto:``) é externo: não gera ocorrência nem aviso. Âncora:
  ``#^bloco`` liga ao trecho, ``#Título`` à seção de mesmo título (sem distinguir maiúsculas);
  âncora que não existe liga à nota.
* **Identidade** (arquitetura 4.2): nota de usuário e nota de **entidade** recebem o id
  ``nota-<16 hex>`` do caminho (o id da nota de entidade é o da entidade, e o nó entidade é de
  quem cita). Dois arquivos gerados com o mesmo ``id``: o primeiro em ordem de caminho fica
  com ele; o outro recebe o id de nota do usuário e o aviso ``INDEX_ID_DUPLICATE`` (o id
  perdido fica na âncora do diagnóstico, para devolvê-lo se o dono sair). Nota de entidade:
  quem fica com o id é a nota do **caminho do próprio id** (a que o passo 8 regenera); uma
  cópia em outro caminho recebe o id de nota do usuário e o mesmo aviso.
* **Falha de nota**: ``ExtractionError`` do parser, regra acima do orçamento de tempo ou
  evidência inválida → aviso, derivado antigo removido, linha em ``arquivos`` com o hash (a
  nota não é relida enquanto não mudar) e o diagnóstico guardado em ``diagnosticos``. Arquivo
  acima do teto de bytes nem é lido (hash vazio na linha). Arquivo ilegível (erro de E/S) fica
  sem linha: é tentado de novo a cada passada.
* **Orçamento de tempo das regras**: conferido entre as regras (uma regra não é interrompida).
* ``.prometeu/ignorar``: um padrão ``fnmatch`` por linha, relativo ao vault, sem distinguir
  maiúsculas; ``#`` começa comentário; vale para pastas (poda) e arquivos.
"""

import fnmatch
import hashlib
import json
import logging
import os
import posixpath
import re
import sqlite3
import stat
import sys
import time
import unicodedata
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Final, NamedTuple
from urllib.parse import unquote

import prometeu
from prometeu.document.contracts import (
    Diagnostic,
    ExtractionError,
    GraphIndexError,
    InputError,
    Severity,
)
from prometeu.graph.entidades import (
    caminho_da_entidade,
    gerar_notas_entidade,
    id_da_entidade_pelo_caminho,
)
from prometeu.graph.modelo import (
    Aresta,
    Evidencia,
    LimitesIndice,
    Link,
    No,
    NotaLida,
    Origem,
    TipoAresta,
)
from prometeu.graph.parser import LeitorMarkdown, _id_do_usuario
from prometeu.graph.regras import (
    RegraEstrutura,
    RegraGrafo,
    RegraJulgados,
    RegraLinks,
    RegraNormas,
    RegraObras,
    RegraOrgaos,
    RegraPessoas,
    RegraTags,
    RegraUrls,
)
from prometeu.graph.regras._comum import ids_dos_trechos
from prometeu.graph.store import (
    ESQUEMA_VERSAO,
    ArquivoIndexado,
    DocumentoIndexado,
    IndiceEscrita,
    ParSinapse,
    abrir_escrita,
    abrir_leitura,
    verificar_fts5_disponivel,
)
from prometeu.vault.layout import INDEX_FOLDER, VaultLayout, is_link

logger = logging.getLogger(__name__)

NOME_INDICE: Final = "indice.sqlite"
NOME_TRAVA: Final = "indice.lock"
NOME_IGNORAR: Final = "ignorar"
NOME_INDICE_NOVO: Final = "indice.sqlite.novo.tmp"

Assinatura = tuple[int, int]  # (mtime_ns, tamanho)

_PASTAS_FIXAS: Final = frozenset({"prometeu/_entrada", "prometeu/anexos"})
_MAX_PADROES: Final = 1000
_MAX_PADRAO: Final = 255
_MAX_IGNORAR_BYTES: Final = 64 * 1024
_PEDACO: Final = 1024 * 1024
_REGRA_LINKS: Final = "links"
_EXTERNO: Final = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://|mailto:", re.IGNORECASE)
_SEGUNDOS: Final = "%Y-%m-%dT%H:%M:%SZ"

_FLAGS_LEITURA: Final = (
    os.O_RDONLY
    | getattr(os, "O_BINARY", 0)
    | getattr(os, "O_NOFOLLOW", 0)  # POSIX: nunca abre um link trocado depois da varredura
    | getattr(os, "O_NONBLOCK", 0)  # POSIX: um FIFO não trava a leitura
)

_agora = time.monotonic  # trocável nos testes do orçamento de tempo

# --- onde o índice mora ------------------------------------------------------------------------

_fora: dict[Path, Path] = {}  # vault -> pasta do índice, quando ela não é ``.prometeu/``


def guardar_indice_fora(vault: Path, pasta: Path | None) -> None:
    """Põe o índice e a trava de ``vault`` em ``pasta``; ``None`` volta para ``.prometeu/``.

    No celular o vault pode estar numa pasta sincronizada (iCloud Drive): o mesmo SQLite aberto
    por dois aparelhos se corrompe. O índice é derivado das notas, então cada aparelho tem o seu.
    Só o aplicativo do celular chama isto, com uma pasta dele; as cópias de segurança e o
    ``ignorar`` continuam em ``.prometeu/``.
    """
    if pasta is None:
        _fora.pop(Path(vault), None)
    else:
        _fora[Path(vault)] = Path(pasta)


def caminho_do_indice(vault: Path) -> Path:
    """Arquivo do índice de ``vault``; não cria nada."""
    return _fora.get(Path(vault), Path(vault) / INDEX_FOLDER) / NOME_INDICE


def _pasta_do_indice(vault: Path) -> Path:
    fora = _fora.get(Path(vault))
    if fora is None:
        return VaultLayout(vault).directory(INDEX_FOLDER, create=True)
    if not Path(vault).is_dir():
        raise InputError("VAULT_NOT_FOUND", "A pasta do vault não existe.")
    fora.mkdir(parents=True, exist_ok=True)
    return fora


# --- passo 1: trava ----------------------------------------------------------------------------

if sys.platform == "win32":
    import msvcrt

    def _travar(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _destravar(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _travar(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _destravar(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class TravaIndice:
    """Trava exclusiva e não bloqueante de ``.prometeu/indice.lock``, do SO.

    O SO a solta se o processo morrer: não há trava velha. ``flock`` (POSIX) e
    ``msvcrt.locking`` (Windows) travam por descritor aberto, então dois objetos no mesmo
    processo também se excluem. Ocupada → ``GraphIndexError`` ``INDEX_LOCKED`` (exit 8).
    """

    __slots__ = ("_fd", "_vault")

    def __init__(self, vault: Path) -> None:
        self._vault = Path(vault)
        self._fd: int | None = None

    def adquirir(self) -> None:
        if self._fd is not None:
            raise RuntimeError("Esta trava já está em posse deste objeto.")
        caminho = _pasta_do_indice(self._vault) / NOME_TRAVA
        try:
            if is_link(os.lstat(caminho)):
                raise InputError("VAULT_PATH_OUTSIDE", "Caminho fora do vault ou não permitido.")
        except FileNotFoundError:
            pass
        fd = os.open(caminho, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        try:
            _travar(fd)
        except (BlockingIOError, PermissionError):
            os.close(fd)
            raise GraphIndexError(
                "INDEX_LOCKED",
                "Outro processo está indexando este vault; tente de novo em instantes.",
            ) from None
        except BaseException:
            os.close(fd)
            raise
        self._fd = fd

    def liberar(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _destravar(fd)
        finally:
            os.close(fd)

    def __enter__(self) -> "TravaIndice":
        self.adquirir()
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        valor: BaseException | None,
        pilha: TracebackType | None,
    ) -> None:
        self.liberar()


# --- resultado ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ResultadoIndexacao:
    """Contagens de uma passada e os avisos (``Diagnostic``, sem texto de documento).

    ``adiados`` são arquivos que ficaram para a próxima passada (mudaram durante a leitura ou
    ainda não estáveis no ``--watch``). Iterar o resultado percorre os avisos.
    """

    novos: int = 0
    alterados: int = 0
    removidos: int = 0
    inalterados: int = 0
    adiados: int = 0
    avisos: tuple[Diagnostic, ...] = ()
    reconstruido: bool = False
    geracao: int = 0

    def __iter__(self) -> Iterator[Diagnostic]:
        return iter(self.avisos)


# --- passo 3: varredura ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Varredura:
    """Notas ``*.md`` do vault: caminho NFC → ``(mtime_ns, tamanho)``, mais os avisos de links."""

    arquivos: Mapping[str, Assinatura]
    reais: Mapping[str, str]  # caminho NFC → caminho como o sistema de arquivos o guarda
    avisos: tuple[Diagnostic, ...] = ()


def _nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def carregar_padroes_ignorar(vault: Path) -> tuple[str, ...]:
    """Padrões de ``.prometeu/ignorar`` (um ``fnmatch`` por linha; ``#`` comenta), em minúscula."""
    caminho = Path(vault) / INDEX_FOLDER / NOME_IGNORAR
    try:
        if is_link(os.lstat(caminho)):
            return ()
        with caminho.open("rb") as arquivo:
            bruto = arquivo.read(_MAX_IGNORAR_BYTES + 1)
    except OSError:
        return ()
    padroes: list[str] = []
    for linha in bruto[:_MAX_IGNORAR_BYTES].decode("utf-8", errors="replace").splitlines():
        padrao = _nfc(linha.strip()).casefold().rstrip("/").removeprefix("./").lstrip("/")
        if padrao and not padrao.startswith("#") and len(padrao) <= _MAX_PADRAO:
            padroes.append(padrao)
        if len(padroes) >= _MAX_PADROES:
            break
    return tuple(padroes)


def _ignorado(relativo: str, padroes: tuple[str, ...]) -> bool:
    chave = relativo.casefold()
    return chave in _PASTAS_FIXAS or any(fnmatch.fnmatchcase(chave, p) for p in padroes)


def varrer_vault(vault: Path, *, padroes: tuple[str, ...] | None = None) -> Varredura:
    """Percorre o vault sem seguir link simbólico nem junção, ignorando o que a P7 manda.

    Ignora nomes iniciados por ``.`` (``.obsidian``, ``.trash``, ``.git``, ``.prometeu`` e os
    temporários do publicador), ``prometeu/_entrada``, ``prometeu/anexos`` e o que casar
    ``.prometeu/ignorar``. Só ``*.md`` regular. Link (arquivo ``.md`` ou pasta) vira
    ``INDEX_NOTE_SKIPPED``; pasta ilegível também.
    """
    raiz = Path(vault)
    if not raiz.is_dir():
        raise InputError("VAULT_NOT_FOUND", "A pasta do vault não existe.")
    if padroes is None:
        padroes = carregar_padroes_ignorar(raiz)
    encontrados: dict[str, tuple[str, Assinatura]] = {}
    avisos: list[Diagnostic] = []
    pilha = [""]
    while pilha:
        pasta = pilha.pop()
        try:
            with os.scandir(raiz / pasta if pasta else raiz) as iterador:
                entradas = sorted(iterador, key=lambda entrada: entrada.name)
        except OSError:
            motivo = "pasta ilegível"
            avisos.append(_aviso("INDEX_NOTE_SKIPPED", _nfc(pasta) or ".", motivo))
            continue
        for entrada in entradas:
            nome = entrada.name
            if nome.startswith("."):
                continue
            real = f"{pasta}/{nome}" if pasta else nome
            relativo = _nfc(real)
            if _ignorado(relativo, padroes):
                continue
            try:
                info = entrada.stat(follow_symlinks=False)
            except OSError:
                continue  # sumiu entre o scandir e o stat
            if is_link(info):
                if nome.endswith(".md") or _aponta_para_pasta(entrada):
                    motivo = "link simbólico ou junção; não seguido"
                    avisos.append(_aviso("INDEX_NOTE_SKIPPED", relativo, motivo))
            elif stat.S_ISDIR(info.st_mode):
                pilha.append(real)
            elif stat.S_ISREG(info.st_mode) and nome.endswith(".md"):
                encontrados.setdefault(relativo, (real, (info.st_mtime_ns, info.st_size)))
    ordenados = dict(sorted(encontrados.items()))
    return Varredura(
        arquivos={caminho: assinatura for caminho, (_, assinatura) in ordenados.items()},
        reais={caminho: real for caminho, (real, _) in ordenados.items()},
        avisos=tuple(avisos),
    )


def _aponta_para_pasta(entrada: os.DirEntry[str]) -> bool:
    try:
        return entrada.is_dir(follow_symlinks=True)
    except OSError:
        return False


def _aviso(codigo: str, caminho: str, motivo: str, *, contagem: int = 1) -> Diagnostic:
    return Diagnostic(codigo, f"{caminho}: {motivo}.", Severity.WARNING, count=contagem)


# --- passo 4: leitura --------------------------------------------------------------------------


class _ArquivoMudou(Exception):
    """O ``fstat`` depois da leitura difere do de antes (``INDEX_FILE_CHANGED``)."""


class _ArquivoIlegivel(Exception):
    """Não abriu, não é arquivo regular ou deu erro de E/S."""


class _ArquivoGrande(Exception):
    def __init__(self, assinatura: Assinatura) -> None:
        super().__init__("acima do teto")
        self.assinatura = assinatura


def _ler_arquivo(caminho: Path, maximo: int) -> tuple[bytes, Assinatura]:
    """Lê a nota com teto e confere ``fstat`` antes e depois (exatamente duas leituras)."""
    try:
        fd = os.open(caminho, _FLAGS_LEITURA)
    except OSError:
        raise _ArquivoIlegivel from None
    try:
        antes = os.fstat(fd)
        if not stat.S_ISREG(antes.st_mode):
            raise _ArquivoIlegivel
        assinatura = (antes.st_mtime_ns, antes.st_size)
        if antes.st_size > maximo:
            raise _ArquivoGrande(assinatura)
        partes: list[bytes] = []
        lido = 0
        while lido <= maximo:  # um byte além do teto basta para saber que cresceu
            pedaco = os.read(fd, min(_PEDACO, maximo + 1 - lido))
            if not pedaco:
                break
            partes.append(pedaco)
            lido += len(pedaco)
        depois = os.fstat(fd)
    except OSError:
        raise _ArquivoIlegivel from None
    finally:
        os.close(fd)
    dados = b"".join(partes)
    if (depois.st_mtime_ns, depois.st_size) != assinatura or len(dados) != antes.st_size:
        raise _ArquivoMudou
    return dados, assinatura


# --- chaves de link ----------------------------------------------------------------------------


def _chave_do_caminho(caminho: str) -> str:
    chave = _nfc(caminho).casefold()
    return chave[:-3] if chave.endswith(".md") else chave


def _sufixos(chave: str) -> list[str]:
    """``a/b/c`` → ``a/b/c``, ``b/c``, ``c``: os nomes pelos quais a nota pode ser citada."""
    partes = chave.split("/")
    return ["/".join(partes[i:]) for i in range(len(partes))]


def _normalizar_alvo(alvo: str, caminho_da_nota: str) -> str:
    """Só ``./`` e ``../`` são relativos à pasta da nota; ``%20`` vira espaço em alvo sem espaço."""
    alvo = alvo.strip()
    if "%" in alvo and " " not in alvo:
        alvo = unquote(alvo)
    if alvo.startswith(("./", "../")):
        juntado = posixpath.normpath(posixpath.join(posixpath.dirname(caminho_da_nota), alvo))
        if juntado != "." and not juntado.startswith(".."):
            return juntado
    return alvo


def _titulo_de_ancora(texto: str) -> str:
    return " ".join(_nfc(texto).casefold().split())


# --- regras ------------------------------------------------------------------------------------


def _montar_regras(limites: LimitesIndice) -> tuple[RegraGrafo, ...]:
    """Ordem fixa: estrutura, links, tags, urls e as de entidades."""
    return (
        RegraEstrutura(limites),
        RegraLinks(limites),
        RegraTags(limites),
        RegraUrls(limites),
        RegraNormas(limites),
        RegraJulgados(limites),
        RegraOrgaos(limites),
        RegraObras(limites),
        RegraPessoas(limites),
    )


def _mapa_de_regras(regras: tuple[RegraGrafo, ...]) -> str:
    return json.dumps({regra.nome: regra.versao for regra in regras}, sort_keys=True)


class _NotaPulada(Exception):
    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo


@dataclass(frozen=True, slots=True)
class _Extraido:
    nos: tuple[No, ...]
    arestas: tuple[Aresta, ...]
    diagnosticos: tuple[Diagnostic, ...]
    textos: Mapping[str, str]


_MENSAGEM_EVIDENCIA: Final = "a extração devolveu uma evidência inválida"
_MENSAGEM_ORCAMENTO: Final = "as regras passaram do orçamento de tempo"


def _evidencia_valida(nota: NotaLida, aresta: Aresta, textos: Mapping[str, str]) -> bool:
    evidencia = aresta.evidencia
    if evidencia.arquivo != nota.caminho:
        return False
    texto = textos.get(evidencia.trecho)
    if texto is None:  # pseudotrecho do frontmatter: "<doc>#@tags", "<doc>#@autores"
        return evidencia.trecho.startswith(f"{nota.id}#@")
    return evidencia.fim <= len(texto)


# --- estado de uma passada ---------------------------------------------------------------------


@dataclass(slots=True)
class _Passada:
    indice: IndiceEscrita
    raiz: Path
    limites: LimitesIndice
    regras: tuple[RegraGrafo, ...]
    varredura: Varredura
    conhecidos: dict[str, ArquivoIndexado]
    leitor: LeitorMarkdown = field(default_factory=LeitorMarkdown)
    avisos: list[Diagnostic] = field(default_factory=list)
    chaves: set[str] = field(default_factory=set)
    a_resolver: set[int] = field(default_factory=set)
    extras: set[str] = field(default_factory=set)
    entidades: set[str] = field(default_factory=set)  # entidades afetadas: passo 8
    novos: int = 0
    alterados: int = 0
    removidos: int = 0
    inalterados: int = 0
    adiados: int = 0


def _contar(p: _Passada, existente: ArquivoIndexado | None) -> None:
    if existente is None:
        p.novos += 1
    elif existente.mtime_ns >= 0:  # mtime_ns < 0: reprocesso interno, não é mudança do usuário
        p.alterados += 1


def _avisar_diagnosticos(p: _Passada, caminho: str, diagnosticos: tuple[Diagnostic, ...]) -> None:
    for d in diagnosticos:
        p.avisos.append(Diagnostic(d.code, f"{caminho}: {d.message}", d.severity, count=d.count))


def _promover(p: _Passada, id_antigo: str | None, id_novo: str | None, arquivo_id: int) -> None:
    """A nota deixou de ter ``id_antigo``: o primeiro em ordem de caminho que o perdeu o retoma."""
    if id_antigo is None or id_antigo == id_novo:
        return
    for outro_id, caminho in p.indice.reivindicadores_do_id(id_antigo):
        if outro_id != arquivo_id:
            _marcar_sujo(p, outro_id, caminho)
            return


def _marcar_sujo(p: _Passada, arquivo_id: int, caminho: str) -> None:
    p.indice.marcar_para_reprocessar(arquivo_id)
    atual = p.conhecidos.get(caminho)
    if atual is not None:
        p.conhecidos[caminho] = replace(atual, mtime_ns=-1, sha256="")
    p.extras.add(caminho)


def _chaves_afetadas(p: _Passada, caminho: str) -> None:
    p.chaves.update(_sufixos(_chave_do_caminho(caminho)))


def _afetar_pelo_caminho(p: _Passada, caminho: str, origem: Origem) -> None:
    """Nota de entidade (relida, falha ou removida): a entidade do nome dela é conferida no
    passo 8 (pode ser preciso recriar a nota, ou regenerá-la órfã)."""
    if origem is Origem.ENTIDADE:
        id_entidade = id_da_entidade_pelo_caminho(caminho)
        if id_entidade is not None:
            p.entidades.add(id_entidade)


# --- passo 5: uma nota -------------------------------------------------------------------------


def _processar_arquivo(p: _Passada, caminho: str) -> None:
    existente = p.conhecidos.get(caminho)
    try:
        dados, assinatura = _ler_arquivo(
            p.raiz / p.varredura.reais[caminho], p.limites.max_nota_bytes
        )
    except _ArquivoMudou:
        p.adiados += 1
        p.avisos.append(_aviso("INDEX_FILE_CHANGED", caminho, "o arquivo mudou durante a leitura"))
        return
    except _ArquivoIlegivel:
        _remover_sem_linha(p, caminho, existente)
        p.avisos.append(_aviso("INDEX_NOTE_SKIPPED", caminho, "o arquivo não pôde ser lido"))
        return
    except _ArquivoGrande as grande:
        mensagem = "a nota passa do teto de bytes e não foi lida"
        _registrar_falha(p, caminho, existente, grande.assinatura, "", "INDEX_LIMIT", mensagem)
        return

    sha256 = hashlib.sha256(dados).hexdigest()
    if existente is not None and existente.sha256 == sha256:
        p.indice.gravar_arquivo(
            caminho,
            mtime_ns=assinatura[0],
            tamanho=assinatura[1],
            sha256=sha256,
            origem=existente.origem,
        )
        p.conhecidos[caminho] = replace(existente, mtime_ns=assinatura[0], tamanho=assinatura[1])
        p.inalterados += 1
        return

    try:
        nota = p.leitor.ler(caminho, dados, p.limites)
    except ExtractionError as erro:
        _registrar_falha(p, caminho, existente, assinatura, sha256, erro.code, str(erro))
        return
    try:
        _gravar_nota(p, caminho, existente, assinatura, sha256, nota)
    except _NotaPulada as pulada:
        _registrar_falha(p, caminho, existente, assinatura, sha256, pulada.codigo, str(pulada))
    except sqlite3.IntegrityError:  # rede de segurança: id repetido que a identidade não previu
        mensagem = "o id da nota colide com outro nó do índice"
        _registrar_falha(p, caminho, existente, assinatura, sha256, "INDEX_NOTE_SKIPPED", mensagem)


def _extrair(p: _Passada, nota: NotaLida) -> _Extraido:
    ids = ids_dos_trechos(nota)
    textos = {ids[trecho.ancora]: trecho.texto for trecho in nota.trechos}
    nos: dict[str, No] = {}
    arestas: list[Aresta] = []
    diagnosticos: list[Diagnostic] = list(nota.diagnosticos)
    inicio = _agora()
    for regra in p.regras:
        extracao = regra.extrair(nota)
        if _agora() - inicio > p.limites.orcamento_regras_s:
            raise _NotaPulada("INDEX_LIMIT", _MENSAGEM_ORCAMENTO)
        for no in extracao.nos:
            nos.setdefault(no.id, no)
        if regra.nome != _REGRA_LINKS:  # os `linka` saem da resolução (passo 6), não da regra
            arestas.extend(extracao.arestas)
        diagnosticos.extend(extracao.diagnosticos)
    if not all(_evidencia_valida(nota, aresta, textos) for aresta in arestas):
        raise _NotaPulada("INDEX_NOTE_SKIPPED", _MENSAGEM_EVIDENCIA)
    return _Extraido(tuple(nos.values()), tuple(arestas), tuple(diagnosticos), textos)


def _links_para_gravar(nota: NotaLida) -> list[Link]:
    return [
        replace(link, alvo=_normalizar_alvo(link.alvo, nota.caminho))
        for link in nota.links
        if not _EXTERNO.match(link.alvo.strip())
    ]


def _gravar_nota(
    p: _Passada,
    caminho: str,
    existente: ArquivoIndexado | None,
    assinatura: Assinatura,
    sha256: str,
    nota: NotaLida,
) -> None:
    indice = p.indice
    reivindicado = nota.id if nota.origem is Origem.PROMETEU else None
    declarado = nota.id if nota.origem is Origem.ENTIDADE else None
    # nota de entidade fora do caminho do próprio id: cópia do usuário (o dono do id é a do caminho)
    copia = declarado is not None and caminho_da_entidade(declarado) not in (None, caminho)
    perdeu = False
    demotar: tuple[int, str] | None = None
    if reivindicado is not None:
        dono = indice.dono_do_id(reivindicado)
        if dono is not None and dono[1] != caminho:
            if caminho < dono[1]:
                demotar = dono  # esta nota fica com o id; a outra é refeita sem ele
            else:
                perdeu = True
    if perdeu or nota.origem is Origem.ENTIDADE:
        nota = replace(nota, id=_id_do_usuario(caminho))
    extraido = _extrair(p, nota)
    diagnosticos = extraido.diagnosticos

    with indice.transacao():
        pares: set[ParSinapse] = set()
        id_antigo = None
        if existente is not None:
            id_antigo = indice.id_do_documento(existente.id)
            p.entidades |= indice.entidades_do_arquivo(existente.id)
            pares |= indice.apagar_derivado(existente.id)
        if demotar is not None:
            pares |= indice.apagar_derivado(demotar[0])
            _marcar_sujo(p, demotar[0], demotar[1])
        arquivo_id = indice.gravar_arquivo(
            caminho,
            mtime_ns=assinatura[0],
            tamanho=assinatura[1],
            sha256=sha256,
            origem=nota.origem,
        )
        indice.gravar_nos(arquivo_id, extraido.nos, textos=extraido.textos)
        pares |= indice.gravar_arestas(arquivo_id, extraido.arestas)
        indice.gravar_links(arquivo_id, _links_para_gravar(nota))
        indice.gravar_diagnosticos(arquivo_id, diagnosticos)
        if perdeu and reivindicado is not None:
            indice.gravar_diagnostico_ancorado(
                arquivo_id, "INDEX_ID_DUPLICATE", Severity.WARNING, reivindicado
            )
        if copia and declarado is not None:
            indice.gravar_diagnostico_ancorado(
                arquivo_id, "INDEX_ID_DUPLICATE", Severity.WARNING, declarado
            )
        indice.recalcular_sinapses(pares)
        _promover(p, id_antigo, nota.id, arquivo_id)
        p.entidades |= indice.entidades_do_arquivo(arquivo_id)
        indice.incrementar_geracao()

    _contar(p, existente)
    p.conhecidos[caminho] = ArquivoIndexado(
        arquivo_id, caminho, assinatura[0], assinatura[1], sha256, nota.origem
    )
    _chaves_afetadas(p, caminho)
    p.a_resolver.add(arquivo_id)
    _avisar_diagnosticos(p, caminho, diagnosticos)
    if declarado is not None:  # a nota de entidade (re)lida pede conferência no passo 8
        p.entidades.add(declarado)
        _afetar_pelo_caminho(p, caminho, nota.origem)
    if perdeu:
        mensagem = "outro arquivo gerado já tem este id; a nota recebeu um id de nota do usuário"
        p.avisos.append(_aviso("INDEX_ID_DUPLICATE", caminho, mensagem))
    if copia:
        mensagem = (
            "a nota de entidade não está no caminho do próprio id (cópia?); "
            "ela recebeu um id de nota do usuário"
        )
        p.avisos.append(_aviso("INDEX_ID_DUPLICATE", caminho, mensagem))


def _registrar_falha(
    p: _Passada,
    caminho: str,
    existente: ArquivoIndexado | None,
    assinatura: Assinatura,
    sha256: str,
    codigo: str,
    mensagem: str,
) -> None:
    """Nota inteira de fora: o derivado antigo sai, a linha fica (a nota não é relida)."""
    indice = p.indice
    with indice.transacao():
        pares: set[ParSinapse] = set()
        id_antigo = None
        if existente is not None:
            id_antigo = indice.id_do_documento(existente.id)
            p.entidades |= indice.entidades_do_arquivo(existente.id)
            pares |= indice.apagar_derivado(existente.id)
        arquivo_id = indice.gravar_arquivo(
            caminho,
            mtime_ns=assinatura[0],
            tamanho=assinatura[1],
            sha256=sha256,
            origem=Origem.USUARIO,
        )
        indice.gravar_diagnosticos(arquivo_id, [Diagnostic(codigo, mensagem, Severity.WARNING)])
        indice.recalcular_sinapses(pares)
        _promover(p, id_antigo, None, arquivo_id)
        indice.incrementar_geracao()
    _contar(p, existente)
    p.conhecidos[caminho] = ArquivoIndexado(
        arquivo_id, caminho, assinatura[0], assinatura[1], sha256, Origem.USUARIO
    )
    if existente is not None:
        _afetar_pelo_caminho(p, caminho, existente.origem)
    _chaves_afetadas(p, caminho)
    p.avisos.append(_aviso(codigo, caminho, mensagem))


def _remover_sem_linha(p: _Passada, caminho: str, existente: ArquivoIndexado | None) -> None:
    if existente is None:
        return
    _remover_arquivo(p, caminho, existente)
    _contar(p, existente)


def _remover_arquivo(p: _Passada, caminho: str, existente: ArquivoIndexado) -> None:
    indice = p.indice
    with indice.transacao():
        id_antigo = indice.id_do_documento(existente.id)
        p.entidades |= indice.entidades_do_arquivo(existente.id)
        pares = indice.apagar_arquivo(existente.id)
        indice.recalcular_sinapses(pares)
        _promover(p, id_antigo, None, existente.id)
        indice.incrementar_geracao()
    _afetar_pelo_caminho(p, caminho, existente.origem)
    p.conhecidos.pop(caminho, None)
    _chaves_afetadas(p, caminho)


# --- passo 6: resolução de links ---------------------------------------------------------------


class _Resolvedor:
    """Resolve a chave de um link contra as notas que estão no índice."""

    def __init__(self, indice: IndiceEscrita) -> None:
        self._indice = indice
        documentos = indice.documentos()
        self.por_arquivo = {d.arquivo_id: d for d in documentos}
        self._por_caminho: dict[str, list[DocumentoIndexado]] = defaultdict(list)
        self._por_sufixo: dict[str, list[DocumentoIndexado]] = defaultdict(list)
        for documento in documentos:
            chave = _chave_do_caminho(documento.caminho)
            self._por_caminho[chave].append(documento)
            for sufixo in _sufixos(chave):
                self._por_sufixo[sufixo].append(documento)
        self._secoes: dict[int, tuple[tuple[str, str], ...]] = {}

    def alvo(self, chave: str) -> tuple[str, DocumentoIndexado | None]:
        """``("ok", nota)``, ``("ambiguo", None)`` ou ``("ausente", None)``."""
        for candidatas in (self._por_caminho.get(chave, []), self._por_sufixo.get(chave, [])):
            if len(candidatas) == 1:
                return "ok", candidatas[0]
            if candidatas:
                return "ambiguo", None
        return "ausente", None

    def destino(self, documento: DocumentoIndexado, ancora: str | None) -> str:
        if not ancora:
            return documento.id
        if ancora.startswith("^"):
            return self._indice.trecho_por_ancora(documento.arquivo_id, ancora[1:]) or documento.id
        if documento.arquivo_id not in self._secoes:
            self._secoes[documento.arquivo_id] = self._indice.secoes_do_documento(
                documento.arquivo_id
            )
        desejado = _titulo_de_ancora(ancora.rsplit("#", 1)[-1])
        for titulo, id_secao in self._secoes[documento.arquivo_id]:
            if _titulo_de_ancora(titulo) == desejado:
                return id_secao
        return documento.id


def _resolver_links(p: _Passada) -> None:
    indice = p.indice
    for chave in sorted(p.chaves):
        p.a_resolver.update(indice.arquivos_com_link_para(chave))
    if not p.a_resolver:
        return
    resolvedor = _Resolvedor(indice)
    for arquivo_id in sorted(p.a_resolver):
        proprio = resolvedor.por_arquivo.get(arquivo_id)
        if proprio is None:  # arquivo sumiu ou ficou fora do índice: sem links a resolver
            continue
        links = indice.links_do_arquivo(arquivo_id)
        if not links:
            continue
        arestas: list[Aresta] = []
        ausentes = ambiguos = 0
        for link in links:
            estado, documento = (
                ("ok", proprio) if link.alvo_chave == "" else resolvedor.alvo(link.alvo_chave)
            )
            if documento is None:
                ausentes += estado == "ausente"
                ambiguos += estado == "ambiguo"
                continue
            evidencia = Evidencia(
                proprio.caminho,
                link.origem,
                link.inicio,
                link.fim,
                _REGRA_LINKS,
                RegraLinks.versao,
                prometeu.__version__,
            )
            destino = resolvedor.destino(documento, link.ancora_alvo)
            arestas.append(Aresta(link.origem, destino, TipoAresta.LINKA, evidencia))
        diagnosticos = [
            Diagnostic(codigo, mensagem, Severity.WARNING, count=quantos)
            for codigo, mensagem, quantos in (
                ("LINK_TARGET_MISSING", "links sem nota de destino", ausentes),
                (
                    "LINK_TARGET_AMBIGUOUS",
                    "links com mais de uma nota de destino possível",
                    ambiguos,
                ),
            )
            if quantos
        ]
        with indice.transacao():
            pares = set(indice.apagar_arestas_do_tipo(arquivo_id, TipoAresta.LINKA))
            indice.apagar_diagnosticos(arquivo_id, "LINK_TARGET_MISSING")
            indice.apagar_diagnosticos(arquivo_id, "LINK_TARGET_AMBIGUOUS")
            pares |= indice.gravar_arestas(arquivo_id, arestas)
            indice.gravar_diagnosticos(arquivo_id, diagnosticos)
            indice.recalcular_sinapses(pares)
            indice.incrementar_geracao()
        _avisar_diagnosticos(p, proprio.caminho, tuple(diagnosticos))


# --- a passada ---------------------------------------------------------------------------------


def _executar_passada(
    indice: IndiceEscrita,
    raiz: Path,
    limites: LimitesIndice,
    regras: tuple[RegraGrafo, ...],
    somente: Mapping[str, Assinatura] | None,
) -> _Passada:
    varredura = varrer_vault(raiz)
    p = _Passada(indice, raiz, limites, regras, varredura, dict(indice.arquivos()))
    p.avisos.extend(varredura.avisos)

    for caminho in sorted(set(p.conhecidos) - set(varredura.arquivos)):  # passo 4: ausentes
        _remover_arquivo(p, caminho, p.conhecidos[caminho])
        p.removidos += 1

    for caminho, assinatura in varredura.arquivos.items():
        existente = p.conhecidos.get(caminho)
        if existente is not None and (existente.mtime_ns, existente.tamanho) == assinatura:
            p.inalterados += 1
            continue
        interno = existente is not None and existente.mtime_ns < 0
        if somente is not None and not interno and somente.get(caminho) != assinatura:
            p.adiados += 1
            continue
        _processar_arquivo(p, caminho)

    while p.extras:  # notas que perderam ou retomaram um id: refeitas depois do que as mudou
        caminho = min(p.extras)
        p.extras.discard(caminho)
        existente = p.conhecidos.get(caminho)
        if existente is not None and existente.mtime_ns < 0 and caminho in varredura.arquivos:
            _processar_arquivo(p, caminho)

    _resolver_links(p)
    return p


# --- passo 8: notas de entidade ----------------------------------------------------------------


def _notas_de_entidade(p: _Passada) -> None:
    """Passo 8, fora das transações: gera e publica a nota de cada entidade afetada.

    As notas escritas entram no índice na mesma passada (assim a passada seguinte vê o que já
    está em dia e não escreve nada). Elas são saída: só a seção do usuário é lida, então
    reler uma nota recém-gerada não acrescenta ocorrência alguma e não afeta mais entidade;
    por isso uma rodada basta. As contagens da passada contam o que o usuário mexeu, não o que
    o próprio indexador escreveu.
    """
    afetadas = set(p.entidades)
    p.entidades.clear()
    if not afetadas:
        return
    resultado = gerar_notas_entidade(
        p.indice, VaultLayout(p.raiz), afetadas, max_citado_em=p.limites.max_citado_em
    )
    p.avisos.extend(resultado.avisos)
    if not resultado.escritas:
        return
    contagens = (p.novos, p.alterados, p.inalterados)
    reais = {**p.varredura.reais, **{caminho: caminho for caminho in resultado.escritas}}
    p.varredura = replace(p.varredura, reais=reais)
    p.chaves.clear()
    p.a_resolver.clear()
    for caminho in resultado.escritas:
        _processar_arquivo(p, caminho)
    p.novos, p.alterados, p.inalterados = contagens
    _resolver_links(p)
    p.entidades.clear()
    p.indice.remover_entidades_orfas()


def _geracao_anterior(db: Path) -> int | None:
    """Geração do índice que vai ser trocado, se ele ainda for legível (senão ``None``)."""
    try:
        conexao = abrir_leitura(db, verificar_integridade=False)
    except (GraphIndexError, sqlite3.Error):
        return None
    try:
        linha = conexao.execute("SELECT valor FROM meta WHERE chave = 'geracao'").fetchone()
        return int(linha[0]) if linha is not None else None
    except (sqlite3.Error, ValueError):
        return None
    finally:
        conexao.close()


def _versoes_diferem(indice: IndiceEscrita, mapa_de_regras: str) -> bool:
    meta = indice.meta()
    return (
        meta.get("esquema_versao") != str(ESQUEMA_VERSAO)
        or meta.get("prometeu_versao") != prometeu.__version__
        or meta.get("regras") != mapa_de_regras
    )


def _apagar_sqlite(db: Path) -> None:
    for sufixo in ("", "-wal", "-shm", "-journal"):
        try:
            os.unlink(f"{db}{sufixo}")
        except FileNotFoundError:
            pass


def _trocar_indice(novo: Path, db: Path) -> None:
    """``os.replace`` do índice novo; os arquivos ``-wal``/``-shm`` do antigo não valem para ele."""
    for sufixo in ("-wal", "-shm", "-journal"):
        try:
            os.unlink(f"{db}{sufixo}")
        except FileNotFoundError:
            pass
        except OSError:
            raise _indice_em_uso() from None
    try:
        os.replace(novo, db)
    except PermissionError:
        raise _indice_em_uso() from None


def _indice_em_uso() -> GraphIndexError:
    return GraphIndexError(
        "INDEX_LOCKED",
        "O índice está aberto por um leitor (MCP ou web); feche-o e reconstrua de novo.",
    )


class _Aberto(NamedTuple):
    indice: IndiceEscrita
    destino: Path  # onde o índice está sendo escrito (o arquivo novo, numa reconstrução)
    reconstruido: bool
    criado: bool  # não havia índice


def _abrir_indice(db: Path, mapa_de_regras: str, *, reconstruir: bool) -> _Aberto:
    """Passo 2: abre o índice, ou prepara o arquivo novo se ele precisa ser reconstruído."""
    if not db.exists():
        indice = abrir_escrita(db)
        _gravar_versoes(indice, mapa_de_regras)
        return _Aberto(indice, db, False, True)
    if is_link(os.lstat(db)):
        raise InputError("VAULT_PATH_OUTSIDE", "Caminho fora do vault ou não permitido.")
    if not reconstruir:
        indice = abrir_escrita(db)  # adulterado ou corrompido: INDEX_CORRUPT, sem apagar nada
        if not _versoes_diferem(indice, mapa_de_regras):
            return _Aberto(indice, db, False, False)
        indice.fechar()
    novo = db.with_name(NOME_INDICE_NOVO)
    _apagar_sqlite(novo)  # sobra de uma reconstrução interrompida
    anterior = _geracao_anterior(db)
    indice = abrir_escrita(novo)
    try:
        indice.gravar_meta("geracao", str(int(time.time()) if anterior is None else anterior + 1))
        _gravar_versoes(indice, mapa_de_regras)
    except BaseException:
        indice.fechar()
        _apagar_sqlite(novo)
        raise
    return _Aberto(indice, novo, True, False)


def _gravar_versoes(indice: IndiceEscrita, mapa_de_regras: str) -> None:
    indice.gravar_meta("esquema_versao", str(ESQUEMA_VERSAO))
    indice.gravar_meta("prometeu_versao", prometeu.__version__)
    indice.gravar_meta("regras", mapa_de_regras)


def indexar_vault(
    vault: Path,
    *,
    reconstruir: bool = False,
    limites: LimitesIndice | None = None,
    somente: Mapping[str, Assinatura] | None = None,
) -> ResultadoIndexacao:
    """Uma passada do indexador sobre ``vault`` (passos 1 a 7 e 9 da arquitetura, seção 5).

    ``reconstruir`` refaz o índice do zero em arquivo novo e o troca por ``os.replace`` (a
    única forma de substituir um índice adulterado). ``somente`` é do ``--watch``: só os
    arquivos novos ou alterados cuja assinatura ``(mtime_ns, tamanho)`` bate com ela são
    processados; os outros ficam para a próxima passada (``adiados``). Pega e solta a trava
    do índice dentro da própria chamada; ocupada → ``GraphIndexError`` ``INDEX_LOCKED``.
    """
    raiz = Path(vault)
    limites = limites or LimitesIndice()
    with TravaIndice(raiz):
        return _indexar(raiz, limites, reconstruir, somente)


def _indexar(
    raiz: Path,
    limites: LimitesIndice,
    reconstruir: bool,
    somente: Mapping[str, Assinatura] | None,
) -> ResultadoIndexacao:
    verificar_fts5_disponivel()
    db = _pasta_do_indice(raiz) / NOME_INDICE
    regras = _montar_regras(limites)
    mapa = _mapa_de_regras(regras)
    indice, destino, reconstruido, criado = _abrir_indice(db, mapa, reconstruir=reconstruir)
    try:
        geracao_inicial = int(indice.ler_meta("geracao") or 0)
        passada = _executar_passada(indice, raiz, limites, regras, somente)
        if int(indice.ler_meta("geracao") or 0) != geracao_inicial:
            indice.remover_entidades_orfas()  # passo 7
        _notas_de_entidade(passada)  # passo 8
        geracao = int(indice.ler_meta("geracao") or 0)
        mudou = geracao != geracao_inicial
        if mudou or reconstruido or criado:
            indice.gravar_meta("atualizado_em", datetime.now(UTC).strftime(_SEGUNDOS))
        indice.concluir_passada()
    except BaseException:
        indice.fechar()
        if reconstruido:
            _apagar_sqlite(destino)
        raise
    indice.fechar()
    avisos = list(passada.avisos)
    if reconstruido:
        _trocar_indice(destino, db)
        motivo = (
            "reconstrução pedida" if reconstruir else "versão do esquema, das regras ou do Prometeu"
        )
        avisos.insert(
            0, Diagnostic("INDEX_SCHEMA_REBUILT", f"Índice reconstruído do zero: {motivo}.")
        )
    logger.info(
        "Indexação: %d novos, %d alterados, %d removidos, %d inalterados, %d adiados, %d avisos",
        passada.novos,
        passada.alterados,
        passada.removidos,
        passada.inalterados,
        passada.adiados,
        len(avisos),
    )
    return ResultadoIndexacao(
        novos=passada.novos,
        alterados=passada.alterados,
        removidos=passada.removidos,
        inalterados=passada.inalterados,
        adiados=passada.adiados,
        avisos=tuple(avisos),
        reconstruido=reconstruido,
        geracao=geracao,
    )
