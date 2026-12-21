"""Assunto de um documento, para organizar ``prometeu/documentos/<assunto>/`` (gate J, J6).

Determinístico, sem LLM e sem embeddings (princípio do projeto). Dois sinais:

- **normas citadas**, pelo mesmo extrator do grafo (``CDC`` e ``Lei 8.078/1990`` dão o mesmo
  id): cada citação vale ``PESO_NORMA``;
- **palavras-chave** da área, sem acento e sem caixa, por palavra inteira: cada ocorrência vale
  1, até ``MAX_OCORRENCIAS_PALAVRA`` por palavra.

Vence a maior pontuação a partir de ``LIMIAR``; empate fica com a área que vem antes na tabela
(as do usuário vêm antes das embutidas). Abaixo do limiar não há assunto e a nota fica em
``prometeu/documentos/``, como antes.

O usuário estende ou substitui a tabela em ``.prometeu/assuntos.toml``::

    substituir = false        # true: só as áreas abaixo valem

    [[assunto]]
    nome = "Locação"
    palavras = ["aluguel", "fiador"]
    normas = ["lei-8245-1991", "CDC"]   # id da norma (sem ``norma-``) ou sigla da tabela

Área com o nome de uma embutida soma palavras e normas a ela. Arquivo inválido não derruba a
ingestão: vira o aviso ``SUBJECT_RULES_INVALID`` e valem só as áreas embutidas.
"""

import os
import re
import stat
import tomllib
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from prometeu.document.contracts import Diagnostic, InputError, Severity
from prometeu.graph.dados.siglas import SIGLAS
from prometeu.graph.regras.normas import normas_citadas
from prometeu.vault.layout import check_name, is_link

__all__ = [
    "ASSUNTOS_EMBUTIDOS",
    "ARQUIVO_REGRAS",
    "Area",
    "Classificacao",
    "RegrasInvalidas",
    "carregar_areas",
    "classificar",
    "ler_regras",
]

ARQUIVO_REGRAS: Final = "assuntos.toml"
PESO_NORMA: Final = 3
MAX_CITACOES_NORMA: Final = 10
MAX_OCORRENCIAS_PALAVRA: Final = 5
LIMIAR: Final = 4
_MAX_REGRAS_BYTES: Final = 64 * 1024
_MAX_AREAS: Final = 200
_MAX_TERMOS: Final = 200
_MAX_TERMO: Final = 80
_ID_NORMA: Final = re.compile(r"[a-z]+(?:-[a-z]+)*-\d{1,6}-\d{4}|constituicao-1988")


@dataclass(frozen=True, slots=True)
class Area:
    nome: str
    palavras: tuple[str, ...] = ()
    normas: tuple[str, ...] = ()  # id_base, como ``lei-8078-1990``


@dataclass(frozen=True, slots=True)
class Classificacao:
    assunto: str | None
    pontos: int
    pontuacao: Mapping[str, int]


def _a(nome: str, palavras: Sequence[str], normas: Sequence[str] = ()) -> Area:
    return Area(nome, tuple(palavras), tuple(normas))


# Áreas do direito brasileiro que o grafo já reconhece pelas normas. A ordem desempata.
ASSUNTOS_EMBUTIDOS: Final[tuple[Area, ...]] = (
    _a(
        "Direito do consumidor",
        [
            "consumidor",
            "fornecedor",
            "relação de consumo",
            "vício do produto",
            "propaganda enganosa",
        ],
        ["lei-8078-1990"],
    ),
    _a(
        "Locação",
        ["locação", "locador", "locatário", "aluguel", "despejo", "fiador"],
        ["lei-8245-1991"],
    ),
    _a(
        "Proteção de dados",
        ["dados pessoais", "titular dos dados", "tratamento de dados", "controlador", "ANPD"],
        ["lei-13709-2018", "lei-12965-2014"],
    ),
    _a(
        "Direito do trabalho",
        ["empregado", "empregador", "jornada de trabalho", "justa causa", "FGTS", "horas extras"],
        ["decreto-lei-5452-1943"],
    ),
    _a(
        "Processo penal",
        ["inquérito policial", "prisão preventiva", "habeas corpus", "denúncia", "réu preso"],
        ["decreto-lei-3689-1941"],
    ),
    _a(
        "Direito penal",
        ["crime", "pena de reclusão", "homicídio", "furto", "roubo", "dolo"],
        ["decreto-lei-2848-1940"],
    ),
    _a(
        "Direito tributário",
        [
            "tributo",
            "imposto",
            "ICMS",
            "contribuinte",
            "crédito tributário",
            "lançamento tributário",
        ],
        ["lei-5172-1966"],
    ),
    _a(
        "Licitações e contratos públicos",
        ["licitação", "pregão", "contrato administrativo", "edital", "licitante"],
        ["lei-14133-2021", "lei-8666-1993"],
    ),
    _a("Improbidade administrativa", ["improbidade", "ato ímprobo"], ["lei-8429-1992"]),
    _a(
        "Servidor público",
        ["servidor público", "cargo público", "estágio probatório", "concurso público"],
        ["lei-8112-1990"],
    ),
    _a(
        "Recuperação e falência",
        ["recuperação judicial", "falência", "massa falida", "administrador judicial"],
        ["lei-11101-2005"],
    ),
    _a(
        "Previdência",
        ["aposentadoria", "benefício previdenciário", "INSS", "auxílio-doença", "segurado"],
        ["lei-8213-1991", "lei-8212-1991"],
    ),
    _a(
        "Infância e juventude",
        ["criança", "adolescente", "ato infracional", "medida socioeducativa"],
        ["lei-8069-1990"],
    ),
    _a(
        "Direito ambiental",
        ["meio ambiente", "dano ambiental", "licenciamento ambiental", "área de preservação"],
        ["lei-9605-1998", "lei-6938-1981", "lei-12651-2012"],
    ),
    _a(
        "Família e sucessões",
        [
            "divórcio",
            "pensão alimentícia",
            "guarda",
            "inventário",
            "herança",
            "partilha",
            "união estável",
        ],
    ),
    _a(
        "Processo civil",
        [
            "petição inicial",
            "tutela de urgência",
            "cumprimento de sentença",
            "agravo de instrumento",
            "apelação",
            "execução",
        ],
        ["lei-13105-2015"],
    ),
    _a(
        "Direito civil",
        [
            "contrato",
            "responsabilidade civil",
            "dano moral",
            "posse",
            "propriedade",
            "usucapião",
            "obrigação",
        ],
        ["lei-10406-2002"],
    ),
    _a(
        "Direito constitucional",
        [
            "direito fundamental",
            "inconstitucionalidade",
            "mandado de segurança",
            "controle de constitucionalidade",
        ],
        ["constituicao-1988"],
    ),
)


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c)).casefold()


def _padrao(palavra: str) -> re.Pattern[str]:
    partes = [re.escape(p) for p in _sem_acento(palavra).split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(partes) + r"(?!\w)")


def classificar(texto: str, areas: Iterable[Area] = ASSUNTOS_EMBUTIDOS) -> Classificacao:
    """Assunto do texto, ou ``None`` se nenhum chega ao limiar."""
    citadas = normas_citadas(texto)
    plano = _sem_acento(texto)
    pontuacao: dict[str, int] = {}
    ordem: list[str] = []
    for area in areas:
        pontos = sum(min(citadas.get(n, 0), MAX_CITACOES_NORMA) * PESO_NORMA for n in area.normas)
        for palavra in area.palavras:
            achados = 0
            for _ in _padrao(palavra).finditer(plano):
                achados += 1
                if achados == MAX_OCORRENCIAS_PALAVRA:
                    break
            pontos += achados
        if pontos:
            pontuacao[area.nome] = pontuacao.get(area.nome, 0) + pontos
        if area.nome not in ordem:
            ordem.append(area.nome)
    if not pontuacao:
        return Classificacao(None, 0, {})
    melhor = max(pontuacao.values())
    vencedor = next(n for n in ordem if pontuacao.get(n) == melhor)
    if melhor < LIMIAR:
        return Classificacao(None, melhor, pontuacao)
    return Classificacao(vencedor, melhor, pontuacao)


# --- regras do usuário -----------------------------------------------------------------------


class RegrasInvalidas(ValueError):
    """``assuntos.toml`` recusado; vira o aviso ``SUBJECT_RULES_INVALID``, nunca um erro."""


def _invalido(motivo: str) -> RegrasInvalidas:
    return RegrasInvalidas(motivo)


def _termos(bruto: object, campo: str) -> tuple[str, ...]:
    if bruto is None:
        return ()
    if not isinstance(bruto, list) or len(bruto) > _MAX_TERMOS:
        raise _invalido(f"`{campo}` deve ser uma lista de até {_MAX_TERMOS} textos.")
    saida: list[str] = []
    for item in bruto:
        if not isinstance(item, str) or not item.strip() or len(item) > _MAX_TERMO:
            raise _invalido(
                f"Cada item de `{campo}` deve ser um texto de 1 a {_MAX_TERMO} caracteres."
            )
        saida.append(item.strip())
    return tuple(saida)


def _norma(item: str) -> str:
    sigla = SIGLAS.get(item)
    if sigla is not None:
        return sigla.id_base
    ident = item.removeprefix("norma-")
    if not _ID_NORMA.fullmatch(ident):
        raise _invalido("Norma desconhecida: use o id (`lei-8078-1990`) ou uma sigla da tabela.")
    return ident


def _area(bruto: object) -> Area:
    if not isinstance(bruto, dict):
        raise _invalido("Cada `[[assunto]]` deve ser uma tabela.")
    desconhecidos = set(bruto) - {"nome", "palavras", "normas"}
    if desconhecidos:
        raise _invalido("Chave desconhecida em `[[assunto]]`.")
    nome = bruto.get("nome")
    if not isinstance(nome, str):
        raise _invalido("Todo `[[assunto]]` precisa de `nome`.")
    try:
        check_name(nome)  # vira nome de pasta: mesmas regras de um nome do vault
    except InputError:
        raise _invalido("O `nome` do assunto não serve como nome de pasta.") from None
    normas = tuple(_norma(n) for n in _termos(bruto.get("normas"), "normas"))
    return Area(nome, _termos(bruto.get("palavras"), "palavras"), normas)


def ler_regras(dados: bytes) -> tuple[bool, tuple[Area, ...]]:
    """``(substituir, áreas)`` de um ``assuntos.toml``; recusa com ``RegrasInvalidas``."""
    try:
        documento = tomllib.loads(dados.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        raise _invalido("O arquivo de assuntos não é TOML válido em UTF-8.") from None
    if set(documento) - {"substituir", "assunto"}:
        raise _invalido("Chave desconhecida no arquivo de assuntos.")
    substituir = documento.get("substituir", False)
    if not isinstance(substituir, bool):
        raise _invalido("`substituir` deve ser true ou false.")
    brutas = documento.get("assunto", [])
    if not isinstance(brutas, list) or len(brutas) > _MAX_AREAS:
        raise _invalido(f"Use até {_MAX_AREAS} blocos `[[assunto]]`.")
    return substituir, tuple(_area(b) for b in brutas)


def _mesclar(usuario: Sequence[Area], embutidas: Sequence[Area]) -> tuple[Area, ...]:
    por_nome = {a.nome: a for a in usuario}
    extras = [
        Area(a.nome, a.palavras + por_nome[a.nome].palavras, a.normas + por_nome[a.nome].normas)
        for a in embutidas
        if a.nome in por_nome
    ]
    novas = [a for a in usuario if a.nome not in {e.nome for e in embutidas}]
    estendidas = {a.nome: a for a in extras}
    return (*novas, *(estendidas.get(a.nome, a) for a in embutidas))


def carregar_areas(pasta_indice: Path) -> tuple[tuple[Area, ...], Diagnostic | None]:
    """Áreas valendo para o vault: as embutidas, com o ``assuntos.toml`` do usuário se houver.

    O arquivo é lido só se for um arquivo comum (link é recusado) de até 64 KiB.
    """
    caminho = pasta_indice / ARQUIVO_REGRAS
    try:
        info = os.lstat(caminho)
    except FileNotFoundError:
        return ASSUNTOS_EMBUTIDOS, None
    except OSError:
        info = None
    try:
        if info is None or is_link(info) or not stat.S_ISREG(info.st_mode):
            raise _invalido("O arquivo de assuntos não é um arquivo comum.")
        if info.st_size > _MAX_REGRAS_BYTES:
            raise _invalido("O arquivo de assuntos passa de 64 KiB.")
        substituir, areas = ler_regras(caminho.read_bytes()[:_MAX_REGRAS_BYTES])
    except (RegrasInvalidas, OSError) as erro:
        motivo = (
            str(erro) if isinstance(erro, RegrasInvalidas) else "Não foi possível ler o arquivo."
        )
        aviso = Diagnostic(
            "SUBJECT_RULES_INVALID",
            f"{motivo} Valem só os assuntos embutidos.",
            Severity.WARNING,
        )
        return ASSUNTOS_EMBUTIDOS, aviso
    return (areas if substituir else _mesclar(areas, ASSUNTOS_EMBUTIDOS)), None
