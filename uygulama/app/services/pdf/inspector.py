"""What is inside a PDF: pages, fonts (embedded or not), text, images, structure tags.

A second reader of PDF files next to the text extractor (``pdfplumber_extractor.py``): where the
extractor reads a CV, this one inspects a PDF the application *made*, to prove that it is a text
document (selectable text, embedded fonts, no pictures, a logical structure). Used by the developer
script and the tests; import it by its module path, so that the PDF libraries are only loaded when
it is used.
"""

import io
from collections import Counter
from dataclasses import dataclass
from typing import Any

import pdfplumber
from pdfminer.pdftypes import resolve1


@dataclass(frozen=True, slots=True)
class FontInfo:
    """A font that draws text in the PDF, and whether its glyphs are embedded in the file."""

    name: str
    embedded: bool


@dataclass(frozen=True, slots=True)
class PdfReport:
    """The facts of a PDF."""

    pages: int
    page_size: tuple[float, float]
    page_texts: tuple[str, ...]
    fonts: tuple[FontInfo, ...]
    chars: int
    images: int
    tagged: bool
    roles: dict[str, int]
    language: str | None
    title: str | None

    @property
    def text(self) -> str:
        """The text of all pages, in reading order."""
        return "\n".join(self.page_texts)

    @property
    def all_fonts_embedded(self) -> bool:
        return bool(self.fonts) and all(font.embedded for font in self.fonts)


def _name(value: Any) -> str:
    return str(getattr(value, "name", value))


def _declared_fonts(page: Any) -> dict[str, bool]:
    """The fonts the page declares, by name, and whether each one is embedded in the file."""
    resources = resolve1(page.page_obj.resources) or {}
    declared: dict[str, bool] = {}
    for reference in (resolve1(resources.get("Font")) or {}).values():
        font = resolve1(reference)
        base = _name(resolve1(font.get("BaseFont")))
        if _name(resolve1(font.get("Subtype"))) == "Type0":
            font = resolve1(resolve1(font["DescendantFonts"])[0])
        descriptor = resolve1(font.get("FontDescriptor")) or {}
        embedded = any(key in descriptor for key in ("FontFile", "FontFile2", "FontFile3"))
        declared[base] = embedded
        if "FontName" in descriptor:
            declared[_name(resolve1(descriptor["FontName"]))] = embedded
    return declared


MAX_STRUCTURE_NODES = 100_000


def _roles(catalog: Any) -> dict[str, int]:
    """How often each structure type (``H1``, ``H2``, ``LI``...) occurs in the tag tree."""
    found: Counter[str] = Counter()
    pending = [catalog.get("StructTreeRoot")]
    visited = 0
    while pending and visited < MAX_STRUCTURE_NODES:
        node = resolve1(pending.pop())
        visited += 1
        if isinstance(node, list):
            pending.extend(node)
        elif isinstance(node, dict):
            if "S" in node:
                found[_name(resolve1(node["S"]))] += 1
            if "K" in node:
                pending.append(node["K"])
    return dict(found)


def inspect_pdf(data: bytes) -> PdfReport:
    """Read ``data`` and report what is in it."""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = list(pdf.pages)
        declared: dict[str, bool] = {}
        used: dict[str, None] = {}  # the fonts that really draw text, in order of first use
        for page in pages:
            declared.update(_declared_fonts(page))
            for char in page.chars:
                used.setdefault(str(char["fontname"]))
        fonts = tuple(FontInfo(name, declared.get(name, False)) for name in used)
        catalog = pdf.doc.catalog
        info = (pdf.metadata or {}).get("Title")
        language = resolve1(catalog.get("Lang"))
        roles = _roles(catalog)
        return PdfReport(
            pages=len(pages),
            page_size=(float(pages[0].width), float(pages[0].height)),
            page_texts=tuple(page.extract_text() or "" for page in pages),
            fonts=fonts,
            chars=sum(len(page.chars) for page in pages),
            images=sum(len(page.images) for page in pages),
            tagged=bool(roles) and "MarkInfo" in catalog,
            roles=roles,
            language=language.decode("latin-1") if isinstance(language, bytes) else None,
            title=info if isinstance(info, str) else None,
        )
