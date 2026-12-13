"""Gerador de DOCX sintético e determinístico, só com a stdlib.

Os auxiliares devolvem fragmentos WordprocessingML para compor o ``body``. Também produz
variantes hostis para os testes de segurança. Nenhum documento real.
"""

from __future__ import annotations

import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape, quoteattr

from tests.support.archive import MIB, add_zero_entry, write_zip, zip_info

HostileDocxKind = Literal[
    "macro",
    "ole_object",
    "not_a_zip",
    "no_document_xml",
    "dtd",
    "zip_bomb",
    "path_traversal",
    "wrong_extension",
    "wrong_content_type",
    "encrypted_package",
    "inline_ole",
]

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif"}


@dataclass(frozen=True)
class DocxCell:
    text: str
    colspan: int = 1
    vmerge: Literal["restart", "continue"] | None = None


def run(text: str, *, bold: bool = False, italic: bool = False) -> str:
    props = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "")
    rpr = f"<w:rPr>{props}</w:rPr>" if props else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def paragraph_xml(
    inner: str,
    *,
    style: str | None = None,
    num: tuple[int, int] | None = None,
    outline: int | None = None,
) -> str:
    """Parágrafo com XML de runs já pronto (ver ``run``, ``hyperlink``, ``footnote_ref``)."""
    props = ""
    if style is not None:
        props += f'<w:pStyle w:val="{escape(style)}"/>'
    if num is not None:
        num_id, level = num
        props += f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num_id}"/></w:numPr>'
    if outline is not None:
        props += f'<w:outlineLvl w:val="{outline}"/>'
    ppr = f"<w:pPr>{props}</w:pPr>" if props else ""
    return f"<w:p>{ppr}{inner}</w:p>"


def paragraph(
    text: str,
    *,
    style: str | None = None,
    bold: bool = False,
    italic: bool = False,
    num: tuple[int, int] | None = None,
) -> str:
    return paragraph_xml(run(text, bold=bold, italic=italic), style=style, num=num)


def hyperlink(text: str, rid: str) -> str:
    return f"<w:hyperlink r:id={quoteattr(rid)}>{run(text)}</w:hyperlink>"


def field(instruction: str, cached: str) -> str:
    """Campo complexo (``fldChar``/``instrText``) com o resultado em cache ``cached``."""
    return (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r><w:instrText xml:space="preserve"> {escape(instruction)} </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        f"{run(cached)}"
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )


def alt_chunk(rid: str = "rIdAlt") -> str:
    """Elemento ``w:altChunk`` (importa outro conteúdo para o corpo)."""
    return f"<w:altChunk r:id={quoteattr(rid)}/>"


def nested_tables(depth: int) -> str:
    """Tabelas aninhadas ``depth`` vezes (a mais interna tem uma célula com texto)."""
    inner = paragraph("fundo")
    for _ in range(depth):
        inner = f"<w:tbl><w:tr><w:tc>{inner}</w:tc></w:tr></w:tbl><w:p/>"
    return inner


def footnote_ref(note_id: int) -> str:
    return (
        '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr>'
        f'<w:footnoteReference w:id="{note_id}"/></w:r>'
    )


def drawing(rid: str, alt: str = "") -> str:
    """Imagem em linha (``w:drawing``) que referencia a relação ``rid`` (ex.: ``rIdMedia1``)."""
    return (
        '<w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
        f'wordprocessingDrawing"><wp:docPr id="1" name="Imagem" descr={quoteattr(alt)}/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:graphicData><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/'
        f'picture"><pic:blipFill><a:blip r:embed={quoteattr(rid)}/></pic:blipFill></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def table(rows: Sequence[Sequence[str | DocxCell]]) -> str:
    out = ['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/></w:tblPr>']
    columns = max(
        (sum(c.colspan if isinstance(c, DocxCell) else 1 for c in r) for r in rows), default=0
    )
    out.append("<w:tblGrid>" + '<w:gridCol w:w="2000"/>' * columns + "</w:tblGrid>")
    for row in rows:
        out.append("<w:tr>")
        for cell in row:
            cell = cell if isinstance(cell, DocxCell) else DocxCell(cell)
            props = ""
            if cell.colspan > 1:
                props += f'<w:gridSpan w:val="{cell.colspan}"/>'
            if cell.vmerge == "restart":
                props += '<w:vMerge w:val="restart"/>'
            elif cell.vmerge == "continue":
                props += "<w:vMerge/>"
            tcpr = f"<w:tcPr>{props}</w:tcPr>" if props else ""
            out.append(f"<w:tc>{tcpr}{paragraph(cell.text)}</w:tc>")
        out.append("</w:tr>")
    out.append("</w:tbl>")
    return "".join(out)


def _styles(extra: str = "") -> str:
    styles = [
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/></w:style>'
    ]
    for level in range(1, 7):
        styles.append(
            f'<w:style w:type="paragraph" w:styleId="Heading{level}">'
            f'<w:name w:val="heading {level}"/><w:basedOn w:val="Normal"/>'
            f'<w:pPr><w:outlineLvl w:val="{level - 1}"/></w:pPr></w:style>'
        )
    styles.append(
        '<w:style w:type="character" w:styleId="FootnoteReference">'
        '<w:name w:val="footnote reference"/></w:style>'
    )
    return f'{_XML_DECL}<w:styles xmlns:w="{W_NS}">{"".join(styles)}{extra}</w:styles>'


def _numbering(extra: str = "") -> str:
    def level(fmt: str, text: str) -> str:
        return (
            f'<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/>'
            f'<w:lvlText w:val="{text}"/></w:lvl>'
        )

    return (
        f'{_XML_DECL}<w:numbering xmlns:w="{W_NS}">'
        f'<w:abstractNum w:abstractNumId="0">{level("bullet", "•")}</w:abstractNum>'
        f'<w:abstractNum w:abstractNumId="1">{level("decimal", "%1.")}</w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
        f"{extra}</w:numbering>"
    )


def _footnotes(notes: Mapping[int, str]) -> str:
    items = [
        '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p>'
        "</w:footnote>",
        '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r>'
        "<w:continuationSeparator/></w:r></w:p></w:footnote>",
    ]
    items += [
        f'<w:footnote w:id="{note_id}">'
        f"{text if text.startswith('<w:p') else paragraph(text)}</w:footnote>"
        for note_id, text in notes.items()
    ]
    return (
        f'{_XML_DECL}<w:footnotes xmlns:w="{W_NS}" xmlns:r="{R_NS}">{"".join(items)}</w:footnotes>'
    )


def _document(body: str) -> str:
    return (
        f'{_XML_DECL}<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}">'
        f"<w:body>{body}<w:sectPr/></w:body></w:document>"
    )


def _rels(items: Sequence[tuple[str, str, str, bool]], namespace: str) -> str:
    rels = "".join(
        f"<Relationship Id={quoteattr(rid)} Type={quoteattr(kind)} Target={quoteattr(target)}"
        + (' TargetMode="External"' if external else "")
        + "/>"
        for rid, kind, target, external in items
    )
    return f'{_XML_DECL}<Relationships xmlns="{namespace}">{rels}</Relationships>'


def _document_entries(
    body: str,
    *,
    styles: bool,
    numbering: bool,
    footnotes: Mapping[int, str] | None,
    links: Mapping[str, str] | None,
    media: Mapping[str, bytes] | None,
    macros: bool,
    ole: bool,
    extra_styles: str = "",
    extra_numbering: str = "",
    note_links: Mapping[str, str] | None = None,
    extra_relations: Sequence[tuple[str, str, str, bool]] = (),
    alt_chunk_part: bool = False,
) -> list[tuple[str, bytes]]:
    main_type = (
        "application/vnd.ms-word.document.macroEnabled.main+xml"
        if macros
        else f"{_CT}.document.main+xml"
    )
    defaults = {
        "rels": "application/vnd.openxmlformats-package.relationships+xml",
        "xml": "application/xml",
    }
    overrides = {"/word/document.xml": main_type}
    relations: list[tuple[str, str, str, bool]] = []
    parts: list[tuple[str, bytes]] = [("word/document.xml", _document(body).encode())]
    if styles:
        parts.append(("word/styles.xml", _styles(extra_styles).encode()))
        overrides["/word/styles.xml"] = f"{_CT}.styles+xml"
        relations.append(("rIdStyles", f"{_REL}/styles", "styles.xml", False))
    if numbering:
        parts.append(("word/numbering.xml", _numbering(extra_numbering).encode()))
        overrides["/word/numbering.xml"] = f"{_CT}.numbering+xml"
        relations.append(("rIdNumbering", f"{_REL}/numbering", "numbering.xml", False))
    if footnotes:
        parts.append(("word/footnotes.xml", _footnotes(footnotes).encode()))
        overrides["/word/footnotes.xml"] = f"{_CT}.footnotes+xml"
        relations.append(("rIdFootnotes", f"{_REL}/footnotes", "footnotes.xml", False))
    for rid, url in (links or {}).items():
        relations.append((rid, f"{_REL}/hyperlink", url, True))
    for rid, kind, target, external in extra_relations:
        relations.append((rid, f"{_REL}/{kind}", target, external))
    note_relations = [
        (rid, f"{_REL}/hyperlink", url, True) for rid, url in (note_links or {}).items()
    ]
    if alt_chunk_part:
        parts.append(("word/afchunk.mht", b"MIME-Version: 1.0\r\n\r\nconteudo importado"))
        defaults["mht"] = "message/rfc822"
        relations.append(("rIdAlt", f"{_REL}/aFChunk", "afchunk.mht", False))
    for index, (name, data) in enumerate((media or {}).items(), start=1):
        parts.append((f"word/media/{name}", data))
        defaults.setdefault(
            name.rsplit(".", 1)[-1].lower(),
            _MEDIA_TYPES.get(name.rsplit(".", 1)[-1].lower(), "application/octet-stream"),
        )
        relations.append((f"rIdMedia{index}", f"{_REL}/image", f"media/{name}", False))
    if macros:
        parts.append(("word/vbaProject.bin", b"\xd0\xcf\x11\xe0 macro sintetica"))
        defaults["bin"] = "application/vnd.ms-office.vbaProject"
        relations.append(
            (
                "rIdVba",
                "http://schemas.microsoft.com/office/2006/relationships/vbaProject",
                "vbaProject.bin",
                False,
            )
        )
    if ole:
        parts.append(("word/embeddings/oleObject1.bin", b"\xd0\xcf\x11\xe0 ole sintetico"))
        defaults.setdefault("bin", f"{_CT.rsplit('.', 1)[0]}.oleObject")
        relations.append(("rIdOle", f"{_REL}/oleObject", "embeddings/oleObject1.bin", False))
    content_types = (
        f'{_XML_DECL}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        + "".join(f'<Default Extension="{e}" ContentType="{t}"/>' for e, t in defaults.items())
        + "".join(f'<Override PartName="{p}" ContentType="{t}"/>' for p, t in overrides.items())
        + "</Types>"
    )
    root_rels = _rels([("rId1", f"{_REL}/officeDocument", "word/document.xml", False)], _PKG_REL)
    note_rels_part = (
        [("word/_rels/footnotes.xml.rels", _rels(note_relations, _PKG_REL).encode())]
        if note_relations
        else []
    )
    return [
        ("[Content_Types].xml", content_types.encode()),
        ("_rels/.rels", root_rels.encode()),
        ("word/_rels/document.xml.rels", _rels(relations, _PKG_REL).encode()),
        *note_rels_part,
        *parts,
    ]


def write_docx(
    path: Path,
    body: str,
    *,
    styles: bool = True,
    numbering: bool = False,
    footnotes: Mapping[int, str] | None = None,
    links: Mapping[str, str] | None = None,
    media: Mapping[str, bytes] | None = None,
    macros: bool = False,
    ole: bool = False,
    extra_styles: str = "",
    extra_numbering: str = "",
    note_links: Mapping[str, str] | None = None,
    extra_relations: Sequence[tuple[str, str, str, bool]] = (),
    alt_chunk_part: bool = False,
) -> Path:
    """DOCX válido. ``links`` mapeia rId -> URL externa; ``media`` grava ``word/media/<nome>``
    com relação ``rIdMedia<N>`` (N pela ordem do mapa, a partir de 1). Numeração: ``numId``
    1 = marcadores, 2 = decimal. ``extra_styles``: ``w:style`` extras (estilos localizados);
    ``extra_numbering``: ``abstractNum``/``num`` extras. ``note_links``: rId -> URL externa em
    ``footnotes.xml.rels``. ``extra_relations``: ``(rId, tipo, destino, externo)`` em
    ``document.xml.rels`` (``tipo`` é o sufixo, ex.: ``image``). ``alt_chunk_part``: parte
    ``aFChunk`` no pacote.
    Mesmos argumentos, mesmos bytes."""
    entries = _document_entries(
        body,
        styles=styles,
        numbering=numbering,
        footnotes=footnotes,
        links=links,
        media=media,
        macros=macros,
        ole=ole,
        extra_styles=extra_styles,
        extra_numbering=extra_numbering,
        note_links=note_links,
        extra_relations=extra_relations,
        alt_chunk_part=alt_chunk_part,
    )
    return write_zip(path, entries)


_BODY = paragraph("Texto sintético.")


def write_hostile_docx(path: Path, kind: HostileDocxKind) -> Path:
    """DOCX com UMA característica hostil (ver ``HostileDocxKind``).

    ``zip_bomb`` tem uma entrada de 60 MiB de zeros (poucas dezenas de KiB em disco).
    ``not_a_zip`` começa com a assinatura ``PK`` mas é truncado; ``wrong_extension`` é
    texto puro com extensão ``.docx``.
    """
    if kind == "macro":
        return write_docx(path, _BODY, macros=True)
    if kind == "ole_object":
        return write_docx(path, _BODY, ole=True)
    if kind == "inline_ole":
        ole_body = (
            '<w:p><w:r><w:object><v:shape xmlns:v="urn:schemas-microsoft-com:vml"/>'
            '<o:OLEObject xmlns:o="urn:schemas-microsoft-com:office:office" '
            'Type="Embed" ProgID="Word.Document.8"/></w:object></w:r></w:p>'
        )
        return write_docx(path, _BODY + ole_body)
    if kind == "encrypted_package":
        # contêiner OLE (CFB) da criptografia do Office, não um ZIP
        path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"EncryptedPackage" * 8)
        return path
    if kind == "not_a_zip":
        path.write_bytes(b"PK\x03\x04" + b"lixo truncado" * 4)
        return path
    if kind == "wrong_extension":
        path.write_bytes("Isto é apenas texto puro, não um DOCX.\n".encode())
        return path
    entries = _document_entries(
        _BODY,
        styles=True,
        numbering=False,
        footnotes=None,
        links=None,
        media=None,
        macros=False,
        ole=False,
    )
    if kind == "no_document_xml":
        entries = [(n, d) for n, d in entries if n != "word/document.xml"]
    elif kind == "wrong_content_type":
        entries = [
            (
                n,
                d.replace(f"{_CT}.document.main+xml".encode(), b"application/vnd.ms-excel.main+xml")
                if n == "[Content_Types].xml"
                else d,
            )
            for n, d in entries
        ]
    elif kind == "dtd":
        doctype = b'<!DOCTYPE w [<!ENTITY e SYSTEM "file:///etc/passwd">]>\n'
        entries = [
            (
                n,
                d.replace(b"<w:document", doctype + b"<w:document", 1)
                if n == "word/document.xml"
                else d,
            )
            for n, d in entries
        ]
    elif kind == "path_traversal":
        entries.append(("../evil.xml", b"<x/>"))
    elif kind != "zip_bomb":
        raise ValueError(f"variante hostil desconhecida: {kind}")
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries:
            archive.writestr(zip_info(name), data)
        if kind == "zip_bomb":
            add_zero_entry(archive, "word/bomb.bin", 60 * MIB)
    return path
