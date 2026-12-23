"""Idioma declarado no PDF comparado ao do texto; as frases são originais e sintéticas."""

from pathlib import Path

import pytest

from prometeu.application.metadata import resolve_metadata
from prometeu.document.contracts import ConversionRequest, InputError, Severity
from prometeu.document.model import (
    BoundingBox,
    PDFMetadata,
    PhysicalDocument,
    PhysicalLine,
    PhysicalPage,
    PhysicalSpan,
    TextStyle,
)
from prometeu.structure.language import LANGUAGE_NAMES, likely_language

SENTENCES = {
    "de": "Der Wind kam in der Nacht, und die Fischer sind mit dem Boot nicht auf das Meer "
    "gefahren, weil es zu dunkel war und sie den Hafen nicht sehen konnten.",
    "en": "The wind came at night and the fishermen did not go out to sea with the boat, for it "
    "was too dark and they could not see the lights that were on in the harbour.",
    "es": "El viento llegó por la noche y los pescadores no salieron al mar con la barca, porque "
    "estaba muy oscuro y no se veía la luz del faro en la entrada del puerto.",
    "fr": "Le vent est venu dans la nuit et les pêcheurs ne sont pas sortis en mer avec la barque, "
    "car il faisait trop noir et on ne voyait pas la lumière du phare sur le port.",
    "it": "Il vento è arrivato di notte e i pescatori non sono usciti in mare con la barca, perché "
    "era troppo buio e non si vedeva la luce del faro alla entrata del porto.",
    "pt": "O vento chegou de noite e os pescadores não saíram para o mar com a barca, porque "
    "estava muito escuro e não se via a luz do farol na entrada do porto.",
}
DUTCH = (
    "De wind kwam in de nacht en de vissers zijn niet met de boot naar zee gegaan, want het was "
    "te donker en zij konden het licht van de haven niet zien."
)


def physical(text):
    box = BoundingBox(72, 100, 500, 112)
    span = PhysicalSpan("p1-l1-s1", text, box, TextStyle(size=12))
    line = PhysicalLine("p1-l1", 1, box, (span,))
    return PhysicalDocument("digest", (PhysicalPage(1, 595, 842, (line,)),))


def resolve(declared, text, override=None):
    request = ConversionRequest(Path("sample.pdf"), title="Título", language=override)
    return resolve_metadata(request, PDFMetadata(language=declared), "abc", physical(text))


@pytest.mark.parametrize("language", sorted(SENTENCES))
def test_common_words_tell_the_language(language):
    assert set(SENTENCES) == set(LANGUAGE_NAMES)
    assert likely_language([SENTENCES[language]] * 12) == language


@pytest.mark.parametrize(
    "text",
    [
        "",
        SENTENCES["pt"] * 2,  # pouco texto
        "farol barca porto cais vento " * 100,  # sem palavras comuns
        (SENTENCES["pt"] + SENTENCES["en"]) * 10,  # dois idiomas
        DUTCH * 20,  # idioma que não está na lista
    ],
)
def test_no_answer_when_in_doubt(text):
    assert likely_language([text]) is None


def test_declared_language_is_kept_and_the_doubt_is_reported():
    metadata, (warning,) = resolve("en-GB", SENTENCES["pt"] * 12)

    assert metadata.language == "en-GB"
    assert (warning.code, warning.severity) == ("PDF_LANGUAGE_MISMATCH", Severity.WARNING)
    assert "declara inglês" in warning.message and "em português" in warning.message
    assert "vento" not in warning.message


@pytest.mark.parametrize(
    ("declared", "override"),
    [
        ("pt", None),
        ("PT-br", None),
        ("gl", None),  # idioma que a comparação não conhece
        ("x-interno", None),
        ("en-GB", "en"),  # escolha de quem converte
    ],
)
def test_no_warning_without_a_known_conflict(declared, override):
    metadata, diagnostics = resolve(declared, SENTENCES["pt"] * 12, override)

    assert diagnostics == ()
    assert metadata.language == (override or declared)


def test_unknown_and_invalid_languages_keep_their_own_behaviour():
    for declared in (None, "não é idioma"):
        metadata, diagnostics = resolve(declared, SENTENCES["pt"] * 12)
        assert metadata.language == "und"
        assert [item.code for item in diagnostics] == ["LANGUAGE_UNKNOWN"]
    with pytest.raises(InputError):
        resolve("en", SENTENCES["pt"] * 12, "não é idioma")
