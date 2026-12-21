"""Sugestão de áreas de assunto a partir do próprio vault (gate J, J7).

Lê o índice (só leitura) e propõe um ``assuntos.toml`` que o usuário revisa antes de usar:

- **tags** marcadas em pelo menos ``MIN_DOCUMENTOS`` documentos viram áreas, com a própria tag
  como palavra-chave;
- **pastas do usuário** (fora de ``prometeu/`` e de pastas ocultas) com pelo menos
  ``MIN_DOCUMENTOS`` notas viram áreas, com o nome da pasta como palavra-chave;
- cada área leva as **normas** citadas por pelo menos metade dos seus documentos (e por dois);
- em comentário: quais áreas embutidas aparecem no vault (por norma citada) e quais normas
  citadas em vários documentos nenhuma área cobre.

Determinístico: a mesma base dá o mesmo texto. Nada é escrito no ``assuntos.toml``: o rascunho
vai para a saída ou para ``.prometeu/assuntos.sugeridos.toml``.
"""

import json
import math
import os
import re
import secrets
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Final

from prometeu.application.assuntos import ASSUNTOS_EMBUTIDOS, Area
from prometeu.document.contracts import InputError
from prometeu.graph.consultas import ConsultasSQLite, PerfilVault
from prometeu.graph.indexer import NOME_INDICE
from prometeu.vault.layout import INDEX_FOLDER, ROOT_FOLDER, VaultLayout, check_name

__all__ = ["MIN_DOCUMENTOS", "Rascunho", "Sugestao", "renderizar", "sugerir", "sugerir_do_vault"]

ARQUIVO_SUGERIDO: Final = "assuntos.sugeridos.toml"
MIN_DOCUMENTOS: Final = 2
MAX_AREAS: Final = 30
MAX_NORMAS_POR_AREA: Final = 5
_SEPARADORES: Final = re.compile(r"[/_\-#]+")


@dataclass(slots=True)
class Sugestao:
    nome: str
    origem: str  # "tag" ou "pasta" (ou as duas, separadas por " e ")
    documentos: set[str] = field(default_factory=set)
    palavras: list[str] = field(default_factory=list)
    normas: list[str] = field(default_factory=list)  # id base, sem ``norma-``


@dataclass(frozen=True, slots=True)
class Rascunho:
    areas: tuple[Sugestao, ...]
    embutidas_presentes: tuple[tuple[str, int], ...]
    embutidas_ausentes: tuple[str, ...]
    normas_sem_area: tuple[tuple[str, str, int], ...]  # (id base, título, documentos)
    documentos: int
    truncado: bool
    titulos: Mapping[str, str]  # id base da norma → título legível


def _nome_de_pasta(bruto: str) -> str | None:
    """Rótulo legível que também sirva de nome de pasta; ``None`` se não servir."""
    nome = " ".join(_SEPARADORES.sub(" ", bruto).split())
    if not nome:
        return None
    nome = nome[0].upper() + nome[1:]
    try:
        check_name(nome)
    except InputError:
        return None
    return nome


def _chave(nome: str) -> str:
    return nome.casefold()


def _pasta_do_usuario(caminho: str) -> str | None:
    partes = PurePosixPath(caminho).parts[:-1]
    if not partes or partes[0] == ROOT_FOLDER or any(p.startswith(".") for p in partes):
        return None
    return partes[-1]


def _normas_comuns(perfil: PerfilVault, documentos: Iterable[str]) -> list[str]:
    """Normas citadas por pelo menos metade das notas da área (e por ao menos duas)."""
    docs = list(documentos)
    minimo = max(MIN_DOCUMENTOS, math.ceil(len(docs) / 2))
    contagem: Counter[str] = Counter()
    for doc in docs:
        contagem.update(perfil.citacoes.get(doc, ()))
    comuns = [(n, c) for n, c in contagem.items() if c >= minimo]
    comuns.sort(key=lambda item: (-item[1], item[0]))
    return [n.removeprefix("norma-") for n, _ in comuns[:MAX_NORMAS_POR_AREA]]


def _acrescentar(
    por_chave: dict[str, Sugestao], nome: str, origem: str, palavra: str, docs: set[str]
) -> None:
    atual = por_chave.get(_chave(nome))
    if atual is None:
        por_chave[_chave(nome)] = Sugestao(nome, origem, set(docs), [palavra])
        return
    if origem not in atual.origem:
        atual.origem = f"{atual.origem} e {origem}"
    atual.documentos |= docs
    if palavra.casefold() not in {p.casefold() for p in atual.palavras}:
        atual.palavras.append(palavra)


def sugerir(perfil: PerfilVault, embutidas: Iterable[Area] = ASSUNTOS_EMBUTIDOS) -> Rascunho:
    por_chave: dict[str, Sugestao] = {}

    docs_por_tag: dict[str, set[str]] = {}
    for doc, tags in perfil.tags.items():
        for tag in tags:
            docs_por_tag.setdefault(tag, set()).add(doc)
    for tag, docs in sorted(docs_por_tag.items()):
        nome = _nome_de_pasta(tag)
        if nome is not None and len(docs) >= MIN_DOCUMENTOS:
            _acrescentar(por_chave, nome, "tag", " ".join(_SEPARADORES.sub(" ", tag).split()), docs)

    docs_por_pasta: dict[str, set[str]] = {}
    for doc, caminho in perfil.caminhos.items():
        pasta = _pasta_do_usuario(caminho)
        if pasta is not None:
            docs_por_pasta.setdefault(pasta, set()).add(doc)
    for pasta, docs in sorted(docs_por_pasta.items()):
        nome = _nome_de_pasta(pasta)
        if nome is not None and len(docs) >= MIN_DOCUMENTOS:
            _acrescentar(
                por_chave, nome, "pasta", " ".join(_SEPARADORES.sub(" ", pasta).split()), docs
            )

    for sugestao in por_chave.values():
        sugestao.normas = _normas_comuns(perfil, sugestao.documentos)
    areas = sorted(por_chave.values(), key=lambda s: (-len(s.documentos), s.nome))[:MAX_AREAS]

    citantes: Counter[str] = Counter()
    for normas in perfil.citacoes.values():
        citantes.update(n.removeprefix("norma-") for n in normas)
    presentes: list[tuple[str, int]] = []
    ausentes: list[str] = []
    cobertas: set[str] = {n for s in areas for n in s.normas}
    for area in embutidas:
        docs = {d for d, ns in perfil.citacoes.items() if {f"norma-{n}" for n in area.normas} & ns}
        cobertas |= set(area.normas)
        if docs:
            presentes.append((area.nome, len(docs)))
        else:
            ausentes.append(area.nome)
    sem_area = sorted(
        (
            (n, perfil.normas.get(f"norma-{n}", n), c)
            for n, c in citantes.items()
            if c >= MIN_DOCUMENTOS and n not in cobertas
        ),
        key=lambda item: (-item[2], item[0]),
    )
    return Rascunho(
        tuple(areas),
        tuple(sorted(presentes, key=lambda item: (-item[1], item[0]))),
        tuple(ausentes),
        tuple(sem_area),
        len(perfil.caminhos),
        perfil.truncado,
        {k.removeprefix("norma-"): v for k, v in perfil.normas.items()},
    )


def _toml(texto: str) -> str:
    """String básica de TOML (o JSON sem escape de não-ASCII é TOML válido aqui)."""
    return json.dumps(texto, ensure_ascii=False)


def _lista(itens: Iterable[str]) -> str:
    return "[" + ", ".join(_toml(i) for i in itens) + "]"


def _comentario(texto: str) -> str:
    return "# " + " ".join(texto.split())


def renderizar(rascunho: Rascunho) -> str:
    """Rascunho de ``assuntos.toml``, comentado, que ``ler_regras`` aceita sem edição."""
    titulos = rascunho.titulos
    linhas = [
        "# Rascunho de assuntos gerado por `prometeu assuntos sugerir`.",
        _comentario(
            f"Base: {rascunho.documentos} nota(s) do índice. Revise os nomes, as palavras e as "
            "normas; depois salve como .prometeu/assuntos.toml."
        ),
        "# Com substituir = false, as áreas abaixo somam-se às embutidas.",
    ]
    if rascunho.truncado:
        linhas.append("# Atenção: o índice é grande e só parte dele entrou nesta sugestão.")
    linhas += ["", "substituir = false", ""]
    if not rascunho.areas:
        linhas.append(
            _comentario(
                f"Nenhuma tag ou pasta sua aparece em {MIN_DOCUMENTOS} ou mais notas: "
                "não há área para sugerir."
            )
        )
    for s in rascunho.areas:
        linhas.append(_comentario(f"{len(s.documentos)} nota(s), pela {s.origem}."))
        linhas.append("[[assunto]]")
        linhas.append(f"nome = {_toml(s.nome)}")
        linhas.append(f"palavras = {_lista(s.palavras)}")
        if s.normas:
            nomes = ", ".join(titulos.get(n, n) for n in s.normas)
            linhas.append(f"normas = {_lista(s.normas)}  # {nomes}")
        linhas.append("")
    if rascunho.embutidas_presentes:
        linhas.append("# Áreas embutidas que aparecem no vault (notas que citam as normas delas):")
        linhas += [f"#   {nome}: {n}" for nome, n in rascunho.embutidas_presentes]
    if rascunho.embutidas_ausentes:
        linhas.append(
            _comentario(
                "Áreas embutidas sem nenhuma norma citada no vault (para usar só as suas, "
                "troque para substituir = true): " + ", ".join(rascunho.embutidas_ausentes) + "."
            )
        )
    if rascunho.normas_sem_area:
        linhas.append("# Normas citadas em várias notas que nenhuma área cobre (acrescente a uma):")
        linhas += [f"#   {_toml(n)}  {t}: {c} nota(s)" for n, t, c in rascunho.normas_sem_area[:20]]
    return "\n".join(linhas).rstrip() + "\n"


def sugerir_do_vault(vault: Path, *, escrever: bool = False) -> tuple[str, Path | None]:
    """Lê o índice do vault e devolve o rascunho; com ``escrever``, grava-o também em
    ``.prometeu/assuntos.sugeridos.toml`` (nunca no ``assuntos.toml``)."""
    layout = VaultLayout(vault)
    pasta = layout.directory(INDEX_FOLDER)
    with ConsultasSQLite(pasta / NOME_INDICE) as consultas:
        texto = renderizar(sugerir(consultas.perfil()))
    if not escrever:
        return texto, None
    destino = pasta / ARQUIVO_SUGERIDO
    if destino.is_symlink():
        raise InputError("VAULT_PATH_OUTSIDE", "O destino do rascunho é um link; nada foi gravado.")
    temporario = pasta / f".{ARQUIVO_SUGERIDO}.{secrets.token_hex(6)}.tmp"
    try:
        temporario.write_bytes(texto.encode("utf-8"))
        os.replace(temporario, destino)
    finally:
        temporario.unlink(missing_ok=True)
    return texto, destino
