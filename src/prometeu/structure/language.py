"""Idioma provável do texto pelas palavras mais comuns, para conferir o declarado no PDF.

Não é um identificador geral: conhece seis idiomas e, na dúvida, não responde.
"""

import re
from collections import Counter
from collections.abc import Iterable
from itertools import islice

LANGUAGE_NAMES = {
    "de": "alemão",
    "en": "inglês",
    "es": "espanhol",
    "fr": "francês",
    "it": "italiano",
    "pt": "português",
}
_COMMON_WORDS = {
    language: frozenset(words.split())
    for language, words in {
        "de": "der die und in den von zu das mit sich des auf für ist im dem nicht ein eine als "
        "auch es an werden aus er hat dass sie nach wird bei einer um am sind noch wie",
        "en": "the of and to in is that for it as was with be by on not he his but at are this "
        "have from or had an they which one you were all their there been if would",
        "es": "de la que el en y a los se del las un por con no una su para es al lo como más "
        "pero sus le ya o este sí porque esta entre cuando muy sin sobre también",
        "fr": "de la le et les des en un du une que est pour qui dans a par plus pas au sur ne se "
        "ce il sont la avec ou son lui nous comme mais on leur cette été aux",
        "it": "di e il la che in a per un è del non sono le si con da come i dei nel alla più una "
        "al gli della lo ha anche ma se delle o questo ad essere su nella",
        "pt": "de a o que e do da em um para é com não uma os no se na por mais as dos como mas "
        "foi ao ele das tem à seu sua ou ser quando muito há nos já também pelo pela até",
    }.items()
}
_WORD = re.compile(r"[^\W\d_]+")
_MIN_WORDS = 200
_MAX_WORDS = 50_000
_MIN_SHARE = 0.25
_MIN_ADVANTAGE = 1.5


def likely_language(lines: Iterable[str]) -> str | None:
    """Código do idioma do texto, ou ``None`` com pouco texto ou sem vantagem clara."""
    words = (match[0].casefold() for line in lines for match in _WORD.finditer(line))
    counts = Counter(islice(words, _MAX_WORDS))
    total = counts.total()
    if total < _MIN_WORDS:
        return None
    shares = sorted(
        (sum(counts[word] for word in common) / total, language)
        for language, common in _COMMON_WORDS.items()
    )
    (second, _), (best, language) = shares[-2:]
    return language if best >= max(_MIN_SHARE, second * _MIN_ADVANTAGE) else None
