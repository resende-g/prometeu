"""Registros do Acetes como notas em ``prometeu/notas/Acetes/<coleta>/``.

Cada registro vira uma nota Markdown editável: campo curto é propriedade, texto longo é seção,
endereço é link e o texto que o Acetes já converteu do documento entra na própria nota.

* Tudo o que veio do site é escapado: nada de link interno, HTML, imagem ou tag criados por ele.
* A propriedade ``acetes`` guarda a identidade do registro (SHA-256 dos dados e do endereço do
  documento). Receber de novo não repete nota, mesmo que ela tenha mudado de nome ou de pasta.
* Nota que já existe não é reescrita. A única exceção é o aviso de que o texto do documento ainda
  não veio: se ele continua lá e o texto chegou, o texto toma o lugar do aviso.
"""

import os
import re
import stat
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Final

from prometeu.application.acetes import Parar, Registro, ler_registro
from prometeu.document.contracts import ExportError, InputError, PrometeuError, VaultConflictError
from prometeu.graph.limites import MAX_NOTA_BYTES
from prometeu.markdown import frontmatter
from prometeu.markdown.exporter import SENTINEL, _href, _meta_text, escape_text, normalize_text
from prometeu.vault.escritas import NotasEscritas, nome_da_nota
from prometeu.vault.layout import caminho_real, check_name, is_link

__all__ = [
    "ESPERA_PELO_TEXTO",
    "MAX_NOTAS_POR_VEZ",
    "PASTA",
    "Andamento",
    "escrever_notas",
    "montar_nota",
    "nome_do_arquivo",
]

PASTA: Final = "Acetes"
MAX_NOTAS_POR_VEZ: Final = 10_000
MAX_TEXTO_BYTES: Final = 2 * 1024 * 1024
_SEM_TITULO: Final = "### Documento sem título\n"  # o que o conversor escreve; a nota já tem título
ESPERA_PELO_TEXTO: Final = "*O texto do documento ainda não veio do Acetes.*"
TEXTO_GRANDE: Final = "*O texto do documento é grande demais para esta nota.*"

_MAX_NOTAS_NO_VAULT: Final = 200_000
_MAX_TITULO: Final = 100
_MAX_CURTO: Final = 200  # valor maior que isto vira uma seção da nota
_URL: Final = re.compile(r"https?://[^\s]{1,2000}", re.IGNORECASE)
_DATA: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NUMERO: Final = re.compile(r"0|[1-9][0-9]{0,17}")
_CHAVE_NA_NOTA: Final = re.compile(r"""^acetes: *["']?([0-9a-f]{32})["']? *$""", re.MULTILINE)
_FORA_DO_NOME: Final = re.compile(r"[^\w -]+|_+")
_FORA_DA_TAG: Final = re.compile(r"[^\w-]+")
_TITULO_MD: Final = re.compile(r"(#{1,6})(?= )")
_CERCA: Final = re.compile(r" {0,3}(`{3,}|~{3,})")
_ANCORA: Final = re.compile(r" ?\^[pit]-[0-9]{4,9}$")
_NOMES_DE_TITULO: Final = ("titulo", "title", "numero", "processo", "nome")
_NOMES_DE_RESUMO: Final = ("ementa", "assunto", "resumo", "descricao")
# Chaves com significado para o Prometeu ou para a aparência da nota: não vêm de um site.
_RESERVADAS: Final = frozenset(
    "prometeu id titulo conversor gerado_sha256 tags tag canvas acetes busca "
    "aliases alias cssclass cssclasses publish".split()
) | {"ingerido em", "coletado em"}


def _nunca() -> bool:
    return False


# --- nota --------------------------------------------------------------------------------------


def nome_do_arquivo(nome: str) -> str:
    """Nome da coleta para um ``.jsonl`` solto: o do arquivo, sem a extensão."""
    return _nome(re.sub(r"\.(?:jsonl|ndjson|json)$", "", nome, flags=re.IGNORECASE)[:60], "coleta")


@lru_cache(maxsize=4096)
def _caractere(c: str) -> str:
    """``c`` se o vault o aceita num nome de arquivo; senão a forma simples dele ou um espaço."""
    for opcao in (c, unicodedata.normalize("NFKC", c)):
        try:
            check_name(f"a{opcao}a")
        except InputError:
            continue
        return opcao
    return " "


def _nome(titulo: str, reserva: str) -> str:
    """Nome de arquivo para qualquer texto de site, cortado entre palavras."""
    limpo = " ".join("".join(map(_caractere, titulo)).split())
    for tamanho in (_MAX_TITULO, _MAX_TITULO // 3):  # o curto é para escritas de muitos bytes
        corte = limpo[:tamanho]
        if len(limpo) > tamanho and not limpo[tamanho].isspace():
            corte = corte.rsplit(" ", 1)[0]
        if corte := corte.strip(" ,;:.-"):
            try:
                return nome_da_nota(corte)
            except InputError:
                continue
    return nome_da_nota(reserva)


def _uma_linha(texto: str) -> str:
    return " ".join(normalize_text(texto).split())


def _campo_do_titulo(dados: Mapping[str, str]) -> str | None:
    """O campo com cara de título; na falta, o primeiro que não seja um endereço."""
    for palavra in (*_NOMES_DE_TITULO, *_NOMES_DE_RESUMO):
        for nome in dados:
            if palavra in nome.casefold():
                return nome
    return next((nome for nome, valor in dados.items() if not _URL.fullmatch(valor.strip())), None)


def _rotulo(nome: str) -> str:
    """``data_de_julgamento`` → ``data de julgamento``: serve de propriedade e de título."""
    limpo = " ".join(_FORA_DO_NOME.sub(" ", normalize_text(nome)).split())[:60].strip(" -")
    if not limpo or not limpo[0].isalpha():
        limpo = f"campo {limpo}".strip()
    if limpo.casefold() in _RESERVADAS:
        limpo = f"{limpo} no site"
    return limpo


def _linha_do_cabecalho(nome: str, valor: str) -> str:
    if _DATA.fullmatch(valor) or _NUMERO.fullmatch(valor):
        return f"{nome}: {valor}"
    return f"{nome}: {frontmatter._scalar(valor)}"


def _tag(rota: str) -> str:
    base = "".join(
        c for c in unicodedata.normalize("NFKD", rota.casefold()) if not unicodedata.combining(c)
    )
    base = _FORA_DA_TAG.sub("-", base).strip("-_")[:50].strip("-_")
    return f"acetes/{base}" if base else "acetes"


def _paragrafos(texto: str) -> str:
    linhas = (_uma_linha(linha) for linha in re.split(r"[\r\n\u2028\u2029]+", texto))
    return "\n\n".join(escape_text(linha, line_start=True) for linha in linhas if linha)


def _link(rotulo: str, url: str) -> str:
    return f"- [{escape_text(rotulo)}]({_href(url)})"


def montar_nota(registro: Registro, rota: str, texto_do_documento: str | None) -> tuple[str, str]:
    """``(nome da nota, Markdown)``: campo curto vira propriedade; texto longo, seção; URL, link."""
    dados = dict(registro.dados)
    campo_do_titulo = _campo_do_titulo(dados)
    titulo = _nome(dados.get(campo_do_titulo or "", ""), f"{rota} {registro.chave[:8]}")
    propriedades: dict[str, str] = {}
    secoes: list[str] = []
    links: dict[str, str] = {}
    if _URL.fullmatch(registro.pagina):
        links[registro.pagina] = "Página de onde veio"
    if _URL.fullmatch(registro.documento_url):
        links.setdefault(registro.documento_url, "Documento original")
    for nome, bruto in registro.dados:
        rotulo, valor = _rotulo(nome), _uma_linha(bruto)
        if not valor or (nome == campo_do_titulo and valor == titulo):
            continue
        if _URL.fullmatch(valor):
            links.setdefault(valor, rotulo[:1].upper() + rotulo[1:])
        elif len(valor) > _MAX_CURTO:
            secoes.append(f"## {rotulo[:1].upper()}{rotulo[1:]}\n\n{_paragrafos(bruto)}")
        else:
            base, vez = rotulo, 1
            while rotulo in propriedades:
                vez += 1
                rotulo = f"{base} {vez}"
            propriedades[rotulo] = _meta_text(valor)
    if registro.busca:
        propriedades["busca"] = _meta_text(", ".join(registro.busca))[:_MAX_CURTO]
    if _DATA.fullmatch(registro.coletado_em[:10]):
        propriedades["coletado em"] = registro.coletado_em[:10]
    if registro.tem_documento:
        texto = ESPERA_PELO_TEXTO if texto_do_documento is None else texto_do_documento
        secoes.append(f"## Texto do documento\n\n{texto}")
    if links:
        itens = "\n".join(_link(rotulo, url) for url, rotulo in links.items())
        secoes.append(f"## Fonte\n\n{itens}")
    cabecalho = [
        "---",
        f"tags: [{frontmatter._scalar(_tag(rota))}]",
        *(_linha_do_cabecalho(nome, valor) for nome, valor in propriedades.items()),
        f'acetes: "{registro.chave}"',
        "---",
    ]
    return titulo, "\n".join(cabecalho) + "\n\n" + "\n\n".join(secoes) + "\n"


def _rebaixar(corpo: str) -> str:
    """Texto da nota de documento do Acetes para dentro de uma seção: títulos dois níveis abaixo,
    sem as âncoras de bloco e sem as imagens, que ficaram na pasta do Acetes."""
    saida: list[str] = []
    cerca = ""
    for linha in corpo.split("\n"):
        marca = _CERCA.match(linha)
        if cerca:
            if marca and marca[1].startswith(cerca) and not linha[marca.end() :].strip():
                cerca = ""
        elif marca:
            cerca = marca[1]
        elif linha.startswith("![["):
            continue
        elif achado := _TITULO_MD.match(linha):
            linha = "#" * min(len(achado[1]) + 2, 6) + linha[achado.end() :]
        else:
            linha = _ANCORA.sub("", linha)
        saida.append(linha)
    if cerca:  # cerca aberta engoliria o resto da nota
        saida.append(cerca)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(saida)).strip("\n")


def _texto_do_documento(acervo: Path | None, relativo: str) -> str | None:
    """Texto que o Acetes já converteu, lido da pasta do acervo; ``None`` se ainda não há.

    ``relativo`` vem do painel: só ``vaults/…/<nota>.md``, sem ``..``, link nem junção no caminho.
    """
    partes = relativo.split("/")
    if (
        acervo is None
        or len(partes) < 3
        or partes[0] != "vaults"
        or not partes[-1].endswith(".md")
        or any(p in ("", ".", "..") or any(c in p for c in "\\:\x00") for p in partes)
    ):
        return None
    try:
        atual = acervo
        for parte in partes:
            atual = atual / parte
            info = os.lstat(atual)
            if is_link(info):
                return None
        if not stat.S_ISREG(info.st_mode):
            return None
        if not caminho_real(atual).is_relative_to(caminho_real(acervo)):
            return None
        with atual.open("rb") as arquivo:
            dados = arquivo.read(MAX_TEXTO_BYTES + 1)
        if len(dados) > MAX_TEXTO_BYTES:
            return TEXTO_GRANDE
        corpo = frontmatter.parse_tolerant(dados.decode("utf-8").replace("\r\n", "\n")).body
    except (OSError, ValueError, ExportError):
        return None
    texto = _rebaixar(corpo.partition(f"\n{SENTINEL}\n")[0])
    return texto.removeprefix(_SEM_TITULO).lstrip("\n") or None


# --- gravação ----------------------------------------------------------------------------------


@dataclass(slots=True)
class Andamento:
    """O que já foi feito numa ida ao Acetes. Quem lê de outra thread vê números crescentes."""

    lidos: int = 0
    criadas: int = 0
    existentes: int = 0
    completadas: int = 0
    invalidos: int = 0
    falhas: int = 0
    terminou: bool = False
    """Leu até o fim: não parou no meio nem bateu no teto de notas por vez."""


def _existentes(notas: NotasEscritas, parar: Parar) -> dict[str, str | None]:
    """Identidade de cada nota que já veio do Acetes, onde quer que ela esteja agora, com o caminho
    das que ainda esperam o texto do documento."""
    achadas: dict[str, str | None] = {}
    for caminho in notas.caminhos(_MAX_NOTAS_NO_VAULT):
        if parar():
            break
        try:
            texto = notas.ler(caminho).dados.decode("utf-8", "replace")
        except (PrometeuError, OSError):
            continue
        if texto.startswith("---\n") and (fim := texto.find("\n---\n", 3)) > 0:
            if achado := _CHAVE_NA_NOTA.search(texto, 0, fim + 1):
                espera = f"\n{ESPERA_PELO_TEXTO}\n" in texto
                achadas[achado[1]] = caminho if espera else achadas.get(achado[1])
    return achadas


def _completar(notas: NotasEscritas, caminho: str, texto_do_documento: str) -> bool:
    """Troca o aviso de espera pelo texto; o resto da nota, que pode ter sido editada, fica."""
    nota = notas.ler(caminho)
    try:
        partes = nota.dados.decode("utf-8").split(f"\n{ESPERA_PELO_TEXTO}\n")
    except UnicodeDecodeError:
        return False
    novos = f"\n{texto_do_documento}\n".join(partes).encode("utf-8")
    if len(partes) != 2 or len(novos) > MAX_NOTA_BYTES:
        return False
    *pastas, nome = caminho.split("/")[2:]
    notas.salvar(caminho, nota.versao, novos, pasta="/".join(pastas), titulo=nome[:-3])
    return True


def _criar(notas: NotasEscritas, pasta: str, titulo: str, chave: str, dados: bytes) -> None:
    try:
        notas.criar(pasta, titulo, dados)
    except VaultConflictError as erro:
        if erro.code != "NOTE_CHANGED":
            raise
        # Centenas de registros com o mesmo título: a identidade desempata.
        notas.criar(pasta, f"{titulo} {chave[:8]}", dados)


def escrever_notas(
    linhas: Iterable[bytes],
    rota: str,
    notas: NotasEscritas,
    andamento: Andamento,
    *,
    acervo: Path | None = None,
    parar: Parar = _nunca,
    max_notas: int = MAX_NOTAS_POR_VEZ,
) -> None:
    """Uma nota por registro novo em ``prometeu/notas/Acetes/<rota>/``.

    Registro que já tem nota não gera outra; se o texto do documento chegou depois, completa a que
    existe. Falha de disco interrompe (``OSError``); nota presa ou inválida só conta em ``falhas``.
    """
    existentes = _existentes(notas, parar)
    pasta = f"{PASTA}/{_nome(rota, 'coleta')}"
    for linha in linhas:
        if parar() or andamento.criadas >= max_notas:
            return
        andamento.lidos += 1
        registro = ler_registro(linha)
        if registro is None:
            andamento.invalidos += 1
            continue
        try:
            texto = None
            if registro.tem_documento and existentes.get(registro.chave, "nova"):
                texto = _texto_do_documento(acervo, registro.markdown)
            if registro.chave in existentes:
                andamento.existentes += 1
                caminho = existentes[registro.chave]
                if caminho and texto is not None and _completar(notas, caminho, texto):
                    andamento.completadas += 1
                    existentes[registro.chave] = None
                continue
            titulo, corpo = montar_nota(registro, rota, texto)
            dados = corpo.encode("utf-8")
            if len(dados) > MAX_NOTA_BYTES:
                raise InputError("ACETES_NOTE_TOO_LARGE", "O registro não cabe numa nota.")
            _criar(notas, pasta, titulo, registro.chave, dados)
            existentes[registro.chave] = None
            andamento.criadas += 1
        except PrometeuError:
            andamento.falhas += 1
    andamento.terminou = not parar()
