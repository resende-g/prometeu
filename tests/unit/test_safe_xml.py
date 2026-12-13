import pytest

from prometeu.conversion.safe_xml import parse_xml
from prometeu.document.contracts import ExtractionError

NS = "http://www.w3.org/1999/xhtml"
PUBLIC_DOCTYPE = b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "x.dtd">'


def test_parses_namespaces_text_tail_and_attributes():
    root = parse_xml(f'<a xmlns="{NS}" k="v">t<b>x</b>fim</a>'.encode(), max_bytes=1000)
    assert root.tag == f"{{{NS}}}a" and root.get("k") == "v" and root.text == "t"
    assert root[0].tag == f"{{{NS}}}b" and root[0].tail == "fim"


def test_prefixed_names_and_attributes_are_qualified():
    xml = f'<w:p xmlns:w="{NS}" w:val="1"><w:r/></w:p>'.encode()
    root = parse_xml(xml, max_bytes=1000)
    assert root.tag == f"{{{NS}}}p" and root.get(f"{{{NS}}}val") == "1"
    assert root[0].tag == f"{{{NS}}}r"


def test_text_split_around_children_and_builtin_entities():
    root = parse_xml(b"<a>x &amp; <b/>y &lt; z<c/></a>", max_bytes=1000)
    assert root.text == "x & " and root[0].tail == "y < z" and root[1].tail is None


@pytest.mark.parametrize(
    "xml",
    [
        b'<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>',
        b'<!DOCTYPE a SYSTEM "http://exemplo.invalido/a.dtd"><a/>',
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "aa"><!ENTITY b "&a;&a;">]>'
        b"<lolz>&b;</lolz>",
        b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>',
    ],
)
def test_any_doctype_or_entity_is_refused(xml):
    with pytest.raises(ExtractionError) as caught:
        parse_xml(xml, max_bytes=10_000)
    assert caught.value.code == "XML_DTD_FORBIDDEN"


@pytest.mark.parametrize(
    "xml",
    [
        b'<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>',
        b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>',
        b'<!DOCTYPE a [<!NOTATION n SYSTEM "x">]><a/>',
        PUBLIC_DOCTYPE + b"<a>&nbsp;</a>",
    ],
)
def test_entities_and_internal_subset_are_refused_even_when_plain_doctype_is_allowed(xml):
    with pytest.raises(ExtractionError) as caught:
        parse_xml(xml, max_bytes=10_000, allow_plain_doctype=True)
    assert caught.value.code == "XML_DTD_FORBIDDEN"


def test_public_doctype_without_internal_subset_only_when_explicitly_allowed():
    xml = b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "x.dtd"><html/>'
    with pytest.raises(ExtractionError):
        parse_xml(xml, max_bytes=1000)
    assert parse_xml(xml, max_bytes=1000, allow_plain_doctype=True).tag == "html"


def test_predefined_entities_still_work_with_plain_doctype():
    root = parse_xml(
        PUBLIC_DOCTYPE + b"<html>a&amp;b&#233;</html>", max_bytes=1000, allow_plain_doctype=True
    )
    assert root.text == "a&bé"


def test_stylesheet_processing_instruction_is_refused_but_others_are_ignored():
    with pytest.raises(ExtractionError) as caught:
        parse_xml(b'<?xml-stylesheet href="x.xsl"?><a/>', max_bytes=1000)
    assert caught.value.code == "XML_DTD_FORBIDDEN"
    assert parse_xml(b"<?alvo dados?><a/>", max_bytes=1000).tag == "a"


def test_limits_and_malformed_input():
    with pytest.raises(ExtractionError) as big:
        parse_xml(b"<a>" + b"x" * 100 + b"</a>", max_bytes=10)
    assert big.value.code == "XML_LIMIT"
    with pytest.raises(ExtractionError) as deep:
        parse_xml(b"<a>" * 200 + b"</a>" * 200, max_bytes=100_000, max_depth=64)
    assert deep.value.code == "XML_LIMIT"
    with pytest.raises(ExtractionError) as bad:
        parse_xml(b"<a><b></a>", max_bytes=1000)
    assert bad.value.code == "XML_MALFORMED"


def test_node_limit():
    with pytest.raises(ExtractionError) as caught:
        parse_xml(b"<a>" + b"<b/>" * 10 + b"</a>", max_bytes=1000, max_nodes=5)
    assert caught.value.code == "XML_LIMIT"


@pytest.mark.parametrize("xml", [b"", b"texto solto", b"<a/><b/>", b"<a>\xff</a>"])
def test_empty_or_non_xml_is_malformed(xml):
    with pytest.raises(ExtractionError) as caught:
        parse_xml(xml, max_bytes=1000)
    assert caught.value.code == "XML_MALFORMED"


def test_messages_never_carry_document_text():
    secret = "SEGREDO-DO-DOCUMENTO"
    for xml in (
        f"<a><{secret}></a>".encode(),
        f'<!DOCTYPE {secret} [<!ENTITY e "x">]><a/>'.encode(),
        f"<?xml-stylesheet href='{secret}'?><a/>".encode(),
    ):
        with pytest.raises(ExtractionError) as caught:
            parse_xml(xml, max_bytes=1000)
        assert secret not in str(caught.value)


@pytest.mark.parametrize(
    "xml",
    [
        b'<?xml version="1.0" encoding="foo"?><a/>',
        b'<?xml version="1.0" encoding="UTF-16"?><a>segredo</a>',
        b'<?xml version="1.0" encoding="x-segredo-123"?><a/>',
    ],
)
def test_bad_encoding_declarations_are_xml_malformed_with_fixed_message(xml):
    with pytest.raises(ExtractionError) as caught:
        parse_xml(xml, max_bytes=1000)
    assert caught.value.code == "XML_MALFORMED"
    assert str(caught.value) == "XML malformado."


def test_valid_utf16_document_is_still_accepted():
    data = '<?xml version="1.0" encoding="UTF-16"?><a>olá</a>'.encode("utf-16")
    assert parse_xml(data, max_bytes=1000).text == "olá"


@pytest.mark.parametrize(
    "xml",
    [
        b'<!DOCTYPE a SYSTEM "x"><a b="&x;"/>',
        b'<!DOCTYPE a PUBLIC "-//W3C//DTD XHTML 1.1//EN" "x.dtd"><a><c b="v &x; w"/></a>',
        b'<!DOCTYPE a SYSTEM "x"><a>&x;</a>',
    ],
)
def test_undefined_entities_are_refused_even_in_attributes_with_plain_doctype(xml):
    with pytest.raises(ExtractionError) as caught:
        parse_xml(xml, max_bytes=1000, allow_plain_doctype=True)
    assert caught.value.code in {"XML_DTD_FORBIDDEN", "XML_MALFORMED"}
    assert "&x" not in str(caught.value)


def test_predefined_and_numeric_references_in_attributes_pass_with_plain_doctype():
    xml = b'<!DOCTYPE a SYSTEM "x"><a b="1 &amp; 2 &#65; &#x42; &quot;&gt;"><c/></a>'
    root = parse_xml(xml, max_bytes=1000, allow_plain_doctype=True)
    assert root.get("b") == '1 & 2 A B ">'
