"""Regra de tags: ``marcado_com`` **só** das ``tags`` do frontmatter (decisão Q6).

``#tag`` no corpo da nota é ignorada, também nas notas do usuário fora de ``prometeu/``: a
regra só lê ``NotaLida.tags``, que o parser preenche apenas do frontmatter.

Decisões onde a arquitetura não fixa:

* **Id do nó** (arquitetura 4.2): ``tag-<slug>``; se o slug não é a própria tag,
  ``tag-<slug>-<8 hex>`` (SHA-256 da tag em NFC). Slug = NFKD sem marcas, ASCII, minúsculo,
  corridas fora de ``[a-z0-9]`` viram ``-``, até 64 caracteres. Slug vazio (``日本語``):
  ``tag-<8 hex>``. Tags que diferem só em maiúsculas (``LGPD`` × ``lgpd``) são nós distintos,
  como o id da arquitetura pede.
* **Evidência**: o frontmatter não tem trecho. Como em ``<doc>#@autores``, o pseudotrecho é
  ``<doc>#@tags`` e o seu texto é as tags da nota juntas por ``\\n``; ``inicio``/``fim`` são a
  posição de cada tag nesse texto (code points). O indexador (G10) conhece o pseudotrecho.
* O nó ``tag`` é entidade compartilhada (``arquivo`` nulo) e leva a tag em NFC no título.
* Duas tags da nota com o mesmo id (NFC × NFD) contam uma vez.
"""

import hashlib
import re
import unicodedata

from prometeu.graph.modelo import Aresta, LimitesIndice, No, NotaLida, TipoAresta, TipoNo
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras._comum import cortar, evidencia, limitar, nfc

_SLUG_MAXIMO = 64
_FORA_DO_SLUG = re.compile(r"[^a-z0-9]+")


def _slug(tag: str) -> str:
    decomposto = unicodedata.normalize("NFKD", tag)
    ascii_puro = decomposto.encode("ascii", "ignore").decode("ascii").lower()
    return _FORA_DO_SLUG.sub("-", ascii_puro).strip("-")[:_SLUG_MAXIMO].strip("-")


def id_da_tag(tag: str) -> str:
    """Id estável do nó ``tag`` (arquitetura 4.2)."""
    canonica = nfc(tag)
    slug = _slug(canonica)
    resumo = hashlib.sha256(canonica.encode("utf-8", "backslashreplace")).hexdigest()[:8]
    if not slug:
        return f"tag-{resumo}"
    return f"tag-{slug}" if slug == canonica else f"tag-{slug}-{resumo}"


class RegraTags:
    """``marcado_com``: documento → tag, só do frontmatter. Sem estado entre notas."""

    __slots__ = ("_limites",)

    nome: str = "tags"
    versao: int = 1

    def __init__(self, limites: LimitesIndice | None = None) -> None:
        self._limites = limites or LimitesIndice()

    def extrair(self, nota: NotaLida) -> Extracao:
        pseudotrecho = f"{nota.id}#@tags"
        achadas: list[tuple[Aresta, No]] = []
        vistas: set[str] = set()
        posicao = 0
        for tag in nota.tags:
            inicio, fim = posicao, posicao + len(tag)
            posicao = fim + 1  # o "\n" que separa as tags no texto do pseudotrecho
            if not tag.strip():
                continue
            id_no = id_da_tag(tag)
            if id_no in vistas:
                continue
            vistas.add(id_no)
            no = No(id_no, TipoNo.TAG, cortar(nfc(tag), self._limites.max_titulo), None, None, {})
            aresta = Aresta(
                nota.id,
                id_no,
                TipoAresta.MARCADO_COM,
                evidencia(nota, pseudotrecho, inicio, fim, self.nome, self.versao),
            )
            achadas.append((aresta, no))
        mantidas, avisos = limitar(self.nome, achadas, self._limites.max_ocorrencias)
        return Extracao(
            tuple(no for _, no in mantidas), tuple(aresta for aresta, _ in mantidas), avisos
        )
