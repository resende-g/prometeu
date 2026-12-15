"""Regra de URLs: ``menciona`` para URL **solta** no texto; nó ``url`` (P10, T14).

**Nunca acessa a rede**: a URL é só texto. Este módulo não importa nada de rede (``socket``,
``urllib``, ``http``...; há teste), não resolve nome e não abre arquivo.

Decisões onde a arquitetura não fixa:

* **O que é URL solta**: ``http://`` ou ``https://`` (esquema sem distinguir maiúsculas, não
  colado em palavra) seguido de 1 a 2048 caracteres sem espaço, ``<>"`[]{}|\\^``. URL maior
  que isso é ignorada inteira, nunca cortada ao meio. Só vale com host (``http://`` e
  ``http:///x`` não são URL). Outros esquemas (``ftp``, ``mailto``, ``www.``) não entram.
* **Pontuação final** (``. , ; : ! ? ' …``) e ``)`` sem ``(`` correspondente ficam fora da URL.
* **Link Markdown, wikilink e embed são ``linka``** (regra de links): qualquer URL cujo trecho
  de texto cruze o texto visível de um link do parser não é ``menciona``. ``<http://x>`` e a
  URL escapada pelo exportador (``http\\://x``) não são link do parser: são menções.
* **Normalização** (arquitetura 4.2): esquema e host em minúsculas; o resto fica como está.
  **Credenciais** (``usuario:senha@``) são descartadas: não entram no id, no título nem em
  parte alguma do grafo. Id = ``url-`` + 16 hex do SHA-256 da URL normalizada.
* O nó ``url`` é entidade compartilhada (``arquivo`` nulo), com o título cortado em
  ``max_titulo`` e o atributo ``host``. A mesma URL repetida gera um nó e uma ocorrência
  por aparição. O teto ``max_ocorrencias`` mantém as primeiras (``INDEX_LIMIT``) e só os nós
  das ocorrências mantidas saem.

A expressão é linear: uma classe repetida limitada, sem quantificador aninhado, e a busca
recomeça sempre depois do fim da última tentativa.
"""

import hashlib
import re
from bisect import bisect_left
from itertools import accumulate

from prometeu.graph.modelo import Aresta, LimitesIndice, No, NotaLida, TipoAresta, TipoNo
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import (
    cortar,
    evidencia,
    ids_dos_trechos,
    limitar,
    ordem_dos_trechos,
)

_MAX_URL = 2048
_CORPO = r"[^\s<>\"`\[\]{}|\\^]"
_URL = re.compile(rf"(?<![A-Za-z0-9])[Hh][Tt][Tt][Pp][Ss]?://{_CORPO}{{1,{_MAX_URL}}}")
_CORPO_RE = re.compile(_CORPO)
_PONTUACAO_FINAL = frozenset(".,;:!?'…")
_FIM_DA_AUTORIDADE = re.compile(r"[/?#]")
_MAX_DIGITOS_PORTA = 5


def _aparar(url: str) -> str:
    """Tira pontuação final e ``)`` sem ``(``; uma passada, contagens feitas uma vez."""
    abre, fecha = url.count("("), url.count(")")
    fim = len(url)
    while fim > 0:
        ultimo = url[fim - 1]
        if ultimo in _PONTUACAO_FINAL:
            fim -= 1
        elif ultimo == ")" and fecha > abre:
            fecha -= 1
            fim -= 1
        else:
            break
    return url[:fim]


def _normalizar(url: str) -> tuple[str, str] | None:
    """``(url normalizada, host)``, ou ``None`` se não é uma URL com host válido."""
    esquema, _, resto = url.partition("://")
    corte = _FIM_DA_AUTORIDADE.search(resto)
    posicao = corte.start() if corte else len(resto)
    autoridade, cauda = resto[:posicao], resto[posicao:]
    autoridade = autoridade.rpartition("@")[2]  # sem credenciais
    host, separador, porta = autoridade.partition(":")
    host = host.lower()
    if not host or not any(c.isalnum() for c in host):
        return None
    if porta and not (porta.isascii() and porta.isdigit() and len(porta) <= _MAX_DIGITOS_PORTA):
        return None
    return f"{esquema.lower()}://{host}{separador}{porta}{cauda}", host


def id_da_url(normalizada: str) -> str:
    """Id estável do nó ``url`` (arquitetura 4.2)."""
    resumo = hashlib.sha256(normalizada.encode("utf-8", "backslashreplace")).hexdigest()
    return f"url-{resumo[:16]}"


class _Cobertura:
    """Intervalos de links de um trecho; diz se um intervalo cruza algum deles."""

    __slots__ = ("_maiores_fins", "_inicios")

    def __init__(self, intervalos: list[tuple[int, int]]) -> None:
        intervalos.sort()
        self._inicios = [inicio for inicio, _ in intervalos]
        self._maiores_fins = list(accumulate((fim for _, fim in intervalos), max))

    def cruza(self, inicio: int, fim: int) -> bool:
        # links que começam antes de `fim`; cruza se algum deles termina depois de `inicio`
        quantos = bisect_left(self._inicios, fim)
        return quantos > 0 and self._maiores_fins[quantos - 1] > inicio


class RegraUrls:
    """``menciona``: trecho → url, para URL solta. Sem estado entre notas e sem rede."""

    __slots__ = ("_limites",)

    nome: str = "urls"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def extrair(self, nota: NotaLida) -> Extracao:
        ids = ids_dos_trechos(nota)
        ordem = ordem_dos_trechos(nota)
        intervalos: dict[str, list[tuple[int, int]]] = {}
        for link in nota.links:
            intervalos.setdefault(link.trecho, []).append((link.inicio, link.fim))
        cobertura = {ancora: _Cobertura(lista) for ancora, lista in intervalos.items()}

        achadas: list[tuple[Aresta, No]] = []
        for trecho in sorted(nota.trechos, key=lambda t: ordem[t.ancora]):
            texto = trecho.texto
            if "://" not in texto:
                continue
            cobre = cobertura.get(trecho.ancora)
            for achado in _URL.finditer(texto):
                if achado.end() < len(texto) and _CORPO_RE.match(texto, achado.end()):
                    continue  # passa de 2048: ignorada inteira, nunca cortada
                url = _aparar(achado.group())
                normalizada = _normalizar(url)
                inicio, fim = achado.start(), achado.start() + len(url)
                if normalizada is None or (cobre is not None and cobre.cruza(inicio, fim)):
                    continue
                completa, host = normalizada
                id_no = id_da_url(completa)
                no = No(
                    id_no,
                    TipoNo.URL,
                    cortar(completa, self._limites.max_titulo),
                    None,
                    None,
                    {"host": host},
                )
                aresta = Aresta(
                    ids[trecho.ancora],
                    id_no,
                    TipoAresta.MENCIONA,
                    evidencia(nota, ids[trecho.ancora], inicio, fim, self.nome, self.versao),
                )
                achadas.append((aresta, no))
        mantidas, avisos = limitar(self.nome, achadas, self._limites.max_ocorrencias)
        nos = {no.id: no for _, no in mantidas}  # dict mantém a ordem da primeira aparição
        return Extracao(tuple(nos.values()), tuple(aresta for aresta, _ in mantidas), avisos)
