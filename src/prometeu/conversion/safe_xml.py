"""Análise de XML hostil com ``xml.parsers.expat``: sem DTD, entidades nem PI perigosa.

Mensagens fixas: nunca incluem texto do documento.

Instruções de processamento: só ``xml-stylesheet`` e ``xml-model`` são recusadas. A lista
de bloqueio é uma decisão consciente: nada neste projeto executa instrução de
processamento (nem folha de estilo, nem esquema), então as demais são ignoradas em vez de
recusar documentos legítimos.
"""

from __future__ import annotations

import re
from typing import Any
from xml.etree import ElementTree
from xml.parsers import expat

from prometeu.document.contracts import ExtractionError

Element = ElementTree.Element

_FORBIDDEN_PI = frozenset({"xml-stylesheet", "xml-model"})
# referência a entidade que não é uma das cinco predefinidas nem numérica
_UNDEFINED_REFERENCE = re.compile(rb"&(?!(?:amp|lt|gt|quot|apos|#[0-9]+|#x[0-9A-Fa-f]+);)")


def _forbidden(
    message: str = "XML com DOCTYPE, entidade ou declaração externa é proibido.",
) -> ExtractionError:
    return ExtractionError("XML_DTD_FORBIDDEN", message)


class UndefinedEntityError(ExtractionError):
    """Referência a entidade não declarada: mesmo código do DTD, mas distinguível.

    Os leitores a reclassificam como documento malformado (``&nbsp;`` num XHTML).
    """

    def __init__(self) -> None:
        super().__init__("XML_DTD_FORBIDDEN", "XML com entidade não declarada.")


def _limit(message: str) -> ExtractionError:
    return ExtractionError("XML_LIMIT", message)


def _qualified(name: str) -> str:
    # expat com namespace_separator="}" entrega "uri}local"; ElementTree usa "{uri}local"
    uri, separator, local = name.partition("}")
    return f"{{{uri}}}{local}" if separator else name


class _Builder:
    def __init__(self, max_depth: int, max_nodes: int, allow_plain_doctype: bool) -> None:
        self.max_depth = max_depth
        self.max_nodes = max_nodes
        self.allow_plain_doctype = allow_plain_doctype
        self.parser: Any = None
        self.data = b""
        self.doctype_seen = False
        self.root: Element | None = None
        self._stack: list[Element] = []
        self._text: list[str] = []
        self._nodes = 0

    def _flush(self) -> None:
        if not self._text:
            return
        text = "".join(self._text)
        self._text = []
        parent = self._stack[-1]
        if len(parent):
            last = parent[-1]
            last.tail = (last.tail or "") + text
        else:
            parent.text = (parent.text or "") + text

    def start(self, name: str, attributes: dict[str, str]) -> None:
        if self._stack:
            self._flush()
        elif self.root is not None:
            raise ExtractionError("XML_MALFORMED", "XML malformado.")
        if self.doctype_seen:
            self._check_tag_references()
        self._nodes += 1
        if len(self._stack) >= self.max_depth:
            raise _limit("XML excede a profundidade máxima.")
        if self._nodes > self.max_nodes:
            raise _limit("XML excede o número máximo de elementos.")
        element = Element(_qualified(name), {_qualified(k): v for k, v in attributes.items()})
        if self._stack:
            self._stack[-1].append(element)
        else:
            self.root = element
        self._stack.append(element)

    def end(self, _name: str) -> None:
        self._flush()
        self._stack.pop()

    def characters(self, data: str) -> None:
        if self._stack:
            self._text.append(data)

    def _check_tag_references(self) -> None:
        """Com DOCTYPE externo o expat engole ``&x;`` num atributo (valor vazio, sem aviso).

        Lê o texto bruto da marca de abertura e recusa qualquer referência indefinida.
        Documentos em UTF-16/32 (bytes nulos) não são verificáveis assim e são recusados.
        """
        data = self.data
        if b"\x00" in data[:4]:
            raise _forbidden()
        start = self.parser.CurrentByteIndex
        quote = b""
        end = start
        while end < len(data):
            char = data[end : end + 1]
            if quote:
                if char == quote:
                    quote = b""
            elif char in (b'"', b"'"):
                quote = char
            elif char == b">":
                break
            end += 1
        if _UNDEFINED_REFERENCE.search(data, start, end):
            raise UndefinedEntityError()

    # --- recusas ---
    def doctype(self, _name: str, _system: str | None, _public: str | None, internal: int) -> None:
        if internal or not self.allow_plain_doctype:
            raise _forbidden()
        self.doctype_seen = True

    def refuse(self, *_args: Any) -> None:
        raise _forbidden()

    def external_entity(self, *_args: Any) -> int:
        raise _forbidden()

    def processing_instruction(self, target: str, _data: str) -> None:
        if target.lower() in _FORBIDDEN_PI:
            raise _forbidden("XML com instrução de processamento proibida.")

    def default(self, data: str) -> None:
        # entidade não declarada (DTD externo ignorado) chega aqui como "&nome;"
        if data.startswith("&") and data.endswith(";"):
            raise UndefinedEntityError()


def parse_xml(
    data: bytes,
    *,
    max_bytes: int,
    max_depth: int = 64,
    max_nodes: int = 1_000_000,
    allow_plain_doctype: bool = False,
) -> Element:
    """Devolve a raiz da árvore. ``allow_plain_doctype`` aceita ``<!DOCTYPE>`` sem
    subconjunto interno (XHTML do EPUB); entidades e subconjunto interno nunca."""
    if len(data) > max_bytes:
        raise _limit("XML excede o tamanho máximo.")
    builder = _Builder(max_depth, max_nodes, allow_plain_doctype)
    parser = expat.ParserCreate(namespace_separator="}")
    builder.parser = parser
    builder.data = data
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.characters
    parser.StartDoctypeDeclHandler = builder.doctype
    parser.EntityDeclHandler = builder.refuse
    parser.NotationDeclHandler = builder.refuse
    parser.UnparsedEntityDeclHandler = builder.refuse
    parser.ExternalEntityRefHandler = builder.external_entity
    parser.ProcessingInstructionHandler = builder.processing_instruction
    parser.DefaultHandler = builder.default
    try:
        parser.Parse(data, True)
    except (expat.ExpatError, LookupError, ValueError, UnicodeError):
        # LookupError: ``encoding="foo"`` na declaração; a mensagem original citaria o texto
        raise ExtractionError("XML_MALFORMED", "XML malformado.") from None
    except RecursionError:
        raise _limit("XML excede a profundidade máxima.") from None
    if builder.root is None:
        raise ExtractionError("XML_MALFORMED", "XML malformado.")
    return builder.root
