import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from prometeu.conversion.safe_xml import parse_xml
from prometeu.conversion.safe_zip import SafeZip, ZipLimits
from prometeu.document.contracts import ExtractionError
from tests.support.epub import EpubChapter, write_epub, write_hostile_epub

CHAPTER = EpubChapter("c1.xhtml", "<h1>T</h1><p>x</p>")


def test_epub_has_stored_mimetype_first_and_valid_structure(tmp_path):
    path = write_epub(tmp_path / "a.epub", [EpubChapter("c1.xhtml", "<h1>T</h1><p>x</p>")])
    with zipfile.ZipFile(path) as z:
        first = z.infolist()[0]
        assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/epub+zip"
        assert "META-INF/container.xml" in z.namelist()
        assert any(n.endswith(".opf") for n in z.namelist())


def test_generation_is_deterministic(tmp_path):
    chapters = [EpubChapter("c1.xhtml", "<p>x</p>")]
    a = write_epub(tmp_path / "a.epub", chapters).read_bytes()
    b = write_epub(tmp_path / "b.epub", chapters).read_bytes()
    assert a == b


@pytest.mark.parametrize("version", ["2.0", "3.0"])
def test_every_xml_part_parses_with_the_safe_parser(tmp_path, version):
    path = write_epub(
        tmp_path / "a.epub",
        [CHAPTER, EpubChapter("c2.xhtml", "<p>Dois &amp; mais</p>")],
        version=version,
        images={"images/a.png": b"\x89PNG"},
    )
    with SafeZip(path, ZipLimits()) as archive:
        names = archive.names()
        for name in names:
            if name.endswith((".xml", ".opf", ".xhtml", ".ncx")):
                parse_xml(archive.read(name, max_bytes=100_000), max_bytes=100_000)
        assert ("EPUB/nav.xhtml" in names) == (version == "3.0")
        assert ("EPUB/toc.ncx" in names) == (version == "2.0")
        assert "EPUB/images/a.png" in names


def test_metadata_manifest_and_spine(tmp_path):
    path = write_epub(
        tmp_path / "a.epub",
        [CHAPTER, EpubChapter("c2.xhtml", "<p>y</p>")],
        title="Meu título",
        language="en",
        author=None,
        images={"i.jpg": b"x"},
    )
    with SafeZip(path, ZipLimits()) as archive:
        opf = parse_xml(archive.read("EPUB/content.opf", max_bytes=100_000), max_bytes=100_000)
    ns = {
        "o": "http://www.idpf.org/2007/opf",
        "dc": "http://purl.org/dc/elements/1.1/",
    }
    assert opf.findtext("o:metadata/dc:title", namespaces=ns) == "Meu título"
    assert opf.findtext("o:metadata/dc:language", namespaces=ns) == "en"
    assert opf.find("o:metadata/dc:creator", ns) is None
    assert [i.get("idref") for i in opf.findall("o:spine/o:itemref", ns)] == ["c1", "c2"]
    types = {i.get("href"): i.get("media-type") for i in opf.findall("o:manifest/o:item", ns)}
    assert types["i.jpg"] == "image/jpeg"


def test_fixed_layout_and_encryption_options(tmp_path):
    path = write_epub(
        tmp_path / "a.epub", [CHAPTER], fixed_layout=True, encryption_xml="<encryption/>"
    )
    with zipfile.ZipFile(path) as z:
        assert b"pre-paginated" in z.read("EPUB/content.opf")
        assert z.read("META-INF/encryption.xml") == b"<encryption/>"


@pytest.mark.parametrize(
    ("kind", "trait"),
    [
        ("path_traversal", lambda z: any(".." in n for n in z.namelist())),
        ("absolute_path", lambda z: any(n.startswith("/") for n in z.namelist())),
        ("encryption", lambda z: "META-INF/encryption.xml" in z.namelist()),
        ("dtd", lambda z: b"<!DOCTYPE" in z.read("META-INF/container.xml")),
        (
            "external_entity",
            lambda z: (
                b'SYSTEM "file:///' in z.read("EPUB/c1.xhtml")
                and b"&xxe;" in z.read("EPUB/c1.xhtml")
            ),
        ),
        ("no_container", lambda z: "META-INF/container.xml" not in z.namelist()),
        ("zip_bomb", lambda z: max(i.file_size for i in z.infolist()) > 50 * 1024 * 1024),
        (
            "oversized_entry",
            lambda z: max(i.file_size for i in z.infolist()) > 50 * 1024 * 1024,
        ),
        ("fixed_layout", lambda z: b"pre-paginated" in z.read("EPUB/content.opf")),
    ],
)
def test_each_hostile_variant_carries_its_trait(tmp_path, kind, trait):
    path = write_hostile_epub(tmp_path / f"{kind}.epub", kind)
    assert path.stat().st_size < 2 * 1024 * 1024  # a bomba é pequena em disco
    with zipfile.ZipFile(path) as z:
        assert trait(z)


@pytest.mark.parametrize("kind", ["zip_bomb", "oversized_entry", "path_traversal", "absolute_path"])
def test_hostile_archives_are_refused_by_the_safe_zip(tmp_path, kind):
    path = write_hostile_epub(tmp_path / f"{kind}.epub", kind)
    with pytest.raises(ExtractionError) as caught:
        SafeZip(path, ZipLimits()).__enter__()
    assert caught.value.code == "ZIP_LIMIT"


@pytest.mark.parametrize(
    ("kind", "part"), [("dtd", "META-INF/container.xml"), ("external_entity", "EPUB/c1.xhtml")]
)
def test_hostile_xml_is_refused_even_with_plain_doctype_allowed(tmp_path, kind, part):
    path = write_hostile_epub(tmp_path / f"{kind}.epub", kind)
    with SafeZip(path, ZipLimits()) as archive:
        data = archive.read(part, max_bytes=100_000)
    with pytest.raises(ExtractionError) as caught:
        parse_xml(data, max_bytes=100_000, allow_plain_doctype=True)
    assert caught.value.code == "XML_DTD_FORBIDDEN"


def test_unknown_hostile_kind_is_rejected(tmp_path: Path):
    with pytest.raises(ValueError):
        write_hostile_epub(tmp_path / "x.epub", "inexistente")  # type: ignore[arg-type]


def test_elementtree_agrees_that_the_valid_parts_are_well_formed(tmp_path):
    path = write_epub(tmp_path / "a.epub", [CHAPTER])
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name != "mimetype":
                ElementTree.fromstring(z.read(name))
