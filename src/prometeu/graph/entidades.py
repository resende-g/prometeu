"""Notas de entidade (arquitetura, seções 4.2 e 5 passo 8, P8; gate G, G11).

Cada entidade citada (norma, julgado, órgão, obra, pessoa) ganha uma nota em
``prometeu/{normas,julgados,orgaos,obras,pessoas}/<id sem o prefixo do tipo>.md``, com o
frontmatter gerado, a seção "Citado em" (ordenada por documento e âncora, com teto) e, depois
da sentinela, a seção do usuário. A nota é **saída** do indexador: ele a lê de volta só na
seção do usuário, então regenerá-la não cria laço.

Garantias:

* **Só nas cinco pastas.** O nome vem de ``destino_da_entidade`` (tipo → pasta, resto do id →
  nome) e passa por ``check_name``; id fora do padrão ou nome recusado vira aviso
  ``INDEX_NOTE_SKIPPED`` e nada é escrito. Pasta de ``publicar_notas_entidade`` fora das cinco
  levanta ``InputError`` (``VAULT_PATH_OUTSIDE``).
* **Nunca sobrescreve o que é do usuário.** A escrita é ``vault.publish.publish_note`` (hash da
  parte gerada, ``os.link``/``os.replace`` só depois de conferir os bytes, pasta fixada). Parte
  gerada editada à mão, nota do usuário no mesmo nome ou nota gerada de outra entidade → nada é
  escrito e sai o aviso ``INDEX_ENTITY_NOTE_EDITED``. A seção do usuário e as chaves extras do
  frontmatter (``tags``...) são preservadas a cada regeneração.
* **Nunca apaga** (P8). Entidade que perdeu todas as citações (``INDEX_ENTITY_ORPHAN``): a nota
  existente e intacta é regenerada com "Citado em" vazio e o aviso sai **uma vez**, quando a
  nota muda; sem nota no disco, nada é criado.
* **Sem texto de documento.** Os avisos só têm código, contagem e caminho da nota; a nota só
  tem ids, caminhos e âncoras (o título da entidade vem da chave canônica, nunca do texto).

Avisos do mesmo código viram um só ``Diagnostic`` por chamada, com a contagem e uma amostra de
caminhos (``_AMOSTRA``).
"""

import logging
import os
import re
import stat
import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, NotRequired, TypedDict

from prometeu.document.contracts import (
    Diagnostic,
    InputError,
    PrometeuError,
    Severity,
)
from prometeu.document.ingest import NotaMarkdown
from prometeu.graph import limites
from prometeu.graph.store import IndiceEscrita
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import (
    FORMAT_VERSION,
    SENTINEL,
    USER_HEADING,
    _digest,
    escape_text,
    normalize_text,
)
from prometeu.vault.layout import ROOT_FOLDER, VaultLayout, check_name, is_link
from prometeu.vault.publish import PublishStatus, _pinned, publish_note

logger = logging.getLogger(__name__)

_BINARIO: Final = getattr(os, "O_BINARY", 0)
_SEM_LINK: Final = getattr(os, "O_NOFOLLOW", 0)  # POSIX: nunca abre o link trocado
_SEM_BLOQUEIO: Final = getattr(os, "O_NONBLOCK", 0)  # POSIX: um FIFO não trava a leitura
_PEDACO: Final = 1024 * 1024

PASTAS_ENTIDADE: Final = ("normas", "julgados", "orgaos", "obras", "pessoas")
_PASTA_DO_TIPO: Final = {
    "norma": "normas",
    "julgado": "julgados",
    "orgao": "orgaos",
    "obra": "obras",
    "pessoa": "pessoas",
}
_TIPO_DA_PASTA: Final = {pasta: tipo for tipo, pasta in _PASTA_DO_TIPO.items()}

_FORA = "VAULT_PATH_OUTSIDE"
_EDITADA = "INDEX_ENTITY_NOTE_EDITED"
_ORFA = "INDEX_ENTITY_ORPHAN"
_PULADA = "INDEX_NOTE_SKIPPED"
_COLISAO = "VAULT_ID_COLLISION"
_AMOSTRA: Final = 5
_SEM_CITACAO: Final = "Nenhuma citação no momento."
_RESTO_DO_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
_ANCORA_DE_BLOCO = re.compile(r"[pit]-[0-9]{4,9}")
_ANCORA_NUMERADA = re.compile(r"([a-z]+)-([0-9]+)")
_CAMINHO_DA_NOTA = re.compile(r"prometeu/([a-z]+)/([^/]+)\.md")
_CARACTERES_DO_ROTULO = re.compile(r"[^A-Za-z0-9._-]")
_PROIBIDO_NO_ALVO = re.compile(r"[\[\]|#^`\\<>\x00-\x1f\x7f-\x9f]")


# --- identidade e nome -------------------------------------------------------------------------


def validar_nome_entidade(nome: str) -> None:
    """Nome simples de nota ``.md`` (``check_name``): ``InputError`` ``VAULT_PATH_OUTSIDE``."""
    check_name(nome, ".md")


def destino_da_entidade(id_entidade: str) -> tuple[str, str]:
    """``(pasta, nome)`` da nota da entidade; ``InputError`` se o id não é de uma entidade com
    nota ou se o nome é recusado. O nome é o id sem o prefixo do tipo, mais ``.md``."""
    tipo, separador, resto = id_entidade.partition("-")
    pasta = _PASTA_DO_TIPO.get(tipo)
    if pasta is None or not separador or _RESTO_DO_ID.fullmatch(resto) is None:
        raise InputError(_FORA, "Id de entidade fora do padrão; nenhuma nota foi escrita.")
    nome = resto + ".md"
    validar_nome_entidade(nome)
    return pasta, nome


def caminho_da_entidade(id_entidade: str) -> str | None:
    """Caminho relativo ao vault (``prometeu/<pasta>/<nome>``) ou ``None`` se o id não vale."""
    try:
        pasta, nome = destino_da_entidade(id_entidade)
    except InputError:
        return None
    return f"{ROOT_FOLDER}/{pasta}/{nome}"


def id_da_entidade_pelo_caminho(caminho: str) -> str | None:
    """Inverso de ``caminho_da_entidade``; ``None`` se o caminho não é de nota de entidade."""
    achado = _CAMINHO_DA_NOTA.fullmatch(caminho)
    if achado is None or achado.group(1) not in _TIPO_DA_PASTA:
        return None
    id_entidade = f"{_TIPO_DA_PASTA[achado.group(1)]}-{achado.group(2)}"
    return id_entidade if caminho_da_entidade(id_entidade) == caminho else None


# --- montagem ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Citacao:
    """Um lugar onde a entidade aparece: nota (id e caminho) e âncora do trecho."""

    documento: str  # id do nó documento: ``doc-3f2a1c9e`` ou ``nota-<16 hex>``
    caminho: str  # relativo ao vault, com "/"
    ancora: str | None = None  # ``p-0001`` (bloco), ``b-0003`` (sintética) ou ``@autores``


class NotaDeEntidade(TypedDict):
    titulo: str
    citacoes: Sequence[Citacao]
    orfa: NotRequired[bool]  # sem nenhuma citação no índice (P8)
    total: NotRequired[int]  # citações no índice quando ``citacoes`` veio cortada no teto


@dataclass(frozen=True, slots=True)
class ResultadoEntidades:
    escritas: tuple[str, ...] = ()  # caminhos criados ou atualizados, em ordem de caminho
    inalteradas: int = 0
    avisos: tuple[Diagnostic, ...] = ()


def _chave_da_ancora(ancora: str | None) -> tuple[str, int, str]:
    """``p-0009`` antes de ``p-10000``: o número ordena como número, não como texto."""
    if ancora is None:
        return ("", -1, "")
    numerada = _ANCORA_NUMERADA.fullmatch(ancora)
    if numerada is None:
        return (ancora, -1, ancora)
    return (numerada.group(1), int(numerada.group(2)), ancora)


def _rotulo(texto: str) -> str:
    return _CARACTERES_DO_ROTULO.sub("_", texto)


def _alvo_seguro(alvo: str) -> bool:
    return (
        bool(alvo)
        and alvo == alvo.strip()
        and _PROIBIDO_NO_ALVO.search(alvo) is None
        and "%%" not in alvo
        and not any(unicodedata.category(c).startswith("C") for c in alvo)
    )


def _item(citacao: Citacao) -> str:
    documento = _rotulo(citacao.documento)
    ancora = citacao.ancora
    bloco = ancora is not None and _ANCORA_DE_BLOCO.fullmatch(ancora) is not None
    if ancora is None:
        rotulo = documento
    elif bloco:
        rotulo = f"{documento} ^{_rotulo(ancora)}"
    else:
        rotulo = f"{documento} ({_rotulo(ancora.lstrip('@'))})"
    alvo = citacao.caminho.removesuffix(".md")
    if not _alvo_seguro(alvo):  # nunca vira wikilink: o texto do caminho não tem poder aqui
        return f"- `{rotulo}`"
    ponto = f"#^{ancora}" if bloco else ""
    return f"- [[{alvo}{ponto}|{rotulo}]]"


def _ordenadas(citacoes: Iterable[Citacao]) -> list[Citacao]:
    unicas: dict[tuple[str, str | None], Citacao] = {}
    for citacao in citacoes:
        unicas.setdefault((citacao.documento, citacao.ancora), citacao)
    return sorted(
        unicas.values(), key=lambda c: (c.documento, _chave_da_ancora(c.ancora), c.caminho)
    )


def _titulo_limpo(titulo: str, id_entidade: str) -> str:
    texto = normalize_text(titulo).strip(" ")
    if len(texto) > limites.MAX_TITULO:
        texto = texto[: limites.MAX_TITULO - 1] + "…"
    return texto or id_entidade


def montar_nota_entidade(
    id_entidade: str,
    titulo: str,
    citacoes: Iterable[Citacao],
    *,
    max_citado_em: int = limites.MAX_CITADO_EM,
    total_citacoes: int | None = None,
) -> NotaMarkdown:
    """Nota de entidade completa (frontmatter com ``gerado_sha256``, "Citado em", sentinela e
    ``## Notas`` vazio). Mesma entrada → mesmos bytes. ``InputError`` se o id não vale.

    ``total_citacoes`` é o número de citações que o índice tem quando ``citacoes`` já veio
    cortada no teto: o "… e mais N" sai dele (se for menor que o recebido, vale o recebido).
    """
    _, nome = destino_da_entidade(id_entidade)
    ordenadas = _ordenadas(citacoes)
    exibidas = ordenadas[:max_citado_em]
    secao = "\n".join(_item(c) for c in exibidas) if exibidas else _SEM_CITACAO
    total = max(len(ordenadas), total_citacoes or 0)
    if total > len(exibidas):
        secao += f"\n\n… e mais {total - len(exibidas)}"
    titulo_da_nota = _titulo_limpo(titulo, id_entidade)
    meta: dict[str, Any] = {
        "prometeu": FORMAT_VERSION,
        "tipo": id_entidade.partition("-")[0],
        "id": id_entidade,
        "titulo": titulo_da_nota,
        "tags": [],
    }
    gerado = f"\n# {escape_text(titulo_da_nota)}\n\n## Citado em\n\n{secao}\n\n{SENTINEL}\n"
    texto = (
        frontmatter.render({**meta, "gerado_sha256": _digest(meta, gerado)})
        + gerado
        + USER_HEADING
        + "\n"
    )
    return NotaMarkdown(nome, texto)


# --- publicação --------------------------------------------------------------------------------


class _Avisos:
    """Junta os caminhos por código e devolve um ``Diagnostic`` por código."""

    def __init__(self) -> None:
        self._por_codigo: dict[str, list[str]] = {}

    def somar(self, codigo: str, rotulo: str) -> None:
        self._por_codigo.setdefault(codigo, []).append(rotulo)

    def diagnosticos(self) -> tuple[Diagnostic, ...]:
        return tuple(
            Diagnostic(
                codigo, _mensagem(codigo, sorted(rotulos)), Severity.WARNING, count=len(rotulos)
            )
            for codigo, rotulos in sorted(self._por_codigo.items())
        )


_MENSAGENS: Final = {
    _EDITADA: "Nota de entidade editada à mão; ela não foi regenerada",
    _ORFA: 'Entidade sem nenhuma citação; a nota foi mantida com "Citado em" vazio',
    _PULADA: "Nota de entidade não escrita (id fora do padrão, nome recusado ou pasta inválida)",
}


def _mensagem(codigo: str, rotulos: list[str]) -> str:
    amostra = ", ".join(rotulos[:_AMOSTRA])
    if len(rotulos) > _AMOSTRA:
        amostra += f" e mais {len(rotulos) - _AMOSTRA}"
    return f"{_MENSAGENS[codigo]}: {amostra}."


def _ja_existe(layout: VaultLayout, pasta: str, nome: str) -> bool:
    try:
        os.lstat(layout.note_path(pasta, nome))
    except FileNotFoundError:
        return False
    return True


def _publicar(
    layout: VaultLayout,
    id_entidade: str,
    dados: NotaDeEntidade,
    pasta: str | None,
    max_citado_em: int,
    avisos: _Avisos,
) -> PublishStatus | None:
    try:
        pasta_do_tipo, nome = destino_da_entidade(id_entidade)
    except InputError:
        avisos.somar(_PULADA, "id inválido")
        return None
    caminho = f"{ROOT_FOLDER}/{pasta_do_tipo}/{nome}"
    if pasta is not None and pasta != pasta_do_tipo:
        avisos.somar(_PULADA, caminho)
        return None
    orfa = bool(dados.get("orfa", False))
    try:
        if orfa and not _ja_existe(layout, pasta_do_tipo, nome):
            return None  # P8: a nota que não existe não é criada para uma entidade sem citação
        nota = montar_nota_entidade(
            id_entidade,
            dados["titulo"],
            () if orfa else dados["citacoes"],
            max_citado_em=max_citado_em,
            total_citacoes=None if orfa else dados.get("total"),
        )
        # Vault sem nenhum documento ingerido ainda não tem ``prometeu/<tipo>/``: a pasta é
        # criada aqui, só quando há uma nota de entidade para gravar.
        layout.directory(ROOT_FOLDER, pasta_do_tipo, create=True)
        saida = publish_note(layout, pasta_do_tipo, nota)
    except PrometeuError as erro:
        if erro.code == _COLISAO and orfa:
            return None  # nota de outro dono no nome: não é nossa, e a entidade nem existe mais
        conflito = erro.code in ("VAULT_NOTE_EDITED", _COLISAO)
        avisos.somar(_EDITADA if conflito else _PULADA, caminho)
        return None
    except OSError:
        avisos.somar(_PULADA, caminho)
        return None
    if orfa and saida.status is PublishStatus.UPDATED:
        avisos.somar(_ORFA, caminho)
    return saida.status


def publicar_notas_entidade(
    layout: VaultLayout,
    notas: Mapping[str, NotaDeEntidade],
    pasta: str | None = None,
    *,
    max_citado_em: int = limites.MAX_CITADO_EM,
) -> ResultadoEntidades:
    """Gera e publica as notas ``{id: {titulo, citacoes[, orfa]}}`` em ordem de id.

    Sem ``pasta``, cada nota vai para a pasta do seu tipo; com ``pasta``, só as desse tipo são
    escritas (as outras viram ``INDEX_NOTE_SKIPPED``) e uma pasta fora das cinco levanta
    ``InputError`` ``VAULT_PATH_OUTSIDE`` antes de qualquer escrita.
    """
    if pasta is not None and pasta not in PASTAS_ENTIDADE:
        raise InputError(
            _FORA,
            "Pasta não permitida para nota de entidade: use normas, julgados, orgaos, obras "
            "ou pessoas.",
        )
    avisos = _Avisos()
    escritas: list[str] = []
    inalteradas = 0
    for id_entidade in sorted(notas):
        status = _publicar(layout, id_entidade, notas[id_entidade], pasta, max_citado_em, avisos)
        if status is PublishStatus.UNCHANGED:
            inalteradas += 1
        elif status is not None:
            escritas.append(caminho_da_entidade(id_entidade) or "")
    return ResultadoEntidades(tuple(sorted(escritas)), inalteradas, avisos.diagnosticos())


# --- a partir do índice ------------------------------------------------------------------------


def _citacao(caminho: str, trecho: str) -> Citacao | None:
    documento, _, resto = trecho.partition("#")
    if not documento:
        return None
    return Citacao(documento, caminho, resto.removeprefix("^") or None)


def _identidade(info: os.stat_result) -> tuple[int, int]:
    return (info.st_dev, info.st_ino)


def _regular(info: os.stat_result | None) -> bool:
    return info is not None and not is_link(info) and stat.S_ISREG(info.st_mode)


def _ler_nota_fixada(layout: VaultLayout, pasta: str, nome: str, limite: int) -> bytes | None:
    """Bytes da nota ``prometeu/<pasta>/<nome>`` ou ``None`` (não existe, não é arquivo regular,
    virou link no meio do caminho, passa de ``limite`` ou é outra coisa depois da leitura).

    A pasta é aberta uma vez, sem seguir link (``O_DIRECTORY | O_NOFOLLOW``; no Windows a
    identidade dela é conferida a cada operação) e o arquivo é aberto por ela, sem seguir link
    no POSIX. O descritor aberto é conferido com ``fstat`` (arquivo regular, mesma identidade
    que o ``lstat`` de antes) e o ``lstat`` de depois da leitura tem de ser do mesmo arquivo:
    uma troca por link ou por outro arquivo descarta o que foi lido. Nunca lê mais que
    ``limite + 1`` bytes. (No Windows não há ``O_NOFOLLOW``: a conferência de identidade depois
    da leitura é o que pega o link trocado.)
    """
    with _pinned(layout, ROOT_FOLDER, pasta) as fixada:
        antes = fixada.lstat(nome)
        if antes is None or not _regular(antes) or antes.st_size > limite:
            return None
        flags = os.O_RDONLY | _BINARIO | _SEM_LINK | _SEM_BLOQUEIO
        try:
            if fixada.fd is None:
                descritor = os.open(fixada.path / nome, flags)
            else:
                descritor = os.open(nome, flags, dir_fd=fixada.fd)
        except OSError:  # inclusive ELOOP: o link trocado no lugar da nota
            return None
        try:
            aberto = os.fstat(descritor)
            if not _regular(aberto) or _identidade(aberto) != _identidade(antes):
                return None
            pedacos: list[bytes] = []
            lidos = 0
            while pedaco := os.read(descritor, min(_PEDACO, limite + 1 - lidos)):
                lidos += len(pedaco)
                if lidos > limite:
                    return None
                pedacos.append(pedaco)
            depois = fixada.lstat(nome)
            if depois is None or not _regular(depois) or _identidade(depois) != _identidade(aberto):
                return None
            return b"".join(pedacos)
        finally:
            os.close(descritor)


def _titulo_da_nota_existente(layout: VaultLayout, id_entidade: str) -> str | None:
    """Título da nota que já está no disco (a entidade órfã não tem mais nó no índice)."""
    try:
        pasta, nome = destino_da_entidade(id_entidade)
        dados = _ler_nota_fixada(layout, pasta, nome, limites.MAX_NOTA_BYTES)
        if dados is None:
            return None
        texto = dados.decode("utf-8")
        cabecalho = frontmatter.parse_tolerant(texto.removeprefix("\ufeff").replace("\r\n", "\n"))
    except (PrometeuError, OSError, UnicodeDecodeError):
        return None
    titulo = cabecalho.data.get("titulo")
    return titulo if isinstance(titulo, str) else None


def gerar_notas_entidade(
    indice: IndiceEscrita,
    layout: VaultLayout,
    afetadas: Collection[str],
    *,
    max_citado_em: int = limites.MAX_CITADO_EM,
) -> ResultadoEntidades:
    """Passo 8: gera e publica a nota de cada entidade de ``afetadas`` a partir do índice.

    Entidade que existe no índice → "Citado em" com as ocorrências; que não existe mais →
    órfã (P8). Ids que não são de entidade com nota são ignorados.
    """
    notas: dict[str, NotaDeEntidade] = {}
    for id_entidade in sorted(afetadas):
        if caminho_da_entidade(id_entidade) is None:
            continue
        titulo = indice.titulo_da_entidade(id_entidade)
        if titulo is None:
            existente = _titulo_da_nota_existente(layout, id_entidade)
            notas[id_entidade] = {
                "titulo": existente or id_entidade,
                "citacoes": (),
                "orfa": True,
            }
            continue
        achadas = (
            _citacao(c, t)
            for c, t in indice.citacoes_da_entidade(id_entidade, limite=max_citado_em)
        )
        notas[id_entidade] = {
            "titulo": titulo,
            "citacoes": [c for c in achadas if c is not None],
            "total": indice.total_de_citacoes_da_entidade(id_entidade),
        }
    resultado = publicar_notas_entidade(layout, notas, max_citado_em=max_citado_em)
    logger.info(
        "Notas de entidade: %d escritas, %d inalteradas, %d avisos",
        len(resultado.escritas),
        resultado.inalteradas,
        len(resultado.avisos),
    )
    return resultado
